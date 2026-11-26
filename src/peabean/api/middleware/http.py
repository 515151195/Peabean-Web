import logging
from uuid import uuid4

from fastapi import HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class BodyLimitMiddleware:
    def __init__(self, app, maximum=22 * 1024 * 1024):
        self.app, self.maximum = app, maximum

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        try:
            length = int(headers.get(b"content-length", b"0"))
        except ValueError:
            length = 0
        if length > self.maximum:
            return await JSONResponse(
                {"detail": {"code": "body_too_large", "message": "请求体超过 22 MiB"}}, status_code=413
            )(scope, receive, send)
        total = 0

        async def limited_receive():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > self.maximum:
                raise HTTPException(413, {"code": "body_too_large", "message": "请求体超过 22 MiB"})
            return message

        await self.app(scope, limited_receive, send)


def register_http_middleware(app, settings):
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        # 日志只记录路由模板，避免写出分享令牌、邮箱操作 token 和查询串。
        route = request.scope.get("route")
        logger.info(
            "request id=%s method=%s route=%s status=%s",
            request.state.request_id,
            request.method,
            getattr(route, "path", "unmatched"),
            response.status_code,
        )
        return response
