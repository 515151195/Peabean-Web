import asyncio
import logging
import shutil
from datetime import timedelta
from functools import partial
from pathlib import Path

from fastapi import HTTPException
from tortoise.expressions import F
from tortoise.transactions import in_transaction

from peabean.api.core.errors import fail
from peabean.api.core.security import now
from peabean.api.infrastructure.storage import discard_uncommitted_artifacts
from peabean.api.models import Asset, Job, Project, User, Version, new_id
from peabean.api.services.access import check_revision, lock_user, owned_project, reserve_bytes
from peabean.api.services.patterns import convert_and_render

logger = logging.getLogger(__name__)


async def run_job(settings, storage, job_id: str, *, executor=None):
    token = new_id()
    claimed = await Job.filter(id=job_id, status="queued", attempts__lt=settings.job_attempts).update(
        status="running",
        attempts=F("attempts") + 1,
        lease_token=token,
        lease_expires_at=now() + timedelta(seconds=settings.job_lease_seconds),
        progress=10,
        error_code="",
        error_message="",
        updated_at=now(),
    )
    if not claimed:
        return
    staging = storage.path(f"staging/{job_id}-{token}")
    destination: Path | None = None
    committed = False
    try:
        job = await Job.get(id=job_id)
        owner = await User.get_or_none(id=job.owner_id)
        project = await Project.get_or_none(id=job.project_id, deleted_at=None)
        asset = await Asset.get_or_none(id=job.asset_id, owner_id=job.owner_id)
        if (
            owner is None
            or owner.is_banned
            or owner.deletion_requested_at
            or project is None
            or asset is None
        ):
            fail(409, "resource_unavailable", "账号、作品或原图不可用")
        check_revision(project, job.base_revision)
        fn = partial(
            convert_and_render, storage.path(asset.storage_key), job.options, asset.filename, staging
        )
        if executor is None:
            pattern, size = await asyncio.to_thread(fn)
        else:
            pattern, size = await asyncio.get_running_loop().run_in_executor(executor, fn)
        async with in_transaction():
            owner = await lock_user(job.owner_id)
            project = await owned_project(owner.id, job.project_id, lock=True)
            current = await Job.filter(id=job.id).select_for_update().get()
            if current.status != "running" or current.lease_token != token:
                return
            check_revision(project, current.base_revision)
            if await Version.filter(project=project).count() >= settings.max_versions:
                fail(409, "version_quota", "该作品版本数达到上限，请清理旧版本")
            reserve_bytes(owner, settings, size)
            version_id = new_id()
            key = f"versions/{owner.id}/{version_id}"
            destination = storage.path(key)
            destination.parent.mkdir(parents=True, exist_ok=True)
            staging.rename(destination)
            await Version.create(
                id=version_id,
                project=project,
                asset=asset,
                number=project.next_version_number,
                kind="generated",
                pattern=pattern,
                storage_bytes=size,
                artifacts_key=key,
            )
            project.current_version_id, project.revision = version_id, project.revision + 1
            project.next_version_number += 1
            await project.save(
                update_fields=["current_version_id", "revision", "next_version_number", "updated_at"]
            )
            await owner.save(update_fields=["used_bytes"])
            await Job.filter(id=job.id, lease_token=token).update(
                status="succeeded",
                progress=100,
                result_version_id=version_id,
                lease_token=None,
                lease_expires_at=None,
                updated_at=now(),
            )
        committed = True
    except asyncio.CancelledError:
        # 进程中断保留 running 租约；定时任务到期后回收，旧 worker 的提交会被 token 拦截。
        raise
    except Exception as exc:
        if isinstance(exc, HTTPException) and isinstance(exc.detail, dict):
            code, message = exc.detail["code"], exc.detail["message"]
        elif isinstance(exc, ValueError):
            code, message = "invalid_image_or_options", str(exc)[:300]
        else:
            code, message = "processing_failed", "图纸处理失败，可以稍后重试；若持续失败请联系管理员"
            logger.exception("图纸处理异常 job_id=%s", job_id)
        await Job.filter(id=job_id, lease_token=token, status="running").update(
            status="failed",
            error_code=code,
            error_message=message,
            lease_token=None,
            lease_expires_at=None,
            updated_at=now(),
        )
    finally:
        if staging.exists():
            await asyncio.to_thread(shutil.rmtree, staging, True)
        if destination is not None and not committed and destination.exists():
            await discard_uncommitted_artifacts(destination, version_id)


async def recover_jobs(settings):
    expired = await Job.filter(status="running", lease_expires_at__lt=now()).limit(100)
    for job in expired:
        terminal = job.attempts >= settings.job_attempts
        await Job.filter(
            id=job.id, status="running", lease_token=job.lease_token, lease_expires_at__lt=now()
        ).update(
            status="failed" if terminal else "queued",
            lease_token=None,
            lease_expires_at=None,
            error_code="worker_interrupted" if terminal else "",
            error_message="任务多次中断，请检查 Worker 状态" if terminal else "",
            updated_at=now(),
        )
