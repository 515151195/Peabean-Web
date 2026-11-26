from fastapi import APIRouter, Query, Request, UploadFile

from peabean.api.routes.dependencies import VerifiedUser, service_context
from peabean.api.routes.responses import to_response
from peabean.api.services import assets as service

router = APIRouter(prefix="/assets", tags=["图片上传"])


@router.post("", status_code=201)
async def upload_image(request: Request, user: VerifiedUser, file: UploadFile):
    return to_response(await service.upload_image(context=service_context(request), user=user, file=file))


@router.get("/{asset_id}")
async def get_asset(asset_id: str, request: Request, user: VerifiedUser):
    return to_response(
        await service.get_asset(asset_id=asset_id, context=service_context(request), user=user)
    )


@router.delete("/{asset_id}")
async def delete_asset(asset_id: str, request: Request, user: VerifiedUser):
    return to_response(
        await service.delete_asset(asset_id=asset_id, context=service_context(request), user=user)
    )


@router.get("")
async def list_assets(user: VerifiedUser, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    return to_response(await service.list_assets(user=user, offset=offset, limit=limit))
