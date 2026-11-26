"""HTTP 路由注册。"""

from fastapi import FastAPI


def register_routes(app: FastAPI):
    from . import admin, assets, auth, classification, jobs, projects, shares, system, users, versions

    app.include_router(system.router)
    for router in (
        auth.router,
        users.router,
        assets.router,
        classification.router,
        projects.router,
        jobs.router,
        versions.router,
        shares.router,
        admin.router,
    ):
        app.include_router(router, prefix="/api/v1")
