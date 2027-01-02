import pytest
from httpx import AsyncClient
from redis.exceptions import RedisError

import app.core.rate_limit as rate_limit_module
from app.core.config import settings
from app.core.rate_limit import RateLimiter


@pytest.mark.asyncio
async def test_login_route_returns_rate_limit_headers(client: AsyncClient, monkeypatch):
    class UnavailableLimiter:
        async def hit(self, limit, key):
            del limit, key
            raise RedisError("unavailable")

    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(
        rate_limit_module,
        "rate_limiter",
        RateLimiter(redis_limiter=UnavailableLimiter()),
    )

    responses = [
        await client.post(
            "/api/v1/auth/login",
            data={"username": "missing@example.com", "password": "wrong"},
        )
        for _ in range(6)
    ]

    assert responses[0].status_code == 401
    assert responses[0].headers["x-ratelimit-remaining"] == "4"
    assert responses[-1].status_code == 429
    assert responses[-1].headers["retry-after"]
    assert responses[-1].headers["x-ratelimit-remaining"] == "0"
