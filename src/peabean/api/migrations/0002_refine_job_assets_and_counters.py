from tortoise import migrations
from tortoise.migrations import operations as ops
from tortoise.fields.base import OnDelete
from tortoise import fields


class Migration(migrations.Migration):
    dependencies = [("models", "0001_initial_backend")]

    initial = False

    operations = [
        ops.AlterField(
            model_name="Job",
            name="asset",
            field=fields.ForeignKeyField(
                "models.Asset",
                source_field="asset_id",
                null=True,
                db_constraint=True,
                to_field="id",
                related_name="jobs",
                on_delete=OnDelete.SET_NULL,
            ),
        ),
    ]
