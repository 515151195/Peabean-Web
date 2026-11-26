import asyncio
import shutil
import time
from datetime import timedelta

from tortoise.transactions import in_transaction

from peabean.api.core.security import now
from peabean.api.models import (
    ActionToken,
    Asset,
    Job,
    MailMessage,
    Project,
    RateBucket,
    Session,
    Share,
    User,
    Version,
)
from peabean.api.services.deletion import purge_owned_project, remove_paths


async def cleanup(settings, storage):
    summary = {"projects": 0, "accounts": 0, "assets": 0}
    trash_cutoff = now() - timedelta(days=settings.trash_days)
    for project in await Project.filter(deleted_at__lte=trash_cutoff).limit(100):
        if await purge_owned_project(
            settings, storage, project.owner_id, project.id, older_than=trash_cutoff
        ):
            summary["projects"] += 1
    account_cutoff = now() - timedelta(days=settings.deletion_grace_days)
    for user in await User.filter(deletion_requested_at__lte=account_cutoff).limit(100):
        keys = []
        async with in_transaction():
            locked = await User.filter(id=user.id).select_for_update().first()
            if (
                locked is None
                or locked.deletion_requested_at is None
                or locked.deletion_requested_at > account_cutoff
            ):
                continue
            keys += [row.artifacts_key for row in await Version.filter(project__owner_id=user.id)]
            keys += [row.storage_key for row in await Asset.filter(owner=user)]
            if locked.avatar_key:
                keys.append(locked.avatar_key)
            await Job.filter(owner=user).delete()
            await Share.filter(owner=user).delete()
            await Version.filter(project__owner_id=user.id).delete()
            await Project.filter(owner=user).delete()
            await Asset.filter(owner=user).delete()
            await MailMessage.filter(recipient=user.email).delete()
            await locked.delete()
        await remove_paths(storage, keys)
        summary["accounts"] += 1
    orphan_cutoff = now() - timedelta(hours=settings.orphan_hours)
    for asset in await Asset.filter(created_at__lt=orphan_cutoff).limit(200):
        async with in_transaction():
            owner = await User.filter(id=asset.owner_id).select_for_update().first()
            if owner is None:
                continue
            current = await Asset.get_or_none(id=asset.id)
            if (
                current is None
                or await Version.filter(asset=current).exists()
                or await Job.filter(asset=current, status__in=["queued", "running"]).exists()
            ):
                continue
            owner.used_bytes = max(0, owner.used_bytes - current.size)
            await current.delete()
            await owner.save(update_fields=["used_bytes"])
        storage.path(asset.storage_key).unlink(missing_ok=True)
        summary["assets"] += 1
    await RateBucket.filter(expires_at__lt=now()).delete()
    await Session.filter(expires_at__lt=now()).delete()
    await ActionToken.filter(expires_at__lt=now()).delete()
    await Share.filter(expires_at__lt=now()).delete()
    await MailMessage.filter(status="sending", updated_at__lt=now() - timedelta(minutes=5)).update(
        status="queued"
    )
    await MailMessage.filter(status__in=["sent", "failed"], created_at__lt=now() - timedelta(days=7)).delete()
    # 清理不再需要的开发邮件和中断时留下的暂存文件。
    threshold = time.time() - 2 * settings.job_lease_seconds
    for path in storage.mail_dir.glob("*.eml"):
        if path.stat().st_mtime < time.time() - 7 * 86400:
            path.unlink(missing_ok=True)
    for subdir in ("staging", "tmp"):
        root = storage.path(subdir)
        if root.exists():
            for path in root.iterdir():
                if path.stat().st_mtime < threshold:
                    if path.is_dir():
                        await asyncio.to_thread(shutil.rmtree, path, True)
                    else:
                        path.unlink(missing_ok=True)
    return summary
