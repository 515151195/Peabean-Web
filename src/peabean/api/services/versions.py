import asyncio
import shutil

from tortoise.transactions import in_transaction

from peabean.api.core.context import ServiceContext
from peabean.api.core.errors import fail
from peabean.api.infrastructure.storage import discard_uncommitted_artifacts
from peabean.api.models import Asset, User, Version, new_id
from peabean.api.schemas import GridSave, RevisionInput
from peabean.api.schemas.responses import project_out, version_out
from peabean.api.services.access import check_revision, lock_user, owned_project, reserve_bytes
from peabean.api.services.artifacts import artifact_response
from peabean.api.services.limits import rate_limit
from peabean.api.services.patterns import edited_pattern, render_pattern


async def list_versions(*, project_id: str, user: User):
    project = await owned_project(user.id, project_id)
    return [version_out(row) for row in await Version.filter(project=project).order_by("-number")]


async def get_version(*, project_id: str, version_id: str, user: User):
    _, version = await owned_version(user.id, project_id, version_id)
    return {**version_out(version), "pattern": version.pattern}


async def activate_version(*, project_id: str, version_id: str, body: RevisionInput, user: User):
    async with in_transaction():
        await lock_user(user)
        project = await owned_project(user.id, project_id, lock=True)
        check_revision(project, body.expected_revision)
        if not await Version.filter(id=version_id, project=project).exists():
            fail(404, "not_found", "版本不存在")
        project.current_version_id, project.revision = version_id, project.revision + 1
        await project.save(update_fields=["current_version_id", "revision", "updated_at"])
    return project_out(project)


async def save_grid(*, project_id: str, body: GridSave, context: ServiceContext, user: User):
    await rate_limit(context, "save-grid", user.id, limit=60, seconds=3600)
    project, base = await owned_version(user.id, project_id, body.base_version_id)
    check_revision(project, body.expected_revision)
    try:
        pattern = edited_pattern(base.pattern, body.cells)
    except ValueError as exc:
        fail(422, "invalid_grid", str(exc))
    return await persist_rendered_version(
        context, user, project_id, body.expected_revision, pattern, base.asset_id
    )


async def delete_version(
    *, project_id: str, version_id: str, body: RevisionInput, context: ServiceContext, user: User
):
    async with in_transaction():
        owner = await lock_user(user)
        project = await owned_project(user.id, project_id, lock=True)
        check_revision(project, body.expected_revision)
        if project.current_version_id == version_id:
            fail(409, "current_version", "当前版本不能删除，请先切换到另一个版本")
        version = await Version.get_or_none(id=version_id, project=project)
        if version is None:
            fail(404, "not_found", "版本不存在")
        reserve_bytes(owner, context.settings, -version.storage_bytes)
        await version.delete()
        await owner.save(update_fields=["used_bytes"])
        project.revision += 1
        await project.save(update_fields=["revision", "updated_at"])
    await asyncio.to_thread(shutil.rmtree, context.storage.path(version.artifacts_key), True)
    return {"project": project_out(project), "message": "旧版本及其分享链接已删除"}


async def download_file(
    *, project_id: str, version_id: str, filename: str, context: ServiceContext, user: User
):
    _, version = await owned_version(user.id, project_id, version_id)
    return artifact_response(context.storage, version, filename)


async def owned_version(user_id, project_id, version_id):
    project = await owned_project(user_id, project_id)
    version = await Version.get_or_none(id=version_id, project=project)
    if version is None:
        fail(404, "not_found", "图纸版本不存在")
    return project, version


async def persist_rendered_version(
    context, user, project_id, expected_revision, pattern, asset_id, *, kind="edited"
):
    settings, storage = context.settings, context.storage
    version_id = new_id()
    staging = storage.path(f"staging/{version_id}")
    destination = None
    committed = False
    try:
        asset = await Asset.get_or_none(id=asset_id, owner=user) if asset_id else None
        size = await asyncio.to_thread(
            render_pattern, pattern, staging, storage.path(asset.storage_key) if asset else None
        )
        async with in_transaction():
            owner = await lock_user(user)
            project = await owned_project(owner.id, project_id, lock=True)
            check_revision(project, expected_revision)
            if await Version.filter(project=project).count() >= settings.max_versions:
                fail(409, "version_quota", "版本数量达到上限，请清理旧版本")
            reserve_bytes(owner, settings, size)
            key = f"versions/{owner.id}/{version_id}"
            destination = storage.path(key)
            destination.parent.mkdir(parents=True, exist_ok=True)
            staging.rename(destination)
            version = await Version.create(
                id=version_id,
                project=project,
                asset=asset,
                number=project.next_version_number,
                kind=kind,
                pattern=pattern,
                storage_bytes=size,
                artifacts_key=key,
            )
            project.current_version_id, project.revision = version_id, project.revision + 1
            project.next_version_number += 1
            await project.save(
                update_fields=["current_version_id", "revision", "next_version_number", "updated_at"]
            )
            await owner.save(update_fields=["used_bytes"])
        committed = True
        return {"project": project_out(project), "version": version_out(version)}
    finally:
        if staging.exists():
            await asyncio.to_thread(shutil.rmtree, staging, True)
        if destination and not committed and destination.exists():
            await discard_uncommitted_artifacts(destination, version_id)
