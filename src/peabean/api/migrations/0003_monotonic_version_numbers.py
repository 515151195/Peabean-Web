from tortoise import migrations
from tortoise.migrations import operations as ops
from tortoise import fields


class Migration(migrations.Migration):
    dependencies = [("models", "0002_refine_job_assets_and_counters")]

    initial = False

    operations = [
        ops.AddField(
            model_name="Project",
            name="next_version_number",
            field=fields.IntField(default=1),
        ),
    ]
