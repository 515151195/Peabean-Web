import html

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from peabean.api.core.errors import fail
from peabean.api.routes.dependencies import CurrentUser, service_context
from peabean.api.routes.responses import to_response
from peabean.api.schemas import EmailInput, Login, RefreshInput, Register, ResetPassword, TokenInput
from peabean.api.services import auth as service
from peabean.api.services.limits import auth_rate

router = APIRouter(prefix="/auth", tags=["账号与登录"])


@router.post("/register", status_code=201)
async def register(body: Register, request: Request):
    return to_response(await service.register(body=body, context=service_context(request)))


@router.post("/login")
async def login(body: Login, request: Request):
    return to_response(await service.login(body=body, context=service_context(request)))


@router.post("/token", include_in_schema=True)
async def swagger_login(request: Request, username: str = Form(), password: str = Form()):
    "供 Swagger Authorize 使用，username 可填写用户名或邮箱。"
    return to_response(
        await service.swagger_login(context=service_context(request), username=username, password=password)
    )


@router.post("/refresh")
async def refresh(body: RefreshInput, request: Request):
    return to_response(await service.refresh(body=body, context=service_context(request)))


@router.post("/logout")
async def logout(request: Request, user: CurrentUser):
    return to_response(await service.logout(context=service_context(request), user=user))


@router.post("/logout-all")
async def logout_all(user: CurrentUser):
    return to_response(await service.logout_all(user=user))


@router.get("/sessions")
async def list_sessions(request: Request, user: CurrentUser):
    return to_response(await service.list_sessions(context=service_context(request), user=user))


@router.delete("/sessions/{session_id}")
async def revoke_session(session_id: str, user: CurrentUser):
    return to_response(await service.revoke_session(session_id=session_id, user=user))


@router.post("/verification-email")
async def resend_verification(request: Request, user: CurrentUser):
    return to_response(await service.resend_verification(context=service_context(request), user=user))


@router.post("/forgot-password")
async def forgot_password(body: EmailInput, request: Request):
    return to_response(await service.forgot_password(body=body, context=service_context(request)))


@router.post("/restore-request")
async def restore_request(body: EmailInput, request: Request):
    return to_response(await service.restore_request(body=body, context=service_context(request)))


@router.post("/verify-email")
async def verify_email(body: TokenInput, request: Request):
    return to_response(await service.verify_email(body=body, context=service_context(request)))


@router.post("/reset-password")
async def reset_password(body: ResetPassword, request: Request):
    return to_response(await service.reset_password(body=body, context=service_context(request)))


@router.post("/confirm-email-change")
async def confirm_email(body: TokenInput, request: Request):
    return to_response(await service.confirm_email(body=body, context=service_context(request)))


@router.post("/restore")
async def restore(body: TokenInput, request: Request):
    return to_response(await service.restore(body=body, context=service_context(request)))


@router.get("/action", response_class=HTMLResponse, include_in_schema=False)
async def action_page(purpose: str, token: str):
    from peabean.api.infrastructure.mail import LABELS

    if purpose not in LABELS or not 20 <= len(token) <= 200:
        fail(400, "invalid_action", "操作链接格式不正确")
    label = LABELS[purpose]
    password_field = (
        '<label>新密码（10～128 字符）<input name="new_password" type="password" minlength="10" maxlength="128" required></label>'
        if purpose == "reset"
        else ""
    )
    return HTMLResponse(
        f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Peabean · {label}</title><body style="font:18px/1.8 system-ui;max-width:520px;margin:60px auto;padding:20px"><h1>{label}</h1><form method="post" action="/api/v1/auth/action"><input type="hidden" name="purpose" value="{purpose}"><input type="hidden" name="token" value="{html.escape(token, quote=True)}">{password_field}<p><button type="submit">确认{label}</button></p></form></body></html>''',
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
        },
    )


@router.post("/action", response_class=HTMLResponse, include_in_schema=False)
async def action_form(
    request: Request,
    purpose: str = Form(),
    token: str = Form(),
    new_password: str | None = Form(default=None),
):
    context = service_context(request)
    await auth_rate(context, "action", limit=60)
    if purpose not in {"verify", "reset", "email", "restore"} or not 20 <= len(token) <= 200:
        fail(400, "invalid_action", "操作链接格式不正确")
    if purpose == "reset" and (new_password is None or not 10 <= len(new_password) <= 128):
        fail(422, "invalid_password", "新密码长度应为 10～128 字符")
    await service.consume_action(context, token, purpose, new_password)
    return HTMLResponse(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>操作成功</title><p>操作成功，请返回网站重新登录。</p></html>',
        headers={"Cache-Control": "no-store"},
    )
