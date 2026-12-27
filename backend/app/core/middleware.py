"""Pure ASGI middleware for request context, body size limits, and unhandled errors.

Order in app.main (outermost first): SecurityHeaders → RequestContext → no-store
headers → CORS → ErrorBoundary → BodySizeLimit → IntegrityGate → routes. Keeping the
error boundary, size limit and gate inside CORS lets browsers read those JSON errors.
"""
import logging
import re
import time
from uuid import uuid4

from fastapi import HTTPException
from starlette.datastructures import Headers, MutableHeaders

from app.config import settings
from app.core.errors import error_response
from app.core.logging import log_event, request_context
from app.db import fence

logger = logging.getLogger("app.http")
REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
MULTIPART_OVERHEAD = 65_536
QUIET_PATHS = {"/health", "/health/live", "/health/ready"}
HEALTH_PATHS = frozenset(QUIET_PATHS)


class BodyTooLarge(HTTPException):
    # An HTTPException subclass, so FastAPI's body parsing re-raises it instead of returning 400.
    def __init__(self, detail: str):
        super().__init__(413, detail)


class RequestContextMiddleware:
    """Assign a request ID, expose it in X-Request-ID, and write one metadata-only access log line."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = Headers(scope=scope).get("x-request-id", "")
        request_id = incoming if REQUEST_ID.match(incoming) else uuid4().hex
        token = request_context.set({"request_id": request_id})
        # Every request starts unfenced and strict: only `current_account` (or sign-in) fences it to an account.
        fenced = fence.enter_request()
        started = time.perf_counter()
        status = 500

        async def send_with_id(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message).append("X-Request-ID", request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            # Log the route template rather than the raw path or query string.
            route = getattr(scope.get("route"), "path", None) or "unmatched"
            quiet = scope["method"] == "OPTIONS" or route in QUIET_PATHS
            level = logging.WARNING if status >= 500 else logging.DEBUG if quiet else logging.INFO
            log_event(logger, "http_request", level=level, method=scope["method"], path=route,
                      status=status, duration_ms=round((time.perf_counter() - started) * 1000, 1))
            fence.leave_request(fenced)
            request_context.reset(token)


class BodySizeLimitMiddleware:
    """Reject request bodies over the configured limit, whether declared or streamed."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        if headers.get("content-type", "").startswith("multipart/form-data"):
            limit = settings.max_audio_bytes + MULTIPART_OVERHEAD
            detail = "This voice note is too large. Record a shorter note and try again."
        else:
            limit = settings.max_request_bytes
            detail = "This request is too large."
        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            return await error_response(413, detail, "payload_too_large")(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise BodyTooLarge(detail)
            return message

        await self.app(scope, limited_receive, send)


class ErrorBoundaryMiddleware:
    """Turn unexpected exceptions into a JSON 500 that carries CORS headers and a request ID."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:
            logger.exception("unhandled_error")
            if started:
                raise
            await error_response(500, "Something went wrong. Please try again.", "internal_error")(
                scope, receive, send)


class IntegrityGateMiddleware:
    """Once the deletion ledger's integrity has failed (app.services.ledger_guard), refuse every request but the
    health checks: readiness reporting alone would leave private data being served. Only an operator fixing the
    ledger and restarting the backend lifts it. Ordinary requests pay one attribute read."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        from app.services.ledger_guard import guard
        if scope["type"] == "http" and guard.failed and scope.get("path") not in HEALTH_PATHS:
            response = error_response(503, "JoySide AI is temporarily unavailable. Try again later.", "service_unavailable")
            return await response(scope, receive, send)
        return await self.app(scope, receive, send)


API_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
)


class SecurityHeadersMiddleware:
    """Safe defaults on every API response, in case the API is ever reached without the proxy, which sets the
    site's own headers (deploy/Caddyfile). A header a route set itself is kept."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in API_HEADERS:
                    if name.decode() not in headers:
                        headers.append(name.decode(), value.decode())
            await send(message)

        await self.app(scope, receive, with_headers)
