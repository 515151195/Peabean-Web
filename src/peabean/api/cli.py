import argparse
import asyncio
from getpass import getpass

from tortoise import Tortoise
from tortoise.transactions import in_transaction

from peabean.api.core.config import get_settings
from peabean.api.core.security import get_password_hash
from peabean.api.infrastructure.database import open_database
from peabean.api.models import Audit, User
from peabean.api.schemas import Register


def serve():
    parser = argparse.ArgumentParser(description="启动 Peabean FastAPI 后端")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    import uvicorn

    uvicorn.run("peabean.api.main:app", host=args.host, port=args.port, reload=args.reload, access_log=False)


def admin():
    parser = argparse.ArgumentParser(description="创建管理员或提升现有账号；不预置默认管理员")
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument(
        "--allow-private-content", action="store_true", help="显式授予管理员审计私有内容的权限"
    )
    args = parser.parse_args()

    async def run():
        settings = get_settings()
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        await open_database(settings)
        try:
            existing = await User.get_or_none(username=args.username.lower())
            if existing:
                if (
                    existing.email != args.email.lower()
                    or existing.is_banned
                    or existing.deletion_requested_at
                ):
                    raise SystemExit("现有账号邮箱不符或不可用，已停止。")
                async with in_transaction():
                    user = await User.filter(id=existing.id).select_for_update().get()
                    user.is_admin, user.email_verified = True, True
                    user.can_view_private = args.allow_private_content
                    await user.save()
                    await Audit.create(
                        actor_id="local-cli",
                        action="grant_admin",
                        target_id=user.id,
                        reason="受信任的本地管理命令",
                    )
            else:
                password = getpass("管理员密码（至少 10 字符）：")
                if getpass("再次输入密码：") != password:
                    raise SystemExit("两次密码不一致，已停止。")
                body = Register(username=args.username, email=args.email, password=password)
                async with in_transaction():
                    user = await User.create(
                        username=body.username,
                        email=str(body.email).lower(),
                        password_hash=get_password_hash(password),
                        nickname=body.username,
                        email_verified=True,
                        is_admin=True,
                        can_view_private=args.allow_private_content,
                    )
                    await Audit.create(
                        actor_id="local-cli",
                        action="create_admin",
                        target_id=user.id,
                        reason="受信任的本地管理命令",
                    )
            print(f"管理员已配置：{user.username}；私有内容权限：{user.can_view_private}")
        finally:
            await Tortoise.close_connections()

    asyncio.run(run())


def maintain():
    from peabean.api.infrastructure.storage import Storage
    from peabean.api.workers.conversion import recover_jobs
    from peabean.api.workers.maintenance import cleanup

    async def run():
        settings = get_settings()
        storage = Storage(settings)
        await open_database(settings)
        try:
            await recover_jobs(settings)
            print(await cleanup(settings, storage))
        finally:
            await Tortoise.close_connections()

    asyncio.run(run())


def database():
    async def run():
        settings = get_settings()
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        await open_database(settings.model_copy(update={"auto_migrate": True}))
        print("数据库迁移完成")
        await Tortoise.close_connections()

    asyncio.run(run())
