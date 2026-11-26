import asyncio

from tortoise.transactions import in_transaction

from peabean.api.core.context import ServiceContext
from peabean.api.core.downloads import FileDownload
from peabean.api.core.errors import fail
from peabean.api.core.security import get_password_hash, now, verify_password
from peabean.api.core.uploads import UploadSource
from peabean.api.infrastructure.mail import queue_action
from peabean.api.models import Job, Project, RateBucket, Session, Share, User, new_id
from peabean.api.schemas import ConfirmPassword, EmailChange, PasswordChange, ProfilePatch
from peabean.api.schemas.responses import user_out
from peabean.api.services.access import lock_user, reserve_bytes
from peabean.api.services.assets import receive_upload
from peabean.api.services.limits import rate_limit
from peabean.converter import _load_image


async def me(*, user: User):
    return user_out(user)


async def update_profile(*, body: ProfilePatch, user: User):
    async with in_transaction():
        locked = await lock_user(user)
        for key, value in body.model_dump(exclude_unset=True).items():
            setattr(locked, key, value)
        await locked.save()
    return user_out(locked)


async def change_password(*, body: PasswordChange, user: User):
    await require_password(user, body.current_password)
    hashed = await asyncio.to_thread(get_password_hash, body.new_password)
    async with in_transaction():
        locked = await lock_user(user)
        if locked.password_hash != user.password_hash:
            fail(409, "credentials_changed", "密码已变化，请重试")
        locked.password_hash, locked.auth_version = hashed, locked.auth_version + 1
        await locked.save(update_fields=["password_hash", "auth_version"])
        await Session.filter(user=locked).update(revoked=True)
    return {"message": "密码已修改，请重新登录"}


async def change_email(*, body: EmailChange, context: ServiceContext, user: User):
    await rate_limit(context, "email-change", user.id, limit=5, seconds=3600)
    await require_password(user, body.current_password)
    email = str(body.email).lower()
    async with in_transaction():
        locked = await lock_user(user)
        if email == locked.email:
            fail(400, "same_email", "新邮箱与当前邮箱相同")
        if await User.filter(email=email).exists():
            fail(409, "email_in_use", "邮箱已被使用")
        await queue_action(context.settings, locked, "email", recipient=email, extra={"email": email})
    return {"message": "确认邮件已加入发送队列；验证前继续使用原邮箱。"}


async def quota(*, context: ServiceContext, user: User):
    settings = context.settings
    from peabean.api.services.jobs import daily_usage_key

    usage = await RateBucket.get_or_none(key=daily_usage_key(user.id))
    return {
        "storage_bytes": {"used": user.used_bytes, "limit": settings.storage_quota_bytes},
        "projects": {"used": await Project.filter(owner=user).count(), "limit": settings.max_projects},
        "daily_conversions": {
            "used": usage.count if usage else 0,
            "limit": settings.daily_conversions,
            "resets_at_timezone": "UTC",
        },
        "active_jobs": {
            "used": await Job.filter(owner=user, status__in=["queued", "running"]).count(),
            "limit": settings.active_jobs,
        },
        "max_versions_per_project": settings.max_versions,
    }


async def request_deletion(*, body: ConfirmPassword, context: ServiceContext, user: User):
    await require_password(user, body.password)
    async with in_transaction():
        locked = await lock_user(user)
        locked.deletion_requested_at, locked.auth_version = now(), locked.auth_version + 1
        await locked.save(update_fields=["deletion_requested_at", "auth_version"])
        await Session.filter(user=locked).update(revoked=True)
        await Share.filter(owner=locked).update(revoked=True)
        await Job.filter(owner=locked, status__in=["queued", "running"]).update(
            status="cancelled", error_code="account_deleted", error_message="账号已申请注销"
        )
        await queue_action(context.settings, locked, "restore")
    return {
        "message": "账号已停用，分享链接已撤销。恢复期内可通过邮箱恢复。",
        "grace_days": context.settings.deletion_grace_days,
    }


async def upload_avatar(*, context: ServiceContext, user: User, file: UploadSource):
    storage, settings = context.storage, context.settings
    token = new_id()
    temporary = storage.path(f"tmp/{token}.image")
    await receive_upload(file, temporary, min(settings.upload_bytes, 5 * 1024 * 1024))
    key = f"avatars/{user.id}/{token}.png"
    path = storage.path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:

        def normalize():
            image, _, _ = _load_image(temporary)
            image.thumbnail((512, 512))
            image.info.clear()
            image.save(path, format="PNG")
            image.close()

        try:
            await asyncio.to_thread(normalize)
        except ValueError as exc:
            fail(422, "invalid_image", str(exc))
        size = path.stat().st_size
        async with in_transaction():
            locked = await lock_user(user)
            old_key = locked.avatar_key
            reserve_bytes(locked, settings, size - locked.avatar_bytes)
            locked.avatar_key, locked.avatar_bytes = key, size
            await locked.save(update_fields=["used_bytes", "avatar_key", "avatar_bytes"])
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    finally:
        temporary.unlink(missing_ok=True)
    if old_key:
        storage.path(old_key).unlink(missing_ok=True)
    return {"avatar_url": "/api/v1/users/me/avatar"}


async def get_avatar(*, context: ServiceContext, user: User):
    if not user.avatar_key or not context.storage.path(user.avatar_key).is_file():
        fail(404, "not_found", "尚未设置头像")
    return FileDownload(
        context.storage.path(user.avatar_key),
        media_type="image/png",
        headers={"Cache-Control": "private, no-store"},
    )


async def delete_avatar(*, context: ServiceContext, user: User):
    async with in_transaction():
        locked = await lock_user(user)
        key = locked.avatar_key
        reserve_bytes(locked, context.settings, -locked.avatar_bytes)
        locked.avatar_key, locked.avatar_bytes = None, 0
        await locked.save(update_fields=["used_bytes", "avatar_key", "avatar_bytes"])
    if key:
        context.storage.path(key).unlink(missing_ok=True)
    return {"message": "头像已移除"}


async def require_password(user, password):
    if not await asyncio.to_thread(verify_password, password, user.password_hash):
        fail(400, "wrong_password", "当前密码不正确")
