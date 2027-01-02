"""Request-scoped middleware.

`RequestContextMiddleware` sets request-scoped logging context before route
handling; the security middleware added in `app.main` wraps the full response.
"""

import time

import structlog
from fastapi.requests import Request
from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings
from app.core.request_context import (
    client_ip_var,
    new_request_id,
    request_id_var,
    user_agent_var,
)

logger = structlog.get_logger("app.request")

REQUEST_ID_HEADER = "X-Request-ID"

# Polled constantly by infrastructure (Compose healthcheck, Prometheus
# scraping every ~15s) rather than caused by a user action — an access-log
# line per hit is noise, not signal. The request id is still generated and
# set on the response either way; only the INFO/WARNING log line is
# skipped, so a failure on one of these still logs via the `except` branch
# below (errors are signal even here).
_UNLOGGED_PATHS = frozenset({"/health", "/health/ready", "/metrics"})


def security_headers(path: str) -> dict[str, str]:
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    }
    if settings.ENVIRONMENT == "production":
        headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"

    auth_path = f"{settings.API_V1_PREFIX}/auth"
    oauth_path = f"{settings.API_V1_PREFIX}/oauth"
    if path == auth_path or path.startswith(f"{auth_path}/"):
        headers["Cache-Control"] = "no-store"
    if path == oauth_path or path.startswith(f"{oauth_path}/"):
        headers["Cache-Control"] = "no-store"
    return headers


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        security = {
            name.lower().encode("latin-1"): value.encode("latin-1")
            for name, value in security_headers(path).items()
        }

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() not in security
                ] + list(security.items())
            await send(message)

        await self.app(scope, receive, send_with_headers)


class RequestBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared_length = next(
            (
                value
                for name, value in scope.get("headers", [])
                if name.lower() == b"content-length"
            ),
            None,
        )
        if declared_length is not None:
            try:
                if int(declared_length) > self.max_body_bytes:
                    await self._reject(scope, receive, send)
                    return
            except ValueError:
                pass

        request_body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue

            chunk = message.get("body", b"")
            if len(request_body) + len(chunk) > self.max_body_bytes:
                await self._reject(scope, receive, send)
                return
            request_body.extend(chunk)
            if not message.get("more_body", False):
                break

        replayed = False

        async def replay_receive() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {
                    "type": "http.request",
                    "body": bytes(request_body),
                    "more_body": False,
                }
            return await receive()

        await self.app(scope, replay_receive, send)

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": "payload_too_large",
                    "message": "Request body too large",
                    "details": None,
                    "request_id": None,
                }
            },
        )
        await response(scope, receive, send)


class RequestContextMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next) -> Response:
        incoming_id = request.headers.get(REQUEST_ID_HEADER)
        request_id = incoming_id or new_request_id()
        user_agent = request.headers.get("user-agent")

        tokens = [
            (request_id_var, request_id_var.set(request_id)),
            (
                client_ip_var,
                client_ip_var.set(request.client.host if request.client else None),
            ),
            (
                user_agent_var,
                user_agent_var.set(user_agent),
            ),
        ]
        structlog.contextvars.bind_contextvars(request_id=request_id)

        start = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                # Let the exception continue to FastAPI's exception handlers
                # (app.core.exception_handlers) — this except exists only so
                # the "request finished" log line below still fires with an
                # accurate duration and a 500 status, instead of being
                # skipped because call_next raised.
                logger.error(
                    "request_failed",
                    method=request.method,
                    path=request.url.path,
                    duration_ms=round((time.perf_counter() - start) * 1000, 2),
                )
                raise

            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            response.headers[REQUEST_ID_HEADER] = request_id

            if request.url.path not in _UNLOGGED_PATHS or response.status_code >= 400:
                log_method = (
                    logger.warning if response.status_code >= 400 else logger.info
                )
                log_method(
                    "request_finished",
                    method=request.method,
                    path=request.url.path,
                    status_code=response.status_code,
                    duration_ms=duration_ms,
                )
            return response
        finally:
            for var, token in tokens:
                var.reset(token)
            structlog.contextvars.unbind_contextvars("request_id")
