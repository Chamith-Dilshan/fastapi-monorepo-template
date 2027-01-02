from uuid import uuid4

import pytest
from limits import parse
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.rate_limit import RateLimiter, _limits_redis_url


def test_limits_adapter_uses_async_redis_schemes():
    assert _limits_redis_url("redis://localhost:6379/0") == (
        "async+redis://localhost:6379/0"
    )
    assert _limits_redis_url("rediss://cache.example/0") == (
        "async+rediss://cache.example/0"
    )


@pytest.mark.asyncio
async def test_redis_rate_limits_are_shared_and_use_rl_prefix():
    key = f"test:{uuid4().hex}"
    rate = parse("1/minute")
    first_worker = RateLimiter()
    second_worker = RateLimiter()
    redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)

    try:
        allowed, remaining, _ = await first_worker.hit(rate, key)
        assert allowed is True
        assert remaining == 0

        allowed, remaining, retry_after = await second_worker.hit(rate, key)
        assert allowed is False
        assert remaining == 0
        assert retry_after > 0

        keys = [
            redis_key
            async for redis_key in redis.scan_iter(match=f"rl:*{key.split(':')[1]}*")
        ]
        assert keys
        await redis.delete(*keys)
    finally:
        await redis.aclose()


@pytest.mark.asyncio
async def test_redis_failure_falls_back_to_process_local_rate_limit():
    class UnavailableLimiter:
        async def hit(self, limit, key):
            del limit, key
            raise RedisError("unavailable")

    limiter = RateLimiter(redis_limiter=UnavailableLimiter())
    rate = parse("1/minute")

    first = await limiter.hit(rate, "fallback-test")
    second = await limiter.hit(rate, "fallback-test")

    assert first[0] is True
    assert first[1] == 0
    assert second[0] is False
    assert second[2] > 0
