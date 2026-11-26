"""防止重构后职责重新混入路由，并验证公开入口和历史迁移引用。"""

import ast
import importlib
from pathlib import Path

import peabean.api
from peabean.api.models import new_id

API = Path(peabean.api.__file__).parent


def imports_in(path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            yield from (name.name for name in node.names)


def test_services_do_not_import_http_or_routes():
    for path in (API / "services").glob("*.py"):
        for module in imports_in(path):
            assert not module.startswith(("fastapi", "starlette", "peabean.api.routes")), (path.name, module)


def test_business_routes_do_not_query_orm_directly():
    for path in (API / "routes").glob("*.py"):
        # 身份依赖读取会话；健康检查探测数据库，不属于业务端点。
        if path.stem in {"dependencies", "system"}:
            continue
        for module in imports_in(path):
            assert not module.startswith(("tortoise", "peabean.api.models")), (path.name, module)


def test_models_and_schemas_do_not_depend_on_services():
    for directory in ("models", "schemas"):
        for path in (API / directory).glob("*.py"):
            for module in imports_in(path):
                assert not module.startswith(("fastapi", "peabean.api.services", "peabean.api.routes")), (
                    path.name,
                    module,
                )


def test_existing_launch_and_migration_imports_still_resolve():
    from peabean.api.cli import admin, database, maintain, serve
    from peabean.api.main import app, create_app
    from peabean.api.worker import WorkerSettings

    assert all(callable(fn) for fn in (admin, database, maintain, serve, create_app))
    assert app.title == "Peabean API"
    assert WorkerSettings.functions[0].__name__ == "convert_job"
    assert new_id.__module__ == "peabean.api.models"
    for name in (
        "0001_initial_backend",
        "0002_refine_job_assets_and_counters",
        "0003_monotonic_version_numbers",
    ):
        assert importlib.import_module(f"peabean.api.migrations.{name}").Migration
