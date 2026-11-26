from fastapi import APIRouter, Request, UploadFile

from peabean.api.routes.dependencies import CurrentUser, VerifiedUser, service_context
from peabean.api.routes.responses import to_response
from peabean.api.schemas import ConfirmPassword, EmailChange, PasswordChange, ProfilePatch
from peabean.api.services import users as service

router = APIRouter(prefix="/users/me", tags=["个人账号"])


@router.get("")
async def me(user: CurrentUser):
    return to_response(await service.me(user=user))


@router.patch("")
async def update_profile(body: ProfilePatch, user: CurrentUser):
    return to_response(await service.update_profile(body=body, user=user))


@router.post("/password")
async def change_password(body: PasswordChange, user: CurrentUser):
    return to_response(await service.change_password(body=body, user=user))


@router.post("/email")
async def change_email(body: EmailChange, request: Request, user: CurrentUser):
    return to_response(await service.change_email(body=body, context=service_context(request), user=user))


@router.get("/quota")
async def quota(request: Request, user: CurrentUser):
    return to_response(await service.quota(context=service_context(request), user=user))


@router.delete("", status_code=202)
async def request_deletion(body: ConfirmPassword, request: Request, user: CurrentUser):
    return to_response(await service.request_deletion(body=body, context=service_context(request), user=user))


@router.post("/avatar")
async def upload_avatar(request: Request, user: VerifiedUser, file: UploadFile):
    return to_response(await service.upload_avatar(context=service_context(request), user=user, file=file))


@router.get("/avatar")
async def get_avatar(request: Request, user: CurrentUser):
    return to_response(await service.get_avatar(context=service_context(request), user=user))


@router.delete("/avatar")
async def delete_avatar(request: Request, user: CurrentUser):
    return to_response(await service.delete_avatar(context=service_context(request), user=user))
