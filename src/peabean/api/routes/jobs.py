from fastapi import APIRouter, Header, Query, Request

from peabean.api.routes.dependencies import VerifiedUser, service_context
from peabean.api.routes.responses import to_response
from peabean.api.schemas import ConversionCreate, RevisionInput
from peabean.api.services import jobs as service

router = APIRouter(tags=["个人作品库"])


@router.post("/projects/{project_id}/conversions", status_code=202)
async def create_conversion(
    project_id: str,
    body: ConversionCreate,
    request: Request,
    user: VerifiedUser,
    idempotency_key: str | None = Header(default=None, max_length=100),
):
    return to_response(
        await service.create_conversion(
            project_id=project_id,
            body=body,
            context=service_context(request),
            user=user,
            idempotency_key=idempotency_key,
        )
    )


@router.get("/jobs")
async def list_jobs(user: VerifiedUser, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    return to_response(await service.list_jobs(user=user, offset=offset, limit=limit))


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, user: VerifiedUser):
    return to_response(await service.get_job(job_id=job_id, user=user))


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(job_id: str, user: VerifiedUser):
    return to_response(await service.cancel_job(job_id=job_id, user=user))


@router.post("/jobs/{job_id}/retry", status_code=202)
async def retry_job(job_id: str, body: RevisionInput, request: Request, user: VerifiedUser):
    return to_response(
        await service.retry_job(job_id=job_id, body=body, context=service_context(request), user=user)
    )
