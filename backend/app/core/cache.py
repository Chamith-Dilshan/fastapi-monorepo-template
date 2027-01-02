"""Redis cache helpers with PostgreSQL loader fallback."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import TypeVar, cast
from weakref import WeakKeyDictionary

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = structlog.get_logger("app.cache")

T = TypeVar("T")


class RedisCache:
    """Cache PostgreSQL-backed values under the private ``cache:`` namespace."""

    def __init__(self, client: Redis | None = None) -> None:
        self._provided_client = client
        self._clients: WeakKeyDictionary[asyncio.AbstractEventLoop, Redis] = (
            WeakKeyDictionary()
        )

    @property
    def client(self) -> Redis:
        if self._provided_client is not None:
            return self._provided_client

        loop = asyncio.get_running_loop()
        client = self._clients.get(loop)
        if client is None:
            client = Redis.from_url(
                settings.REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=0.25,
                socket_timeout=0.25,
            )
            self._clients[loop] = client
        return client

    async def get_or_load(
        self,
        key: str,
        loader: Callable[[], Awaitable[T]],
        ttl_seconds: int,
    ) -> T:
        """Return a cached value or load it from PostgreSQL on miss/failure.

        Callers are responsible for limiting cached fields and invalidating
        values after their source transaction commits.
        """
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be at least 1")

        redis_key = f"cache:{key}"
        try:
            cached = await self.client.get(redis_key)
        except (RedisError, OSError) as exc:
            logger.warning("cache_redis_unavailable", error_type=type(exc).__name__)
            return await loader()

        if cached is not None:
            try:
                return cast(T, json.loads(cached))
            except TypeError, json.JSONDecodeError:
                logger.warning("cache_value_invalid")

        value = await loader()
        if value is None:
            return value

        try:
            serialized = json.dumps(value, separators=(",", ":"))
            await self.client.set(redis_key, serialized, ex=ttl_seconds)
        except (RedisError, OSError, TypeError, ValueError) as exc:
            logger.warning("cache_write_unavailable", error_type=type(exc).__name__)
        return value

    async def invalidate(self, key: str) -> None:
        try:
            await self.client.delete(f"cache:{key}")
        except (RedisError, OSError) as exc:
            logger.warning(
                "cache_invalidation_unavailable", error_type=type(exc).__name__
            )

    async def close(self) -> None:
        if self._provided_client is not None:
            await self._provided_client.aclose()
            return

        client = self._clients.pop(asyncio.get_running_loop(), None)
        if client is not None:
            await client.aclose()


redis_cache = RedisCache()
