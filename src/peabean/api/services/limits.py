from datetime import timedelta

from tortoise.expressions import F
from tortoise.transactions import in_transaction

from peabean.api.core.context import ServiceContext
from peabean.api.core.errors import fail
from peabean.api.core.security import hash_token, now
from peabean.api.models import RateBucket


async def rate_limit(context: ServiceContext, scope: str, subject: str, *, limit: int, seconds: int):
    key = "peabean:rate:" + hash_token(f"{scope}:{subject}")
    redis = context.redis
    if redis is not None:
        count = await redis.eval(
            "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n",
            1,
            key,
            seconds,
        )
        if count > limit:
            fail(429, "rate_limited", "操作过于频繁，请稍后重试")
        return
    # 本地/测试使用数据库计数，避免仅存在单个进程内的限流状态。
    digest = hash_token(key)
    async with in_transaction():
        bucket, _ = await RateBucket.get_or_create(
            key=digest, defaults={"expires_at": now() + timedelta(seconds=seconds)}
        )
        if bucket.expires_at <= now():
            await RateBucket.filter(key=digest, expires_at__lte=now()).update(
                count=0, expires_at=now() + timedelta(seconds=seconds)
            )
        await RateBucket.filter(key=digest).update(count=F("count") + 1)
        bucket = await RateBucket.get(key=digest)
        if bucket.count > limit:
            fail(429, "rate_limited", "操作过于频繁，请稍后重试")


async def auth_rate(context: ServiceContext, scope: str, *, limit=30, seconds=900):
    await rate_limit(context, scope, context.client_host, limit=limit, seconds=seconds)
