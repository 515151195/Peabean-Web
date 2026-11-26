"""基于 FastAPI 官方 full-stack 模板的 Argon2 / PyJWT 基础实现，扩展会话撤销。"""

import secrets
from datetime import datetime, timedelta, timezone
from hashlib import sha256

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

password_hash = PasswordHash((Argon2Hasher(),))
ALGORITHM = "HS256"
DUMMY_HASH = password_hash.hash("peabean-timing-only-not-a-user-password")


def now():
    return datetime.now(timezone.utc)


def hash_token(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def opaque_token() -> str:
    return secrets.token_urlsafe(32)


def get_password_hash(password: str) -> str:
    return password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return password_hash.verify(plain_password, hashed_password)
    except (ValueError, TypeError):
        return False


def create_access_token(user, session, secret: str, minutes: int) -> str:
    issued = now()
    return jwt.encode(
        {
            "sub": user.id,
            "sid": session.id,
            "ver": user.auth_version,
            "iat": issued,
            "exp": issued + timedelta(minutes=minutes),
            "iss": "peabean",
            "aud": "peabean-api",
            "type": "access",
        },
        secret,
        algorithm=ALGORITHM,
    )


def decode_access(token: str, secret: str) -> dict:
    return jwt.decode(
        token,
        secret,
        algorithms=[ALGORITHM],
        issuer="peabean",
        audience="peabean-api",
        options={"require": ["exp", "iat", "sub", "sid", "ver", "type"]},
    )
