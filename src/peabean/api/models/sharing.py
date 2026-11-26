"""ORM 数据模型。"""

from tortoise import fields

from .base import Base


class Share(Base):
    owner = fields.ForeignKeyField("models.User", related_name="shares", on_delete=fields.CASCADE)
    project = fields.ForeignKeyField("models.Project", related_name="shares", on_delete=fields.CASCADE)
    version = fields.ForeignKeyField("models.Version", related_name="shares", on_delete=fields.CASCADE)
    token_hash = fields.CharField(max_length=64, unique=True)
    expires_at = fields.DatetimeField()
    revoked = fields.BooleanField(default=False)
