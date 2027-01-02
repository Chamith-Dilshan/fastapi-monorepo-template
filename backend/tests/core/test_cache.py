from typing import cast

import pytest
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.cache import RedisCache


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expirations: dict[str, int] = {}
        self.unavailable = False
        self.fail_writes = False

    async def get(self, key: str) -> str | None:
        if self.unavailable:
            raise RedisError("unavailable")
        return self.values.get(key)

    async def set(self, key: str, value: str, ex: int) -> None:
        if self.unavailable or self.fail_writes:
            raise RedisError("unavailable")
        self.values[key] = value
        self.expirations[key] = ex

    async def delete(self, key: str) -> int:
        if self.unavailable:
            raise RedisError("unavailable")
        return int(self.values.pop(key, None) is not None)


def _cache(client: FakeRedis) -> RedisCache:
    return RedisCache(cast(Redis, client))


@pytest.mark.asyncio
async def test_cache_uses_cache_prefix_and_returns_a_cached_value():
    redis = FakeRedis()
    cache = _cache(redis)
    calls = 0

    async def load_public_data() -> dict[str, str]:
        nonlocal calls
        calls += 1
        return {"label": "public sample"}

    first = await cache.get_or_load("public-sample", load_public_data, 60)
    second = await cache.get_or_load("public-sample", load_public_data, 60)

    assert first == {"label": "public sample"}
    assert second == first
    assert calls == 1
    assert "cache:public-sample" in redis.values
    assert redis.expirations["cache:public-sample"] == 60


@pytest.mark.asyncio
async def test_cache_invalidation_uses_cache_prefix():
    redis = FakeRedis()
    redis.values["cache:user:v1:123"] = '{"is_active":true}'
    cache = _cache(redis)

    await cache.invalidate("user:v1:123")

    assert redis.values == {}


@pytest.mark.asyncio
async def test_cache_failure_loads_from_the_database_fallback():
    redis = FakeRedis()
    redis.unavailable = True
    cache = _cache(redis)
    calls = 0

    async def load_from_database() -> list[str]:
        nonlocal calls
        calls += 1
        return ["database result"]

    result = await cache.get_or_load("public-sample", load_from_database, 60)

    assert result == ["database result"]
    assert calls == 1


@pytest.mark.asyncio
async def test_cache_requires_a_positive_ttl():
    cache = _cache(FakeRedis())

    async def load() -> str:
        return "value"

    with pytest.raises(ValueError, match="ttl_seconds"):
        await cache.get_or_load("public-sample", load, 0)


@pytest.mark.asyncio
async def test_invalid_cached_json_uses_the_loader_and_replaces_the_value():
    redis = FakeRedis()
    redis.values["cache:public-sample"] = "{invalid"
    cache = _cache(redis)

    async def load() -> str:
        return "database value"

    result = await cache.get_or_load("public-sample", load, 30)

    assert result == "database value"
    assert redis.values["cache:public-sample"] == '"database value"'


@pytest.mark.asyncio
async def test_cache_write_failure_does_not_fail_the_database_response():
    redis = FakeRedis()
    redis.fail_writes = True
    cache = _cache(redis)

    async def load() -> str:
        return "database value"

    assert await cache.get_or_load("public-sample", load, 30) == "database value"


@pytest.mark.asyncio
async def test_none_is_not_cached():
    redis = FakeRedis()
    cache = _cache(redis)

    async def load() -> None:
        return None

    assert await cache.get_or_load("public-sample", load, 30) is None
    assert redis.values == {}


@pytest.mark.asyncio
async def test_default_cache_client_can_be_closed_without_connecting():
    cache = RedisCache()
    await cache.close()
