import asyncio
import shutil
from copy import deepcopy

from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from peabean.api.core.context import ServiceContext
from peabean.api.core.errors import fail
from peabean.api.core.security import now
from peabean.api.infrastructure.storage import discard_uncommitted_artifacts
from peabean.api.models import Asset, Job, Project, Share, User, Version, new_id
from peabean.api.schemas import CopyInput, ProjectCreate, ProjectPatch, RevisionInput
from peabean.api.schemas.responses import page, project_out, version_out
from peabean.api.services.access import (
    check_revision,
    lock_user,
    owned_project,
    project_capacity,
    reserve_bytes,
    validate_classification,
)
from peabean.api.services.patterns import public_pattern, render_pattern


async def create_project(*, body: ProjectCreate, context: ServiceContext, user: User):
    async with in_transaction():
        await lock_user(user)
        await project_capacity(user.id, context.settings)
        tag_ids = await validate_classification(user.id, body.folder_id, body.tag_ids)
        project = await Project.create(
            owner=user,
            title=body.title,
            description=body.description,
            folder_id=body.folder_id,
            tag_ids=tag_ids,
        )
    return project_out(project)


async def list_projects(
    *,
    user: User,
    q: str,
    folder_id: str | None,
    tag_id: str | None,
    favorite: bool | None,
    trash: bool,
    sort: str,
    offset: int,
    limit: int,
):
    query = (
        Project.filter(owner=user, deleted_at__not_isnull=True)
        if trash
        else Project.filter(owner=user, deleted_at=None)
    )
    if q:
        query = query.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if folder_id is not None:
        query = query.filter(folder_id=None if folder_id == "root" else folder_id)
    if favorite is not None:
        query = query.filter(favorite=favorite)
    query = query.order_by({"updated": "-updated_at", "created": "-created_at", "title": "title"}[sort], "id")
    if tag_id:
        # 每用户有明确作品上限，小集合内过滤保证 SQLite/MySQL 行为一致。
        rows = [row for row in await query if tag_id in row.tag_ids]
        return page([project_out(row) for row in rows[offset : offset + limit]], len(rows), offset, limit)
    return page(
        [project_out(row) for row in await query.offset(offset).limit(limit)],
        await query.count(),
        offset,
        limit,
    )


async def get_project(*, project_id: str, user: User):
    return project_out(await owned_project(user.id, project_id))


async def update_project(*, project_id: str, body: ProjectPatch, user: User):
    async with in_transaction():
        await lock_user(user)
        project = await owned_project(user.id, project_id, lock=True)
        check_revision(project, body.expected_revision)
        changes = body.model_dump(exclude_unset=True, exclude={"expected_revision"})
        folder_id = changes.get("folder_id", project.folder_id)
        tag_ids = await validate_classification(user.id, folder_id, changes.get("tag_ids", project.tag_ids))
        for key, value in changes.items():
            setattr(project, key, tag_ids if key == "tag_ids" else value)
        project.revision += 1
        await project.save()
    return project_out(project)


async def trash_project(*, project_id: str, body: RevisionInput, user: User):
    async with in_transaction():
        await lock_user(user)
        project = await owned_project(user.id, project_id, lock=True)
        check_revision(project, body.expected_revision)
        project.deleted_at, project.revision = now(), project.revision + 1
        await project.save(update_fields=["deleted_at", "revision", "updated_at"])
        await Share.filter(project=project).update(revoked=True)
        await Job.filter(project=project, status__in=["queued", "running"]).update(
            status="cancelled",
            error_code="project_deleted",
            error_message="作品已移入回收站",
            updated_at=now(),
        )
    return project_out(project)


async def restore_project(*, project_id: str, body: RevisionInput, context: ServiceContext, user: User):
    from datetime import timedelta

    async with in_transaction():
        await lock_user(user)
        project = await owned_project(user.id, project_id, trash=True, lock=True)
        check_revision(project, body.expected_revision)
        if project.deleted_at is None:
            fail(409, "not_in_trash", "作品未在回收站")
        if project.deleted_at <= now() - timedelta(days=context.settings.trash_days):
            fail(410, "trash_expired", "作品已超过恢复期限")
        project.deleted_at, project.revision = None, project.revision + 1
        await project.save(update_fields=["deleted_at", "revision", "updated_at"])
    return project_out(project)


async def purge_project(*, project_id: str, body: RevisionInput, context: ServiceContext, user: User):
    from peabean.api.services.deletion import purge_owned_project

    await purge_owned_project(
        context.settings,
        context.storage,
        user.id,
        project_id,
        expected_revision=body.expected_revision,
        require_trash=True,
    )
    return {"message": "作品及其版本已永久删除；无引用原图会在清理任务中回收"}


async def copy_project(*, project_id: str, body: CopyInput, context: ServiceContext, user: User):
    project = await owned_project(user.id, project_id)
    if not project.current_version_id:
        fail(409, "empty_project", "作品尚无图纸，不能复制")
    version = await Version.get(id=project.current_version_id, project=project)
    return await copy_into_library(
        context, user, version, body, default_title=project.title + "（副本）", include_source=True
    )


async def copy_into_library(
    context, user, version, body, *, default_title, include_source=False, share_id=None
):
    pattern = deepcopy(version.pattern) if include_source else public_pattern(version.pattern)
    # 复制先在暂存目录完成文件生成，再用一个事务创建作品和版本，失败不留下空作品。
    storage, settings = context.storage, context.settings
    version_id, project_id = new_id(), new_id()
    staging = storage.path(f"staging/{version_id}")
    destination = None
    committed = False
    try:
        asset = (
            await Asset.get_or_none(id=version.asset_id, owner=user)
            if include_source and version.asset_id
            else None
        )
        size = await asyncio.to_thread(
            render_pattern, pattern, staging, storage.path(asset.storage_key) if asset else None
        )
        async with in_transaction():
            owner = await lock_user(user)
            if share_id:
                share = await Share.get_or_none(id=share_id, revoked=False, expires_at__gt=now())
                if share is None or not await Project.filter(id=share.project_id, deleted_at=None).exists():
                    fail(404, "share_unavailable", "分享链接已失效，请重新获取")
            await project_capacity(user.id, settings)
            await validate_classification(user.id, body.folder_id, [])
            reserve_bytes(owner, settings, size)
            project = await Project.create(
                id=project_id,
                owner=user,
                title=body.title or default_title[:100],
                folder_id=body.folder_id,
                revision=1,
                next_version_number=2,
                current_version_id=version_id,
            )
            key = f"versions/{owner.id}/{version_id}"
            destination = storage.path(key)
            destination.parent.mkdir(parents=True, exist_ok=True)
            staging.rename(destination)
            copied = await Version.create(
                id=version_id,
                project=project,
                asset=asset,
                number=1,
                kind="copied",
                pattern=pattern,
                storage_bytes=size,
                artifacts_key=key,
            )
            await owner.save(update_fields=["used_bytes"])
        committed = True
        return {"project": project_out(project), "version": version_out(copied)}
    finally:
        if staging.exists():
            await asyncio.to_thread(shutil.rmtree, staging, True)
        if destination and not committed and destination.exists():
            await discard_uncommitted_artifacts(destination, version_id)
