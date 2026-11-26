from tortoise.expressions import F
from tortoise.transactions import in_transaction

from peabean.api.core.context import ServiceContext
from peabean.api.core.errors import fail
from peabean.api.core.security import now
from peabean.api.models import Folder, Project, Tag, User
from peabean.api.schemas import FolderInput, TagInput
from peabean.api.services.access import lock_user
from peabean.palette import load_palette


async def palettes(*, user: User):
    return [load_palette().to_dict()]


async def folders(*, user: User):
    return [
        {"id": row.id, "name": row.name, "created_at": row.created_at}
        for row in await Folder.filter(owner=user).order_by("name")
    ]


async def create_folder(*, body: FolderInput, context: ServiceContext, user: User):
    async with in_transaction():
        await lock_user(user)
        if await Folder.filter(owner=user).count() >= context.settings.max_folders:
            fail(409, "folder_quota", "文件夹数量达到上限")
        if await Folder.filter(owner=user, name=body.name).exists():
            fail(409, "folder_exists", "文件夹名称已存在")
        row = await Folder.create(owner=user, name=body.name)
    return {"id": row.id, "name": row.name}


async def rename_folder(*, folder_id: str, body: FolderInput, user: User):
    async with in_transaction():
        await lock_user(user)
        folder = await Folder.get_or_none(id=folder_id, owner=user)
        if folder is None:
            fail(404, "not_found", "文件夹不存在")
        if await Folder.filter(owner=user, name=body.name).exclude(id=folder_id).exists():
            fail(409, "folder_exists", "文件夹名称已存在")
        folder.name = body.name
        await folder.save(update_fields=["name"])
    return {"id": folder.id, "name": folder.name}


async def delete_folder(*, folder_id: str, user: User):
    async with in_transaction():
        await lock_user(user)
        folder = await Folder.get_or_none(id=folder_id, owner=user)
        if folder is None:
            fail(404, "not_found", "文件夹不存在")
        await Project.filter(owner=user, folder=folder).update(
            folder_id=None, revision=F("revision") + 1, updated_at=now()
        )
        await folder.delete()
    return {"message": "文件夹已删除，其中的作品已移到根目录"}


async def tags(*, user: User):
    return [{"id": row.id, "name": row.name} for row in await Tag.filter(owner=user).order_by("name")]


async def create_tag(*, body: TagInput, context: ServiceContext, user: User):
    async with in_transaction():
        await lock_user(user)
        if await Tag.filter(owner=user).count() >= context.settings.max_tags:
            fail(409, "tag_quota", "标签数量达到上限")
        if await Tag.filter(owner=user, name=body.name).exists():
            fail(409, "tag_exists", "标签名称已存在")
        row = await Tag.create(owner=user, name=body.name)
    return {"id": row.id, "name": row.name}


async def rename_tag(*, tag_id: str, body: TagInput, user: User):
    async with in_transaction():
        await lock_user(user)
        row = await Tag.get_or_none(id=tag_id, owner=user)
        if row is None:
            fail(404, "not_found", "标签不存在")
        if await Tag.filter(owner=user, name=body.name).exclude(id=tag_id).exists():
            fail(409, "tag_exists", "标签名称已存在")
        row.name = body.name
        await row.save(update_fields=["name"])
    return {"id": row.id, "name": row.name}


async def delete_tag(*, tag_id: str, user: User):
    async with in_transaction():
        await lock_user(user)
        tag = await Tag.get_or_none(id=tag_id, owner=user)
        if tag is None:
            fail(404, "not_found", "标签不存在")
        for project in await Project.filter(owner=user):
            if tag_id in project.tag_ids:
                project.tag_ids = [key for key in project.tag_ids if key != tag_id]
                project.revision += 1
                await project.save(update_fields=["tag_ids", "revision", "updated_at"])
        await tag.delete()
    return {"message": "标签已删除，作品保留"}
