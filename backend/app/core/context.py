"""Request / correlation context propagation.

ContextVar is used so that concurrent requests and concurrent asyncio
tasks cannot observe one another's context. A module-level dict or a
thread-local would both leak under async concurrency.

Identifiers arriving from outside are untrusted: they are validated
against a strict pattern and length-capped before being accepted, so a
header cannot inject newlines or control characters into a log line.
"""
from __future__ import annotations

import contextvars
import re
import uuid
from dataclasses import dataclass, replace
from typing import Any, TypeGuard

# Conservative on purpose: alphanumerics, dash, underscore only. This
# excludes CR/LF (log injection), spaces and anything needing escaping.
_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
MAX_ID_LENGTH = 64


@dataclass(frozen=True)
class RequestContext:
    correlation_id: str
    request_id: str
    user_id: str | None = None
    tcode: str | None = None
    operation: str | None = None
    job_id: str | None = None
    attempt: int | None = None

    def as_log_fields(self) -> dict[str, Any]:
        """Safe structured fields. No company codes or scope values."""
        fields: dict[str, Any] = {
            "correlation_id": self.correlation_id,
            "request_id": self.request_id,
        }
        for key in ("user_id", "tcode", "operation", "job_id", "attempt"):
            value = getattr(self, key)
            if value is not None:
                fields[key] = value
        return fields


_ctx: contextvars.ContextVar[RequestContext | None] = contextvars.ContextVar(
    "request_context", default=None
)


def new_id() -> str:
    return uuid.uuid4().hex


def is_valid_external_id(value: str | None) -> TypeGuard[str]:
    """Whether an inbound correlation id may be trusted and reused.

    Declared as a TypeGuard so callers narrow to `str` on a true result -
    `sanitise_external_id` relies on exactly that guarantee.
    """
    if not value or len(value) > MAX_ID_LENGTH:
        return False
    return bool(_ID_PATTERN.match(value))


def sanitise_external_id(value: str | None) -> str:
    """Accept a well-formed inbound id, otherwise mint a fresh one.

    Never raises: a malformed header must not fail the request, it must
    simply not be trusted.
    """
    return value if is_valid_external_id(value) else new_id()


def set_context(ctx: RequestContext) -> contextvars.Token:
    return _ctx.set(ctx)


def reset_context(token: contextvars.Token) -> None:
    _ctx.reset(token)


def clear_context() -> None:
    _ctx.set(None)


def get_context() -> RequestContext | None:
    return _ctx.get()


def current_correlation_id() -> str | None:
    ctx = _ctx.get()
    return ctx.correlation_id if ctx else None


def current_request_id() -> str | None:
    ctx = _ctx.get()
    return ctx.request_id if ctx else None


def log_fields() -> dict[str, Any]:
    ctx = _ctx.get()
    return ctx.as_log_fields() if ctx else {}


def bind(**updates: Any) -> contextvars.Token:
    """Augment the current context (e.g. add tcode once known)."""
    ctx = _ctx.get()
    if ctx is None:
        ctx = RequestContext(correlation_id=new_id(), request_id=new_id())
    return _ctx.set(replace(ctx, **updates))


class context_scope:
    """Context manager that always restores the previous context.

    Used for background jobs, which must carry the ORIGINATING correlation
    id while having their own job id and attempt number.
    """

    def __init__(self, ctx: RequestContext) -> None:
        self._ctx = ctx
        self._token: contextvars.Token | None = None

    def __enter__(self) -> RequestContext:
        self._token = _ctx.set(self._ctx)
        return self._ctx

    def __exit__(self, *exc: object) -> None:
        if self._token is not None:
            _ctx.reset(self._token)      # restored even on exception
        return None


def job_context(
    *, correlation_id: str | None, job_id: str, attempt: int, operation: str | None = None
) -> RequestContext:
    """Context for a background job.

    Preserves the originating correlation id so an export can be traced
    back to the request that scheduled it, while carrying its own job id
    and attempt number.
    """
    return RequestContext(
        correlation_id=correlation_id or new_id(),
        request_id=new_id(),
        job_id=job_id,
        attempt=attempt,
        operation=operation,
    )
