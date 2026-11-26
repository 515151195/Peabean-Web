import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from arq import create_pool
from arq.connections import RedisSettings
from tortoise import Tortoise

from peabean.api.infrastructure.database import open_database
from peabean.api.infrastructure.storage import Storage
from peabean.api.workers.local import local_worker

logger = logging.getLogger(__name__)


def make_lifespan(settings):
    @asynccontextmanager
    async def lifespan(app):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        app.state.settings = settings
        app.state.storage = Storage(settings)
        app.state.secret = app.state.storage.initialize_secret(settings)
        app.state.redis = None
        worker = None
        try:
            await open_database(settings)
            if settings.task_backend == "arq":
                app.state.redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
            elif settings.task_backend == "local":
                worker = asyncio.create_task(local_worker(app), name="peabean-local-worker")
            yield
        finally:
            if worker:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker
            if app.state.redis is not None:
                await app.state.redis.aclose()
            await Tortoise.close_connections()

    return lifespan
