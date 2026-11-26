from fastapi import APIRouter, Query

from peabean.api.routes.dependencies import AdminUser
from peabean.api.routes.responses import to_response
from peabean.api.schemas import BanInput
from peabean.api.services import admin as service

router = APIRouter(prefix="/admin", tags=["管理员"])


@router.get("/users")
async def list_users(
    user: AdminUser,
    q: str = Query("", max_length=100),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
):
    return to_response(await service.list_users(user=user, q=q, offset=offset, limit=limit))


@router.post("/users/{user_id}/ban")
async def ban_user(user_id: str, body: BanInput, user: AdminUser):
    return to_response(await service.ban_user(user_id=user_id, body=body, user=user))


@router.get("/jobs")
async def jobs(
    user: AdminUser,
    status: str | None = Query(default=None, pattern="^(queued|running|succeeded|failed|cancelled)$"),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
):
    return to_response(await service.jobs(user=user, status=status, offset=offset, limit=limit))


@router.get("/statistics")
async def statistics(user: AdminUser):
    return to_response(await service.statistics(user=user))


@router.get("/audit")
async def audit(user: AdminUser, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    return to_response(await service.audit(user=user, offset=offset, limit=limit))


@router.get("/projects/{project_id}/private")
async def inspect_private(
    project_id: str, user: AdminUser, reason: str = Query(min_length=5, max_length=300)
):
    return to_response(await service.inspect_private(project_id=project_id, user=user, reason=reason))
