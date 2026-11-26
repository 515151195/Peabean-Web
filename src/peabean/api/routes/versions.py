from fastapi import APIRouter, Request

from peabean.api.routes.dependencies import VerifiedUser, service_context
from peabean.api.routes.responses import to_response
from peabean.api.schemas import GridSave, RevisionInput
from peabean.api.services import versions as service

router = APIRouter(tags=["个人作品库"])


@router.get("/projects/{project_id}/versions")
async def list_versions(project_id: str, user: VerifiedUser):
    return to_response(await service.list_versions(project_id=project_id, user=user))


@router.get("/projects/{project_id}/versions/{version_id}")
async def get_version(project_id: str, version_id: str, user: VerifiedUser):
    return to_response(await service.get_version(project_id=project_id, version_id=version_id, user=user))


@router.post("/projects/{project_id}/versions/{version_id}/activate")
async def activate_version(project_id: str, version_id: str, body: RevisionInput, user: VerifiedUser):
    return to_response(
        await service.activate_version(project_id=project_id, version_id=version_id, body=body, user=user)
    )


@router.post("/projects/{project_id}/versions", status_code=201)
async def save_grid(project_id: str, body: GridSave, request: Request, user: VerifiedUser):
    return to_response(
        await service.save_grid(project_id=project_id, body=body, context=service_context(request), user=user)
    )


@router.delete("/projects/{project_id}/versions/{version_id}")
async def delete_version(
    project_id: str, version_id: str, body: RevisionInput, request: Request, user: VerifiedUser
):
    return to_response(
        await service.delete_version(
            project_id=project_id,
            version_id=version_id,
            body=body,
            context=service_context(request),
            user=user,
        )
    )


@router.get("/projects/{project_id}/versions/{version_id}/files/{filename}")
async def download_file(
    project_id: str, version_id: str, filename: str, request: Request, user: VerifiedUser
):
    return to_response(
        await service.download_file(
            project_id=project_id,
            version_id=version_id,
            filename=filename,
            context=service_context(request),
            user=user,
        )
    )
