import asyncio
import shutil

from tortoise.transactions import in_transaction

from peabean.api.core.errors import fail
from peabean.api.models import Job, Project, Share, User, Version
from peabean.api.services.access import check_revision


async def remove_paths(storage, keys):
    for key in keys:
        path = storage.path(key)
        if path.is_dir():
            await asyncio.to_thread(shutil.rmtree, path, True)
        else:
            path.unlink(missing_ok=True)


async def purge_owned_project(
    settings, storage, owner_id, project_id, *, expected_revision=None, require_trash=False, older_than=None
):
    keys = []
    async with in_transaction():
        owner = await User.filter(id=owner_id).select_for_update().first()
        project = await Project.filter(id=project_id, owner_id=owner_id).select_for_update().first()
        if owner is None or project is None:
            fail(404, "not_found", "作品不存在")
        if expected_revision is not None:
            check_revision(project, expected_revision)
        if require_trash and project.deleted_at is None:
            fail(409, "trash_required", "请先将作品移入回收站")
        if older_than is not None and (project.deleted_at is None or project.deleted_at > older_than):
            return False
        versions = await Version.filter(project=project)
        keys = [row.artifacts_key for row in versions]
        freed = sum(row.storage_bytes for row in versions)
        await Job.filter(project=project).delete()
        await Share.filter(project=project).delete()
        await Version.filter(project=project).delete()
        await project.delete()
        owner.used_bytes = max(0, owner.used_bytes - freed)
        await owner.save(update_fields=["used_bytes"])
    await remove_paths(storage, keys)
    return True
