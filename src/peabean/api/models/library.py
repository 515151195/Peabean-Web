"""ORM 数据模型。"""

from tortoise import fields

from .base import Base


class Folder(Base):
    owner = fields.ForeignKeyField("models.User", related_name="folders", on_delete=fields.CASCADE)
    name = fields.CharField(max_length=80)

    class Meta:
        unique_together = (("owner", "name"),)


class Tag(Base):
    owner = fields.ForeignKeyField("models.User", related_name="tags", on_delete=fields.CASCADE)
    name = fields.CharField(max_length=40)

    class Meta:
        unique_together = (("owner", "name"),)


class Asset(Base):
    owner = fields.ForeignKeyField("models.User", related_name="assets", on_delete=fields.CASCADE)
    filename = fields.CharField(max_length=255)
    storage_key = fields.CharField(max_length=255)
    size = fields.BigIntField()
    media_type = fields.CharField(max_length=50)
    width = fields.IntField()
    height = fields.IntField()


class Project(Base):
    owner = fields.ForeignKeyField("models.User", related_name="projects", on_delete=fields.CASCADE)
    folder = fields.ForeignKeyField(
        "models.Folder", related_name="projects", null=True, on_delete=fields.SET_NULL
    )
    title = fields.CharField(max_length=100)
    description = fields.CharField(max_length=2000, default="")
    favorite = fields.BooleanField(default=False)
    tag_ids = fields.JSONField(default=list)
    revision = fields.IntField(default=0)
    next_version_number = fields.IntField(default=1)
    current_version_id = fields.CharField(max_length=32, null=True)
    deleted_at = fields.DatetimeField(null=True, db_index=True)


class Version(Base):
    project = fields.ForeignKeyField("models.Project", related_name="versions", on_delete=fields.CASCADE)
    asset = fields.ForeignKeyField(
        "models.Asset", related_name="versions", null=True, on_delete=fields.RESTRICT
    )
    number = fields.IntField()
    kind = fields.CharField(max_length=15)
    pattern = fields.JSONField()
    storage_bytes = fields.BigIntField()
    artifacts_key = fields.CharField(max_length=255)

    class Meta:
        unique_together = (("project", "number"),)
