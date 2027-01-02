import pytest
from sqlalchemy import event

from app.core.cache import redis_cache
from app.core.config import settings
from app.core.rate_limit import rate_limiter


@pytest.mark.asyncio
async def test_repeated_current_user_request_avoids_a_user_query(
    client, db_engine, make_user, auth_headers
):
    user = await make_user()
    headers = await auth_headers(user)
    statements: list[str] = []

    def capture_statement(
        _connection, _cursor, statement, _parameters, _context, _executemany
    ):
        statements.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", capture_statement)
    try:
        first = await client.get("/api/v1/auth/me", headers=headers)
        assert first.status_code == 200
        first_user_queries = [
            statement for statement in statements if "from users" in statement.lower()
        ]
        statements.clear()

        second = await client.get("/api/v1/auth/me", headers=headers)

        assert second.status_code == 200
        assert first_user_queries
        assert not any("from users" in statement.lower() for statement in statements)
        cache_key = f"cache:user:v1:{user.id}"
        cached_user = await redis_cache.client.get(cache_key)
        assert cached_user is not None
        cached_user_text = (
            cached_user.decode() if isinstance(cached_user, bytes) else cached_user
        )
        assert "hashed_password" not in cached_user_text
        assert user.hashed_password is not None
        assert user.hashed_password not in cached_user_text
        assert 1 <= await redis_cache.client.ttl(cache_key) <= 60
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", capture_statement)


@pytest.mark.asyncio
async def test_write_request_loads_current_user_from_postgres(
    client, db_engine, make_user, auth_headers, sent_codes
):
    user = await make_user()
    headers = await auth_headers(user)
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200
    statements: list[str] = []

    def capture_statement(
        _connection, _cursor, statement, _parameters, _context, _executemany
    ):
        statements.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", capture_statement)
    try:
        response = await client.post("/api/v1/auth/2fa/enable/request", headers=headers)
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", capture_statement)

    assert response.status_code == 202
    assert any("from users" in statement.lower() for statement in statements)
    assert len(sent_codes) == 1


@pytest.mark.asyncio
async def test_rate_limited_login_does_not_query_the_database(
    client, db_engine, monkeypatch
):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)

    async def reject(_limit, _key):
        return False, 0, 30

    monkeypatch.setattr(rate_limiter, "hit", reject)
    statements: list[str] = []

    def capture_statement(
        _connection, _cursor, statement, _parameters, _context, _executemany
    ):
        statements.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", capture_statement)
    try:
        response = await client.post(
            "/api/v1/auth/login",
            data={"username": "nobody@example.com", "password": "invalid"},
        )
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", capture_statement)

    assert response.status_code == 429
    assert statements == []
