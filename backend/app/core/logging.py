"""Structured, privacy-conscious logging.

Log request and provider metadata only. Never pass message text, transcripts,
audio, saved details, diary or mood content, cookies, headers, or credentials
to a logger. Redaction and stack-only exception output are a second line of
defence, not a licence to log private values.
"""
import json
import logging
import re
import traceback
from contextvars import ContextVar
from datetime import datetime, timezone
from hashlib import sha256

from app.config import settings

HANDLER_NAME = "saathi"
# A mutable dict, set by the outermost middleware, so values bound deeper in the
# request (for example the account reference) remain visible to the access log.
request_context: ContextVar[dict | None] = ContextVar("saathi_request_context", default=None)

REDACTIONS = (
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"(?i)\bbearer\s+[\w.~+/=-]+"), "Bearer [redacted]"),
    (re.compile(r"\b(?:gsk|sk|xi|sb)_[A-Za-z0-9_-]{16,}"), "[key]"),
    (re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}"), "[token]"),
    (re.compile(r"(://[^:/@\s]+:)[^@\s]+@"), r"\1[redacted]@"),
    (re.compile(r"(?i)\b(api[_-]?key|apikey|password|secret|token)(\s*[=:]\s*)[^\s,;&]+"), r"\1\2[redacted]"),
)
CONTEXT_FIELDS = ("request_id", "account")
PINNED_LOGGERS = (
    "aiosqlite", "sqlalchemy.engine", "sqlalchemy.pool", "psycopg", "httpx", "httpx2", "httpcore",
    "groq", "elevenlabs", "multipart", "python_multipart", "langsmith",
)


def redact(text: str) -> str:
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def account_ref(account_id: str) -> str:
    """Return a stable pseudonymous reference for correlating one account's log lines."""
    return sha256(account_id.encode()).hexdigest()[:12]


def bind_request(**fields) -> None:
    context = request_context.get()
    if context is not None:
        context.update(fields)


def current_request_id() -> str | None:
    context = request_context.get()
    return context.get("request_id") if context else None


def _context_snapshot() -> dict:
    context = request_context.get()
    return {key: context[key] for key in CONTEXT_FIELDS if context.get(key)} if context else {}


def log_event(logger: logging.Logger, event: str, *, level: int = logging.INFO, **fields) -> None:
    """Log a named event with metadata fields. Fields must never hold private content."""
    logger.log(level, event, extra={"event_fields": fields, "context_fields": _context_snapshot()})


class ContextFilter(logging.Filter):
    """Stamp request context on records when they are logged, not when they are formatted."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "context_fields"):
            record.context_fields = _context_snapshot()
        return True


def _fields(record: logging.LogRecord) -> dict:
    values = dict(getattr(record, "context_fields", None) or _context_snapshot())
    for key, value in getattr(record, "event_fields", {}).items():
        values[key] = redact(value) if isinstance(value, str) else value
    return values


def _stack(record: logging.LogRecord) -> tuple[str, list[str]] | None:
    # Exception messages can echo provider bodies or user input. Keep the type and code locations.
    if not record.exc_info or not record.exc_info[0]:
        return None
    error_type, _error, trace = record.exc_info
    frames = [f"{frame.filename}:{frame.lineno} in {frame.name}" for frame in traceback.extract_tb(trace)]
    return error_type.__name__, frames[-12:]


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": redact(record.getMessage()),
            **_fields(record),
        }
        if stack := _stack(record):
            payload["error_type"], payload["stack"] = stack
        return json.dumps(payload, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, timezone.utc).strftime("%H:%M:%S")
        fields = " ".join(f"{key}={value}" for key, value in _fields(record).items())
        line = f"{timestamp} {record.levelname:<7} {record.name}: {redact(record.getMessage())}"
        line += f" {fields}" if fields else ""
        if stack := _stack(record):
            line += f" error_type={stack[0]}\n    " + "\n    ".join(stack[1])
        return line


def configure_logging(level: str | None = None, log_format: str | None = None) -> None:
    """Install one JoySide AI handler on the root logger. Safe to call more than once."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if handler.get_name() == HANDLER_NAME:
            root.removeHandler(handler)
    handler = logging.StreamHandler()
    handler.set_name(HANDLER_NAME)
    handler.addFilter(ContextFilter())
    handler.setFormatter(JsonFormatter() if (log_format or settings.log_format) == "json" else TextFormatter())
    root.addHandler(handler)
    root.setLevel(level or settings.log_level)
    # These libraries log request lines, SQL parameters (including checkpointed
    # messages), or multipart data below WARNING, even when LOG_LEVEL is DEBUG.
    for name in PINNED_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
