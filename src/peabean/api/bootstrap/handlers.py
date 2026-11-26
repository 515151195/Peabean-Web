import logging

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from tortoise.exceptions import IntegrityError

logger = logging.getLogger(__name__)


def register_exception_handlers(app):
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        detail = (
            exc.detail if isinstance(exc.detail, dict) else {"code": "http_error", "message": str(exc.detail)}
        )
        return JSONResponse(
            {"detail": detail, "request_id": getattr(request.state, "request_id", "")},
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # 不把 input 返回给客户端，避免密码、token 出现在校验错误里。
        errors = [
            {"location": list(error["loc"]), "message": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse(
            {"detail": {"code": "validation_error", "message": "请求参数不正确", "errors": errors}},
            status_code=422,
        )

    @app.exception_handler(IntegrityError)
    async def conflict(request: Request, exc: IntegrityError):
        return JSONResponse(
            {"detail": {"code": "data_conflict", "message": "记录已存在或被其他操作修改，请刷新后重试"}},
            status_code=409,
        )

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        logger.exception("未处理的请求异常 request_id=%s", getattr(request.state, "request_id", ""))
        return JSONResponse(
            {
                "detail": {"code": "internal_error", "message": "服务暂时不可用，请稍后重试"},
                "request_id": getattr(request.state, "request_id", ""),
            },
            status_code=500,
        )
