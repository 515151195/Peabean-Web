import asyncio
import logging

from peabean.api.models import Job
from peabean.api.workers.conversion import recover_jobs, run_job

logger = logging.getLogger(__name__)


async def local_worker(app):
    from peabean.api.infrastructure.mail import deliver_mail
    from peabean.api.workers.maintenance import cleanup

    settings, storage = app.state.settings, app.state.storage
    maintenance_at = 0.0
    while True:
        try:
            await recover_jobs(settings)
            await deliver_mail(settings, storage)
            job = await Job.filter(status="queued").order_by("created_at").first()
            if job:
                await run_job(settings, storage, job.id)
            if asyncio.get_running_loop().time() >= maintenance_at:
                await cleanup(settings, storage)
                maintenance_at = asyncio.get_running_loop().time() + 60
            await asyncio.sleep(0.25 if job else 1)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("本地后台任务暂时失败")
            await asyncio.sleep(2)
