"""ORM 数据模型。"""

from tortoise import fields

from .base import Base


class Job(Base):
    owner = fields.ForeignKeyField("models.User", related_name="jobs", on_delete=fields.CASCADE)
    project = fields.ForeignKeyField("models.Project", related_name="jobs", on_delete=fields.CASCADE)
    asset = fields.ForeignKeyField("models.Asset", related_name="jobs", null=True, on_delete=fields.SET_NULL)
    options = fields.JSONField(default=dict)
    base_revision = fields.IntField()
    status = fields.CharField(max_length=12, default="queued", db_index=True)
    progress = fields.IntField(default=0)
    attempts = fields.IntField(default=0)
    lease_token = fields.CharField(max_length=32, null=True)
    lease_expires_at = fields.DatetimeField(null=True)
    result_version_id = fields.CharField(max_length=32, null=True)
    error_code = fields.CharField(max_length=50, default="")
    error_message = fields.CharField(max_length=300, default="")
    request_key = fields.CharField(max_length=100, null=True)
    request_hash = fields.CharField(max_length=64)

    class Meta:
        unique_together = (("owner", "request_key"),)
