import json
from datetime import timedelta
from hashlib import sha256

from tortoise.transactions import in_transaction

from peabean.api.core.context import ServiceContext
from peabean.api.core.errors import fail
from peabean.api.core.security import hash_token, now
from peabean.api.infrastructure.queue import dispatch_job
from peabean.api.models import Asset, Job, RateBucket, User, Version
from peabean.api.schemas import ConversionCreate, RevisionInput
from peabean.api.schemas.responses import job_out, page
from peabean.api.services.access import check_revision, lock_user, owned_project
from peabean.api.services.limits import rate_limit


async def create_conversion(
    *,
    project_id: str,
    body: ConversionCreate,
    context: ServiceContext,
    user: User,
    idempotency_key: str | None,
):
    await rate_limit(context, "conversion", user.id, limit=120, seconds=3600)
    fingerprint = sha256(
        json.dumps({"project_id": project_id, **body.model_dump()}, sort_keys=True).encode()
    ).hexdigest()
    async with in_transaction():
        await lock_user(user)
        project = await owned_project(user.id, project_id, lock=True)
        if idempotency_key:
            existing = await Job.get_or_none(owner=user, request_key=idempotency_key)
            if existing:
                if existing.request_hash != fingerprint:
                    fail(409, "idempotency_conflict", "相同 Idempotency-Key 不能用于不同请求")
                return job_out(existing)
        check_revision(project, body.expected_revision)
        asset = await Asset.get_or_none(id=body.asset_id, owner=user)
        if asset is None:
            fail(404, "not_found", "原图不存在")
        if await Version.filter(project=project).count() >= context.settings.max_versions:
            fail(409, "version_quota", "版本数量达到上限，请清理旧版本")
        await check_job_capacity(user, context.settings)
        job = await Job.create(
            owner=user,
            project=project,
            asset=asset,
            options=body.options.model_dump(),
            base_revision=project.revision,
            request_key=idempotency_key or None,
            request_hash=fingerprint,
        )
    await dispatch_job(context, job)
    return job_out(job)


async def list_jobs(*, user: User, offset: int, limit: int):
    query = Job.filter(owner=user).order_by("-created_at")
    return page(
        [job_out(row) for row in await query.offset(offset).limit(limit)], await query.count(), offset, limit
    )


async def get_job(*, job_id: str, user: User):
    job = await Job.get_or_none(id=job_id, owner=user)
    if job is None:
        fail(404, "not_found", "任务不存在")
    return job_out(job)


async def cancel_job(*, job_id: str, user: User):
    async with in_transaction():
        await lock_user(user)
        job = await Job.get_or_none(id=job_id, owner=user)
        if job is None:
            fail(404, "not_found", "任务不存在")
        if not await Job.filter(id=job.id, status__in=["queued", "running"]).update(
            status="cancelled", error_code="cancelled", error_message="用户已取消任务", updated_at=now()
        ):
            fail(409, "job_finished", "任务已结束，不能取消")
    return job_out(await Job.get(id=job_id))


async def retry_job(*, job_id: str, body: RevisionInput, context: ServiceContext, user: User):
    async with in_transaction():
        await lock_user(user)
        job = await Job.get_or_none(id=job_id, owner=user)
        if job is None:
            fail(404, "not_found", "任务不存在")
        project = await owned_project(user.id, job.project_id, lock=True)
        check_revision(project, body.expected_revision)
        if job.status != "failed" or job.attempts >= context.settings.job_attempts:
            fail(409, "cannot_retry", "任务不在可重试状态或已达到尝试上限")
        await check_job_capacity(user, context.settings, count_daily=False)
        job.status, job.base_revision, job.progress = "queued", project.revision, 0
        job.error_code, job.error_message = "", ""
        await job.save()
    await dispatch_job(context, job)
    return job_out(job)


async def check_job_capacity(owner, settings, *, count_daily=True):
    if await Job.filter(owner=owner, status__in=["queued", "running"]).count() >= settings.active_jobs:
        fail(409, "job_quota", "同时排队和处理的任务已达上限")
    if count_daily:
        midnight = now().replace(hour=0, minute=0, second=0, microsecond=0)
        bucket, _ = await RateBucket.get_or_create(
            key=daily_usage_key(owner.id), defaults={"count": 0, "expires_at": midnight + timedelta(days=1)}
        )
        if bucket.count >= settings.daily_conversions:
            fail(429, "daily_quota", "今日转换次数已用完，UTC 零点重置")
        bucket.count += 1
        await bucket.save(update_fields=["count"])


def daily_usage_key(user_id):
    return hash_token(f"conversion-quota:{user_id}:{now().date().isoformat()}")
