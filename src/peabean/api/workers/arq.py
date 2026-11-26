"""Redis / ARQ Worker：数据库任务为事实来源，计算在独立进程执行。"""

import multiprocessing
from concurrent.futures import ProcessPoolExecutor

from arq import cron
from arq.connections import RedisSettings
from tortoise import Tortoise

from peabean.api.core.config import get_settings
from peabean.api.infrastructure.database import open_database
from peabean.api.infrastructure.mail import deliver_mail
from peabean.api.infrastructure.storage import Storage
from peabean.api.models import Job
from peabean.api.workers.conversion import recover_jobs, run_job
from peabean.api.workers.maintenance import cleanup


async def startup(ctx):
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    ctx["settings"], ctx["storage"] = settings, Storage(settings)
    ctx["executor"] = ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context("spawn"))
    await open_database(settings)


async def shutdown(ctx):
    ctx["executor"].shutdown(wait=True, cancel_futures=True)
    await Tortoise.close_connections()


async def convert_job(ctx, job_id: str):
    await run_job(ctx["settings"], ctx["storage"], job_id, executor=ctx["executor"])


async def tick(ctx):
    await recover_jobs(ctx["settings"])
    await deliver_mail(ctx["settings"], ctx["storage"])
    for job in await Job.filter(status="queued").order_by("created_at").limit(100):
        await ctx["redis"].enqueue_job("convert_job", job.id, _job_id=f"peabean:{job.id}:{job.attempts}")


async def maintain(ctx):
    await cleanup(ctx["settings"], ctx["storage"])


class WorkerSettings:
    functions = [convert_job]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    cron_jobs = [
        cron(tick, second={0, 15, 30, 45}, run_at_startup=True),
        cron(maintain, minute=set(range(0, 60, 5)), run_at_startup=True),
    ]
    max_jobs = 4
    job_timeout = 900
    keep_result = 0
    max_tries = 3
