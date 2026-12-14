"""Structured JSON logging with correlation IDs and mandatory redaction.

Redaction is a logging FILTER, not a call-site convention: every record
passes through it regardless of which module emitted it, so a careless
f-string in some future handler still cannot leak a secret.
"""
from __future__ import annotations

import contextvars
import datetime as _dt
import json
import logging
import sys
import uuid
from typing import Any

from .redaction import redact_mapping, redact_text

# Wave 1.5: app.core.context is the SINGLE source of correlation identity.
# This module keeps its original API for compatibility but DELEGATES, so
# there is exactly one ContextVar. Two independent sources silently
# disagreed - the formatter overwrote the request's real correlation id
# with an empty one (found by the Wave 1.5 suite).
correlation_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "correlation_id_legacy", default=None
)

_RESERVED = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "taskName", "message", "asctime",
}


def new_correlation_id() -> str:
    return uuid.uuid4().hex


def set_correlation_id(cid: str | None = None) -> str:
    """Set the correlation id. Delegates to app.core.context."""
    from app.core import context as _ctx

    cid = cid or new_correlation_id()
    existing = _ctx.get_context()
    if existing is None:
        _ctx.set_context(_ctx.RequestContext(correlation_id=cid,
                                             request_id=_ctx.new_id()))
    else:
        _ctx.bind(correlation_id=cid)
    correlation_id_var.set(cid)
    return cid


def get_correlation_id() -> str | None:
    """Read from app.core.context first; fall back to the legacy var."""
    from app.core import context as _ctx

    return _ctx.current_correlation_id() or correlation_id_var.get()


class RedactionFilter(logging.Filter):
    """Redacts the message and every extra field on every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            msg = str(record.msg)
        record.msg = redact_text(msg)
        record.args = ()
        for key, value in list(record.__dict__.items()):
            if key in _RESERVED or key.startswith("_"):
                continue
            record.__dict__[key] = redact_mapping({key: value})[key]
        return True


class JsonFormatter(logging.Formatter):
    def __init__(self, *, service: str, environment: str) -> None:
        super().__init__()
        self._service = service
        self._environment = environment

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": _dt.datetime.fromtimestamp(
                record.created, tz=_dt.UTC
            ).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "service": self._service,
            "environment": self._environment,
        }
        cid = get_correlation_id()
        if cid:
            payload["correlation_id"] = cid
        # Explicit `extra` fields win over the ambient context: a caller
        # that passed a value meant it. Only the fixed envelope keys are
        # protected from being overwritten.
        _envelope = {"timestamp", "level", "logger", "message",
                     "service", "environment"}
        for key, value in record.__dict__.items():
            if key in _RESERVED or key.startswith("_") or key in _envelope:
                continue
            payload[key] = value
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-8s %(name)s %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        cid = get_correlation_id()
        return f"{base} [cid={cid}]" if cid else base


def configure_logging(settings: Any) -> None:
    """Install handlers. Safe to call more than once."""
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)

    handler = logging.StreamHandler(sys.stdout)
    if settings.logging.json_output:
        handler.setFormatter(JsonFormatter(
            service=settings.app_name,
            environment=settings.environment.value,
        ))
    else:
        handler.setFormatter(TextFormatter())
    handler.addFilter(RedactionFilter())

    root.addHandler(handler)
    root.setLevel(settings.logging.level)

    # Third-party loggers must pass the same filter.
    for name in ("uvicorn", "uvicorn.access", "uvicorn.error",
                 "sqlalchemy.engine", "psycopg", "alembic"):
        lg = logging.getLogger(name)
        lg.handlers = []
        lg.propagate = True
