"""FastAPI 应用组装入口；路由、生命周期与中间件在各自模块维护。"""

from fastapi import FastAPI

from .bootstrap.handlers import register_exception_handlers
from .bootstrap.lifespan import make_lifespan
from .core.config import Settings, get_settings
from .middleware.http import register_http_middleware
from .routes import register_routes


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="Peabean API",
        version="0.2.0",
        description="拼豆图纸转换、账号与个人作品库。除邮件操作及只读分享外，业务接口均要求登录。",
        lifespan=make_lifespan(settings),
    )
    register_http_middleware(app, settings)
    register_exception_handlers(app)
    register_routes(app)
    return app


app = create_app()
