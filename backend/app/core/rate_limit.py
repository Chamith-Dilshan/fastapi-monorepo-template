"""Async rate limiting backed by Redis, with a process-local fallback."""

import hashlib
import math
import time
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
from fastapi import Request, Response
from limits import parse
from limits.aio.storage import MemoryStorage, RedisStorage
from limits.aio.strategies import MovingWindowRateLimiter
from limits.errors import StorageError
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.exceptions import TooManyRequestsException

logger = structlog.get_logger("app.rate_limit")


def _limits_redis_url(url: str) -> str:
    if url.startswith("redis://"):
        return f"async+{url}"
    if url.startswith("rediss://"):
        return f"async+{url}"
    return url


class RateLimiter:
    def __init__(
        self,
        redis_limiter: Any | None = None,
        memory_limiter: Any | None = None,
    ) -> None:
        redis_storage = RedisStorage(
            _limits_redis_url(settings.REDIS_URL),
            implementation="redispy",
            key_prefix="rl:",
            wrap_exceptions=True,
            socket_connect_timeout=0.25,
            socket_timeout=0.25,
        )
        self.redis_limiter = redis_limiter or MovingWindowRateLimiter(redis_storage)
        self.memory_limiter = memory_limiter or MovingWindowRateLimiter(MemoryStorage())

    async def hit(self, limit: Any, key: str) -> tuple[bool, int, int]:
        try:
            return await self._hit(self.redis_limiter, limit, key)
        except (StorageError, RedisError, OSError) as exc:
            logger.warning(
                "rate_limit_redis_unavailable", error_type=type(exc).__name__
            )
            return await self._hit(self.memory_limiter, limit, key)

    @staticmethod
    async def _hit(limiter: Any, limit: Any, key: str) -> tuple[bool, int, int]:
        allowed = await limiter.hit(limit, key)
        stats = await limiter.get_window_stats(limit, key)
        retry_after = max(1, math.ceil(stats.reset_time - time.time()))
        return allowed, stats.remaining, retry_after


rate_limiter = RateLimiter()


def rate_limit(limit: str) -> Callable[[Request, Response], Awaitable[None]]:
    rate = parse(limit)

    async def enforce(request: Request, response: Response) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return

        remote_host = request.client.host if request.client else "unknown"
        remote_key = hashlib.sha256(remote_host.encode()).hexdigest()
        key = f"{request.url.path}:{remote_key}"
        allowed, remaining, retry_after = await rate_limiter.hit(rate, key)
        request.state.rate_limit_remaining = remaining
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        if not allowed:
            raise TooManyRequestsException(retry_after, remaining)

    return enforce
