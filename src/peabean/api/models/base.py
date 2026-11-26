"""ORM 数据模型。"""

from uuid import uuid4

from tortoise import fields, models


def new_id():
    return uuid4().hex


class Base(models.Model):
    id = fields.CharField(max_length=32, primary_key=True, default=new_id)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        abstract = True


# 历史迁移通过此公开路径加载 ID 默认函数，移动文件不能改变其序列化路径。
new_id.__module__ = "peabean.api.models"
