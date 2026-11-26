from tortoise import Tortoise

from peabean.api.core.config import Settings, get_settings


def database_config(settings: Settings) -> dict:
    return {
        "connections": {"default": settings.database_url},
        "apps": {
            "models": {
                "models": ["peabean.api.models"],
                "default_connection": "default",
                "migrations": "peabean.api.migrations",
            }
        },
        "use_tz": True,
        "timezone": "UTC",
    }


TORTOISE_ORM = database_config(get_settings())


async def open_database(settings: Settings, *, migrate: bool = True):
    await Tortoise.init(config=database_config(settings), _enable_global_fallback=True)
    if migrate and settings.auto_migrate:
        from tortoise.migrations.executor import MigrationExecutor

        connection = Tortoise.get_connection("default")
        executor = MigrationExecutor(connection, database_config(settings)["apps"])
        await executor.migrate()
