"""ORM 数据模型。"""

from tortoise import fields

from .base import Base


class User(Base):
    username = fields.CharField(max_length=32, unique=True)
    email = fields.CharField(max_length=254, unique=True)
    password_hash = fields.CharField(max_length=255)
    nickname = fields.CharField(max_length=50)
    bio = fields.CharField(max_length=500, default="")
    avatar_key = fields.CharField(max_length=255, null=True)
    avatar_bytes = fields.BigIntField(default=0)
    email_verified = fields.BooleanField(default=False)
    is_admin = fields.BooleanField(default=False)
    can_view_private = fields.BooleanField(default=False)
    is_banned = fields.BooleanField(default=False)
    auth_version = fields.IntField(default=0)
    used_bytes = fields.BigIntField(default=0)
    deletion_requested_at = fields.DatetimeField(null=True)


class Session(Base):
    user = fields.ForeignKeyField("models.User", related_name="sessions", on_delete=fields.CASCADE)
    refresh_hash = fields.CharField(max_length=64, unique=True)
    expires_at = fields.DatetimeField()
    revoked = fields.BooleanField(default=False)
    user_agent = fields.CharField(max_length=300, default="")


class ActionToken(Base):
    user = fields.ForeignKeyField("models.User", related_name="actions", on_delete=fields.CASCADE)
    token_hash = fields.CharField(max_length=64, unique=True)
    purpose = fields.CharField(max_length=20)
    expires_at = fields.DatetimeField()
    consumed_at = fields.DatetimeField(null=True)
    extra = fields.JSONField(default=dict)
