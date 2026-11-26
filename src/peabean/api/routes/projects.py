from fastapi import APIRouter, Query, Request

from peabean.api.routes.dependencies import VerifiedUser, service_context
from peabean.api.routes.responses import to_response
from peabean.api.schemas import CopyInput, ProjectCreate, ProjectPatch, RevisionInput
from peabean.api.services import projects as service

router = APIRouter(tags=["个人作品库"])


@router.post("/projects", status_code=201)
async def create_project(body: ProjectCreate, request: Request, user: VerifiedUser):
    return to_response(await service.create_project(body=body, context=service_context(request), user=user))


@router.get("/projects")
async def list_projects(
    user: VerifiedUser,
    q: str = Query(default="", max_length=100),
    folder_id: str | None = None,
    tag_id: str | None = None,
    favorite: bool | None = None,
    trash: bool = False,
    sort: str = Query(default="updated", pattern="^(updated|created|title)$"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    return to_response(
        await service.list_projects(
            user=user,
            q=q,
            folder_id=folder_id,
            tag_id=tag_id,
            favorite=favorite,
            trash=trash,
            sort=sort,
            offset=offset,
            limit=limit,
        )
    )


@router.get("/projects/{project_id}")
async def get_project(project_id: str, user: VerifiedUser):
    return to_response(await service.get_project(project_id=project_id, user=user))


@router.patch("/projects/{project_id}")
async def update_project(project_id: str, body: ProjectPatch, user: VerifiedUser):
    return to_response(await service.update_project(project_id=project_id, body=body, user=user))


@router.delete("/projects/{project_id}")
async def trash_project(project_id: str, body: RevisionInput, user: VerifiedUser):
    return to_response(await service.trash_project(project_id=project_id, body=body, user=user))


@router.post("/projects/{project_id}/restore")
async def restore_project(project_id: str, body: RevisionInput, request: Request, user: VerifiedUser):
    return to_response(
        await service.restore_project(
            project_id=project_id, body=body, context=service_context(request), user=user
        )
    )


@router.delete("/projects/{project_id}/permanent")
async def purge_project(project_id: str, body: RevisionInput, request: Request, user: VerifiedUser):
    return to_response(
        await service.purge_project(
            project_id=project_id, body=body, context=service_context(request), user=user
        )
    )


@router.post("/projects/{project_id}/copy", status_code=201)
async def copy_project(project_id: str, body: CopyInput, request: Request, user: VerifiedUser):
    return to_response(
        await service.copy_project(
            project_id=project_id, body=body, context=service_context(request), user=user
        )
    )
