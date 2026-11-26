import logging

logger = logging.getLogger(__name__)


async def dispatch_job(context, job):
    redis = context.redis
    if redis is not None:
        try:
            await redis.enqueue_job("convert_job", job.id, _job_id=f"peabean:{job.id}:{job.attempts}")
        except Exception:
            # 数据库已持久化 queued 任务，worker 定时重新投递，不能因 Redis 暂时失败丢任务。
            logger.warning("任务等待重新投递 job_id=%s", job.id)
