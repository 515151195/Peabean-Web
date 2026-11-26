import asyncio

from tortoise.transactions import in_transaction

from peabean.api.core.context import ServiceContext
from peabean.api.core.downloads import FileDownload
from peabean.api.core.errors import fail
from peabean.api.core.uploads import UploadSource
from peabean.api.models import Asset, User, new_id
from peabean.api.schemas.responses import page
from peabean.api.services.access import lock_user, reserve_bytes
from peabean.api.services.limits import rate_limit
from peabean.converter import _load_image


async def upload_image(*, context: ServiceContext, user: User, file: UploadSource):
    await rate_limit(context, "upload", user.id, limit=60, seconds=3600)
    settings, storage = context.settings, context.storage
    asset_id = new_id()
    key = f"originals/{user.id}/{asset_id}.image"
    path = storage.path(key)
    filename = (file.filename or "image").replace("\\", "/").rsplit("/", 1)[-1][:255]
    size = await receive_upload(file, path, settings.upload_bytes)
    try:
        try:
            metadata = await asyncio.to_thread(inspect_upload, path)
        except ValueError as exc:
            fail(422, "invalid_image", str(exc))
        async with in_transaction():
            locked = await lock_user(user)
            reserve_bytes(locked, settings, size)
            asset = await Asset.create(
                id=asset_id,
                owner=locked,
                filename=filename,
                storage_key=key,
                size=size,
                media_type={"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}[
                    metadata["format"]
                ],
                width=metadata["width"],
                height=metadata["height"],
            )
            await locked.save(update_fields=["used_bytes"])
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return {
        "id": asset.id,
        "filename": filename,
        "size": size,
        "width": asset.width,
        "height": asset.height,
        "url": f"/api/v1/assets/{asset.id}",
    }


async def get_asset(*, asset_id: str, context: ServiceContext, user: User):
    asset = await Asset.get_or_none(id=asset_id, owner=user)
    if asset is None:
        fail(404, "not_found", "原图不存在")
    path = context.storage.path(asset.storage_key)
    if not path.is_file():
        fail(404, "file_missing", "原图文件不可用")
    return FileDownload(path, media_type=asset.media_type, headers={"Cache-Control": "private, no-store"})


async def delete_asset(*, asset_id: str, context: ServiceContext, user: User):
    async with in_transaction():
        locked = await lock_user(user)
        asset = await Asset.get_or_none(id=asset_id, owner=user)
        if asset is None:
            fail(404, "not_found", "原图不存在")
        if (
            await asset.versions.all().exists()
            or await asset.jobs.filter(status__in=["queued", "running"]).exists()
        ):
            fail(409, "asset_in_use", "原图已被作品版本或任务引用，不能单独删除")
        reserve_bytes(locked, context.settings, -asset.size)
        await asset.delete()
        await locked.save(update_fields=["used_bytes"])
    context.storage.path(asset.storage_key).unlink(missing_ok=True)
    return {"message": "原图已删除"}


async def list_assets(*, user: User, offset: int, limit: int):
    query = Asset.filter(owner=user).order_by("-created_at")
    rows = await query.offset(offset).limit(limit)
    return page(
        [
            {
                "id": row.id,
                "filename": row.filename,
                "size": row.size,
                "width": row.width,
                "height": row.height,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        await query.count(),
        offset,
        limit,
    )


async def receive_upload(file: UploadSource, target, limit: int):
    target.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    try:
        with target.open("xb") as stream:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > limit:
                    fail(413, "file_too_large", f"文件不能超过 {limit // (1024 * 1024)} MiB")
                await asyncio.to_thread(stream.write, chunk)
        if total == 0:
            fail(422, "empty_file", "上传图片不能为空")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    return total


def inspect_upload(path):
    image, metadata, _ = _load_image(path)
    image.close()
    return metadata
