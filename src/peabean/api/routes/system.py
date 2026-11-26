import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from tortoise import Tortoise

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health", tags=["服务状态"])
async def health():
    return {"status": "ok", "version": "0.2.0"}


@router.get("/ready", tags=["服务状态"])
async def ready(request: Request):
    settings = request.app.state.settings
    try:
        await Tortoise.get_connection("default").execute_query("SELECT 1")
        if settings.task_backend == "arq":
            await request.app.state.redis.ping()
    except Exception:
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready", "task_backend": settings.task_backend}
