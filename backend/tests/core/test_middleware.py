import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.core.config import settings
from app.core.exception_handlers import register_exception_handlers
from app.core.middleware import RequestBodyLimitMiddleware, SecurityHeadersMiddleware


def _app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/ok")
    async def ok() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("internal")

    @app.get("/api/v1/auth/test")
    async def auth_response() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/body")
    async def body(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    app.add_middleware(RequestBodyLimitMiddleware, max_body_bytes=8)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["testserver"])
    app.add_middleware(SecurityHeadersMiddleware)
    return app


@pytest_asyncio.fixture
async def http():
    transport = ASGITransport(app=_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


@pytest.mark.asyncio
async def test_security_headers_cover_success_and_error_responses(http, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    success = await http.get("/ok")
    failure = await http.get("/boom")

    for response in (success, failure):
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert "strict-transport-security" in response.headers
    assert failure.status_code == 500


@pytest.mark.asyncio
async def test_hsts_is_absent_outside_production(http, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "local")

    response = await http.get("/ok")

    assert "strict-transport-security" not in response.headers


@pytest.mark.asyncio
async def test_auth_responses_are_not_cached(http):
    response = await http.get("/api/v1/auth/test")
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
async def test_bad_host_is_rejected_with_security_headers(http):
    response = await http.get("/ok", headers={"Host": "not-allowed.example"})
    assert response.status_code == 400
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.asyncio
async def test_oversized_request_body_returns_413(http):
    response = await http.post("/body", content=b"123456789")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.asyncio
async def test_request_body_at_limit_reaches_the_route(http):
    response = await http.post("/body", content=b"12345678")
    assert response.status_code == 200
    assert response.json() == {"size": 8}
