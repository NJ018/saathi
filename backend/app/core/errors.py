"""Consistent JSON error responses.

Every error body keeps the human-readable string `detail` that the frontend
displays, and adds a stable machine-readable `code` and the `request_id` that is
also returned in the X-Request-ID header. Validation errors list fields and
messages without echoing the submitted values.
"""
import logging
from math import ceil

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import current_request_id

logger = logging.getLogger(__name__)

STATUS_CODES = {
    400: "bad_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found",
    405: "method_not_allowed", 409: "conflict", 413: "payload_too_large",
    415: "unsupported_media_type", 422: "validation_error", 429: "rate_limited",
    500: "internal_error", 502: "provider_error", 503: "service_unavailable", 504: "provider_timeout",
}


class AppError(Exception):
    """Base class for expected errors raised by services and routers."""

    status_code = 400
    code = "bad_request"
    detail = "The request could not be completed."

    def __init__(self, detail: str | None = None, *, code: str | None = None,
                 status_code: int | None = None, headers: dict[str, str] | None = None,
                 extra: dict | None = None):
        self.detail = detail or self.detail
        self.code = code or self.code
        self.status_code = status_code or self.status_code
        self.headers = headers or {}
        # Additional top-level body fields, such as the latest state after a conflict.
        self.extra = extra or {}
        super().__init__(self.detail)


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"
    detail = "Not found."


class ConflictError(AppError):
    status_code = 409
    code = "conflict"
    detail = "This change conflicts with the current state. Refresh and try again."


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"
    detail = "Too many requests. Wait a moment and try again."

    def __init__(self, retry_after: float, detail: str | None = None, *, code: str | None = None):
        self.retry_after = max(1, ceil(retry_after))
        super().__init__(detail, code=code, headers={"Retry-After": str(self.retry_after)})


class UsageLimitError(RateLimitedError):
    code = "usage_limit_reached"


def error_body(detail: str, code: str, errors: list[dict] | None = None, extra: dict | None = None) -> dict:
    body = {**(extra or {}), "detail": detail, "code": code, "request_id": current_request_id()}
    if errors is not None:
        body["errors"] = errors
    return body


def error_response(status_code: int, detail: str, code: str | None = None, *,
                   headers: dict[str, str] | None = None, errors: list[dict] | None = None,
                   extra: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=error_body(detail, code or STATUS_CODES.get(status_code, "error"), errors, extra),
        headers=headers,
    )


async def app_error_handler(_request: Request, error: AppError) -> JSONResponse:
    return error_response(error.status_code, error.detail, error.code, headers=error.headers, extra=error.extra)


async def http_error_handler(_request: Request, error: StarletteHTTPException) -> JSONResponse:
    detail = error.detail if isinstance(error.detail, str) else "The request could not be completed."
    code = getattr(error, "code", None) or STATUS_CODES.get(error.status_code, "error")
    return error_response(error.status_code, detail, code, headers=getattr(error, "headers", None))


def _field(location: tuple) -> str:
    parts = [str(part) for part in location]
    if parts and parts[0] in {"body", "query", "path", "header", "cookie"} and len(parts) > 1:
        parts = parts[1:]
    return ".".join(parts) or "request"


async def validation_error_handler(_request: Request, error: RequestValidationError) -> JSONResponse:
    # FastAPI's default body includes each rejected input. Omit it: it can be private text.
    errors = [{"field": _field(item.get("loc", ())), "message": item.get("msg", "Invalid value."),
               "type": item.get("type", "value_error")} for item in error.errors()]
    first = errors[0] if errors else {"field": "request", "message": "Invalid request."}
    message = first["message"].removeprefix("Value error, ")
    return error_response(422, f"{first['field']}: {message}", "validation_error", errors=errors)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
