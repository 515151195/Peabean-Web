from fastapi import APIRouter, Request

from peabean.api.routes.dependencies import VerifiedUser, service_context
from peabean.api.routes.responses import to_response
from peabean.api.schemas import CopyInput, ShareCreate
from peabean.api.services import shares as service

router = APIRouter(tags=["作品分享"])


@router.post("/projects/{project_id}/shares", status_code=201)
async def create_share(project_id: str, body: ShareCreate, request: Request, user: VerifiedUser):
    return to_response(
        await service.create_share(
            project_id=project_id, body=body, context=service_context(request), user=user
        )
    )


@router.get("/projects/{project_id}/shares")
async def list_shares(project_id: str, user: VerifiedUser):
    return to_response(await service.list_shares(project_id=project_id, user=user))


@router.delete("/projects/{project_id}/shares/{share_id}")
async def revoke_share(project_id: str, share_id: str, user: VerifiedUser):
    return to_response(await service.revoke_share(project_id=project_id, share_id=share_id, user=user))


@router.get("/shared/{token}")
async def view_share(token: str, request: Request):
    return to_response(await service.view_share(token=token, context=service_context(request)))


@router.get("/shared/{token}/files/{filename}")
async def download_shared_file(token: str, filename: str, request: Request):
    return to_response(
        await service.download_shared_file(token=token, filename=filename, context=service_context(request))
    )


@router.post("/shared/{token}/copy", status_code=201)
async def copy_shared(token: str, body: CopyInput, request: Request, user: VerifiedUser):
    return to_response(
        await service.copy_shared(token=token, body=body, context=service_context(request), user=user)
    )
