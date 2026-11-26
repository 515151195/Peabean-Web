from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer

from peabean.api.core.errors import fail
from peabean.api.core.security import decode_access, now
from peabean.api.models import Session, User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token")


async def current_user(request: Request, token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    try:
        payload = decode_access(token, request.app.state.secret)
        if payload["type"] != "access":
            raise ValueError("wrong token type")
        user = await User.get_or_none(id=payload["sub"])
        session = await Session.get_or_none(
            id=payload["sid"], user_id=payload["sub"], revoked=False, expires_at__gt=now()
        )
        if user is None or session is None or user.auth_version != payload["ver"]:
            raise ValueError("revoked")
    except (jwt.PyJWTError, ValueError, KeyError, TypeError):
        fail(401, "invalid_credentials", "登录已过期或已退出，请重新登录")
    if user.is_banned or user.deletion_requested_at:
        fail(403, "account_unavailable", "账号已停用或正在注销")
    request.state.session_id = session.id
    return user


async def verified_user(user: Annotated[User, Depends(current_user)]) -> User:
    if not user.email_verified:
        fail(403, "email_unverified", "请先验证邮箱")
    return user


async def admin_user(user: Annotated[User, Depends(verified_user)]) -> User:
    if not user.is_admin:
        fail(403, "admin_required", "需要管理员权限")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
VerifiedUser = Annotated[User, Depends(verified_user)]
AdminUser = Annotated[User, Depends(admin_user)]


def service_context(request: Request):
    from peabean.api.core.context import ServiceContext

    return ServiceContext(
        settings=request.app.state.settings,
        storage=request.app.state.storage,
        secret=request.app.state.secret,
        redis=request.app.state.redis,
        client_host=request.client.host if request.client else "unknown",
        user_agent=request.headers.get("user-agent", ""),
        session_id=getattr(request.state, "session_id", None),
    )
