"""ORM 数据模型。"""

from tortoise import fields, models

from .base import Base


class MailMessage(Base):
    recipient = fields.CharField(max_length=254)
    subject = fields.CharField(max_length=200)
    body = fields.TextField()
    status = fields.CharField(max_length=12, default="queued", db_index=True)
    attempts = fields.IntField(default=0)
    next_attempt_at = fields.DatetimeField(null=True)
    last_error = fields.CharField(max_length=100, default="")


class RateBucket(models.Model):
    key = fields.CharField(max_length=64, primary_key=True)
    count = fields.IntField(default=0)
    expires_at = fields.DatetimeField(db_index=True)


class Audit(models.Model):
    id = fields.IntField(primary_key=True)
    actor_id = fields.CharField(max_length=32)
    action = fields.CharField(max_length=50)
    target_id = fields.CharField(max_length=32)
    reason = fields.CharField(max_length=300, default="")
    created_at = fields.DatetimeField(auto_now_add=True)
