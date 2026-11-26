from fastapi import APIRouter, Request

from peabean.api.routes.dependencies import VerifiedUser, service_context
from peabean.api.routes.responses import to_response
from peabean.api.schemas import FolderInput, TagInput
from peabean.api.services import classification as service

router = APIRouter(tags=["个人作品库"])


@router.get("/palettes")
async def palettes(user: VerifiedUser):
    return to_response(await service.palettes(user=user))


@router.get("/folders")
async def folders(user: VerifiedUser):
    return to_response(await service.folders(user=user))


@router.post("/folders", status_code=201)
async def create_folder(body: FolderInput, request: Request, user: VerifiedUser):
    return to_response(await service.create_folder(body=body, context=service_context(request), user=user))


@router.patch("/folders/{folder_id}")
async def rename_folder(folder_id: str, body: FolderInput, user: VerifiedUser):
    return to_response(await service.rename_folder(folder_id=folder_id, body=body, user=user))


@router.delete("/folders/{folder_id}")
async def delete_folder(folder_id: str, user: VerifiedUser):
    return to_response(await service.delete_folder(folder_id=folder_id, user=user))


@router.get("/tags")
async def tags(user: VerifiedUser):
    return to_response(await service.tags(user=user))


@router.post("/tags", status_code=201)
async def create_tag(body: TagInput, request: Request, user: VerifiedUser):
    return to_response(await service.create_tag(body=body, context=service_context(request), user=user))


@router.patch("/tags/{tag_id}")
async def rename_tag(tag_id: str, body: TagInput, user: VerifiedUser):
    return to_response(await service.rename_tag(tag_id=tag_id, body=body, user=user))


@router.delete("/tags/{tag_id}")
async def delete_tag(tag_id: str, user: VerifiedUser):
    return to_response(await service.delete_tag(tag_id=tag_id, user=user))
