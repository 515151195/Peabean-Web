import asyncio
from datetime import timedelta

from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from peabean.api.core.context import ServiceContext
from peabean.api.core.errors import fail
from peabean.api.core.security import (
    DUMMY_HASH,
    create_access_token,
    get_password_hash,
    hash_token,
    now,
    opaque_token,
    verify_password,
)
from peabean.api.infrastructure.mail import queue_action
from peabean.api.models import ActionToken, Session, User
from peabean.api.schemas import EmailInput, Login, RefreshInput, Register, ResetPassword, TokenInput
from peabean.api.schemas.responses import user_out
from peabean.api.services.limits import auth_rate

GENERIC_MAIL_RESPONSE = {"message": "如果邮箱符合条件，操作邮件将发送，请检查收件箱。"}


async def register(*, body: Register, context: ServiceContext):
    await auth_rate(context, "register", limit=10, seconds=3600)
    hashed = await asyncio.to_thread(get_password_hash, body.password)
    async with in_transaction():
        if await User.filter(Q(username=body.username) | Q(email=str(body.email).lower())).exists():
            fail(409, "account_exists", "用户名或邮箱已被使用")
        user = await User.create(
            username=body.username,
            email=str(body.email).lower(),
            password_hash=hashed,
            nickname=body.nickname or body.username,
        )
        await queue_action(context.settings, user, "verify")
    return {"user": user_out(user), "message": "注册成功，请先验证邮箱再使用作品库。"}


async def login(*, body: Login, context: ServiceContext):
    return await perform_login(context, body.account, body.password)


async def swagger_login(*, context: ServiceContext, username: str, password: str):
    """供 Swagger Authorize 使用，username 可填写用户名或邮箱。"""
    if len(username) > 254 or len(password) > 128:
        fail(401, "invalid_credentials", "账号或密码不正确")
    return await perform_login(context, username, password)


async def refresh(*, body: RefreshInput, context: ServiceContext):
    await auth_rate(context, "refresh", limit=120)
    session = await Session.get_or_none(
        refresh_hash=hash_token(body.refresh_token), revoked=False, expires_at__gt=now()
    )
    if session is None:
        fail(401, "invalid_refresh", "刷新凭据已过期或已使用")
    async with in_transaction():
        user = await User.filter(id=session.user_id).select_for_update().get()
        if user.is_banned or user.deletion_requested_at:
            fail(403, "account_unavailable", "账号不可用")
        token = opaque_token()
        changed = await Session.filter(
            id=session.id, refresh_hash=hash_token(body.refresh_token), revoked=False, expires_at__gt=now()
        ).update(refresh_hash=hash_token(token))
        if not changed:
            fail(401, "invalid_refresh", "刷新凭据已使用，请使用最新凭据")
        return token_response(context, user, session, token)


async def logout(*, context: ServiceContext, user: User):
    await Session.filter(id=context.session_id, user=user).update(revoked=True)
    return {"message": "已退出当前登录"}


async def logout_all(*, user: User):
    async with in_transaction():
        locked = await User.filter(id=user.id).select_for_update().get()
        locked.auth_version += 1
        await locked.save(update_fields=["auth_version"])
        await Session.filter(user=user).update(revoked=True)
    return {"message": "已退出所有设备"}


async def list_sessions(*, context: ServiceContext, user: User):
    rows = await Session.filter(user=user, revoked=False, expires_at__gt=now()).order_by("-created_at")
    return [
        {
            "id": row.id,
            "user_agent": row.user_agent,
            "created_at": row.created_at,
            "expires_at": row.expires_at,
            "current": row.id == context.session_id,
        }
        for row in rows
    ]


async def revoke_session(*, session_id: str, user: User):
    if not await Session.filter(id=session_id, user=user).update(revoked=True):
        fail(404, "not_found", "找不到登录会话")
    return {"message": "已撤销该设备的登录"}


async def resend_verification(*, context: ServiceContext, user: User):
    await auth_rate(context, "verify-mail", limit=5, seconds=3600)
    if not user.email_verified:
        async with in_transaction():
            locked = await User.filter(id=user.id).select_for_update().get()
            if not locked.email_verified:
                await queue_action(context.settings, locked, "verify")
    return GENERIC_MAIL_RESPONSE


async def forgot_password(*, body: EmailInput, context: ServiceContext):
    await auth_rate(context, "forgot", limit=5, seconds=3600)
    async with in_transaction():
        user = await User.filter(email=str(body.email).lower()).select_for_update().first()
        if user and not user.is_banned and not user.deletion_requested_at:
            await queue_action(context.settings, user, "reset")
    return GENERIC_MAIL_RESPONSE


async def restore_request(*, body: EmailInput, context: ServiceContext):
    await auth_rate(context, "restore", limit=5, seconds=3600)
    async with in_transaction():
        user = await User.filter(email=str(body.email).lower()).select_for_update().first()
        if (
            user
            and user.deletion_requested_at
            and not user.is_banned
            and user.deletion_requested_at > now() - timedelta(days=context.settings.deletion_grace_days)
        ):
            await queue_action(context.settings, user, "restore")
    return GENERIC_MAIL_RESPONSE


async def verify_email(*, body: TokenInput, context: ServiceContext):
    await auth_rate(context, "action", limit=60)
    return await consume_action(context, body.token, "verify")


async def reset_password(*, body: ResetPassword, context: ServiceContext):
    await auth_rate(context, "action", limit=60)
    return await consume_action(context, body.token, "reset", body.new_password)


async def confirm_email(*, body: TokenInput, context: ServiceContext):
    await auth_rate(context, "action", limit=60)
    return await consume_action(context, body.token, "email")


async def restore(*, body: TokenInput, context: ServiceContext):
    await auth_rate(context, "action", limit=60)
    return await consume_action(context, body.token, "restore")


async def issue_session(context: ServiceContext, user: User):
    refresh = opaque_token()
    session = await Session.create(
        user=user,
        refresh_hash=hash_token(refresh),
        expires_at=now() + timedelta(days=context.settings.refresh_days),
        user_agent=context.user_agent[:300],
    )
    return token_response(context, user, session, refresh)


def token_response(context, user, session, refresh):
    settings = context.settings
    return {
        "access_token": create_access_token(user, session, context.secret, settings.access_minutes),
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.access_minutes * 60,
        "user": user_out(user),
    }


async def perform_login(context: ServiceContext, account: str, password: str):
    await auth_rate(context, "login", limit=30)
    from peabean.api.services.limits import rate_limit

    await rate_limit(context, "login-account", account.strip().lower(), limit=10, seconds=900)
    user = await User.filter(Q(username=account.strip().lower()) | Q(email=account.strip().lower())).first()
    valid = await asyncio.to_thread(verify_password, password, user.password_hash if user else DUMMY_HASH)
    if not valid or user is None:
        fail(401, "invalid_credentials", "账号或密码不正确")
    async with in_transaction():
        locked = await User.filter(id=user.id).select_for_update().get()
        if locked.password_hash != user.password_hash:
            fail(401, "invalid_credentials", "密码已发生变化，请重试")
        if locked.is_banned or locked.deletion_requested_at:
            fail(403, "account_unavailable", "账号已停用或正在注销；注销恢复请使用邮箱恢复入口")
        return await issue_session(context, locked)


async def consume_action(context: ServiceContext, token: str, purpose: str, new_password: str | None = None):
    action = await ActionToken.get_or_none(
        token_hash=hash_token(token), purpose=purpose, consumed_at=None, expires_at__gt=now()
    )
    if action is None:
        fail(400, "invalid_action_token", "链接已使用或已过期")
    new_hash = await asyncio.to_thread(get_password_hash, new_password) if purpose == "reset" else None
    async with in_transaction():
        user = await User.filter(id=action.user_id).select_for_update().get()
        action = await ActionToken.get(id=action.id)
        if (
            action.consumed_at
            or action.expires_at <= now()
            or action.extra.get("auth_version") != user.auth_version
        ):
            fail(400, "invalid_action_token", "链接已使用或已失效")
        if user.is_banned or (user.deletion_requested_at and purpose != "restore"):
            fail(403, "account_unavailable", "账号不可用")
        if purpose == "verify":
            user.email_verified = True
        elif purpose == "reset":
            user.password_hash = new_hash
            user.auth_version += 1
            await Session.filter(user=user).update(revoked=True)
        elif purpose == "email":
            email = action.extra["email"]
            if await User.filter(email=email).exclude(id=user.id).exists():
                fail(409, "email_in_use", "该邮箱已被其他账号使用")
            user.email, user.email_verified = email, True
            user.auth_version += 1
            await Session.filter(user=user).update(revoked=True)
        elif purpose == "restore":
            if not user.deletion_requested_at or user.deletion_requested_at <= now() - timedelta(
                days=context.settings.deletion_grace_days
            ):
                fail(400, "restore_expired", "账号不在可恢复期间")
            user.deletion_requested_at = None
            user.auth_version += 1
        action.consumed_at = now()
        await action.save(update_fields=["consumed_at"])
        await user.save()
    return {"message": "操作成功，请重新登录。"}
