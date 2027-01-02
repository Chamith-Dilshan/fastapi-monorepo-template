from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from prometheus_fastapi_instrumentator import Instrumentator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1 import admin, auth, files, oauth, users
from app.core.cache import redis_cache
from app.core.config import settings
from app.core.database import engine
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import (
    RequestBodyLimitMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.core.observability import configure_opentelemetry, configure_sentry

# Configured before anything else runs, so nothing logs through the
# stdlib's unconfigured default handler.
configure_logging()
configure_sentry()


logger = get_logger("app.main")


def custom_generate_unique_id(route: APIRoute) -> str:
    # Stable, predictable method names in the generated OpenAPI client
    # (frontend/src/client — see the ground-template plan, WS9.2). Without
    # this, `openapi-ts` derives names from FastAPI's auto-generated
    # operation ids, which shift whenever a route's path or function name
    # changes and churn the generated client for no real reason.
    # Not every route has a tag (e.g., the Prometheus /metrics route added
    # below has none) — fall back to the plain route name rather than
    # assuming route.tags[0] exists.
    if route.tags:
        return f"{route.tags[0]}-{route.name}"
    return route.name


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Required by FastAPI's lifespan signature; unused here, nothing
    # at a startup needs the app instance itself yet.
    # Schema changes come from Alembic (`scripts/prestart.sh` runs
    # `alembic upgrade head` before the app starts), never from
    # `Base.metadata.create_all()` here — see the ground-template plan's
    # F2 finding. Tests still use `create_all()` directly in
    # `tests/conftest.py`, which is a separate, deliberate shortcut.
    logger.info("app_startup", environment=settings.ENVIRONMENT)
    yield
    await redis_cache.close()
    await engine.dispose()
    logger.info("app_shutdown")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
    generate_unique_id_function=custom_generate_unique_id,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

register_exception_handlers(app)
configure_opentelemetry(app)

app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    RequestBodyLimitMiddleware,
    max_body_bytes=settings.MAX_REQUEST_BODY_MB * 1024 * 1024,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["Retry-After", "X-RateLimit-Remaining", "X-Request-ID"],
)
app.add_middleware(SecurityHeadersMiddleware)

app.include_router(auth.router)
app.include_router(oauth.router)
app.include_router(users.router)
app.include_router(admin.router)
app.include_router(files.router)

# Exposes GET /metrics in Prometheus text format — request counts, latency
# histograms, in-progress requests, by path/method/status. Always on:
# unlike OTEL_ENABLED (which ships spans to a collector over the network),
# this just serves a local text endpoint for something else to scrape, so
# there's no equivalent "nothing to scrape it yet" cost to gate against.
Instrumentator().instrument(app).expose(app, include_in_schema=False)


@app.get("/health", tags=["health"])
async def health_check() -> dict:
    """Liveness only — is the process up. See /health/ready for a DB check."""
    return {"status": "ok", "version": settings.APP_VERSION}


@app.get("/health/ready", tags=["health"])
async def readiness_check() -> dict:
    """Readiness — can we actually reach the database. Used by the
    orchestrator (Compose health check / Coolify) to gate traffic, not just
    "is the process running".
    """
    from sqlalchemy import text

    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return {"status": "ok"}
