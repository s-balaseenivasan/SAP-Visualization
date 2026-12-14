"""Centralised FastAPI exception handlers and correlation middleware.

Two invariants:
  * Every error response is built by build_problem() from an allow-list.
    Nothing is copied from an exception message or traceback.
  * Every exception is logged exactly ONCE. AppError carries a `logged`
    flag so a service layer that already logged does not get logged again
    by the middleware (brief section 8).
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from app.core import context as ctx
from app.errors.db_mapping import map_db_exception
from app.errors.problem import build_problem, problem_headers
from app.errors.taxonomy import AppError, Category

log = logging.getLogger("app.errors")

CORRELATION_HEADER = "X-Correlation-ID"
REQUEST_HEADER = "X-Request-ID"

# Exception module prefixes treated as database failures.
_DB_MODULES = ("psycopg", "sqlalchemy", "asyncpg")


def is_database_exception(exc: BaseException) -> bool:
    module = type(exc).__module__ or ""
    return module.startswith(_DB_MODULES)


def to_app_error(exc: BaseException) -> AppError:
    """Normalise any exception into an AppError."""
    if isinstance(exc, AppError):
        return exc
    if is_database_exception(exc):
        return map_db_exception(exc)
    # Configuration problems are fatal and must be obvious.
    if type(exc).__name__ == "ConfigurationError":
        return AppError(Category.CONFIGURATION_ERROR, cause=exc)
    return AppError(Category.INTERNAL_ERROR, cause=exc,
                    context={"exc": type(exc).__name__})


def log_error(error: AppError, *, path: str | None = None,
              duration_ms: float | None = None) -> None:
    """Log once, at the severity the category declares."""
    if error.logged:
        return
    fields: dict[str, Any] = {
        **ctx.log_fields(),
        "error_code": error.code,
        "http_status": error.status,
        "outcome": "error",
        "retryable": error.retryable,
    }
    if path:
        fields["path"] = path
    if duration_ms is not None:
        fields["duration_ms"] = round(duration_ms, 2)
    # context is for logs only and never reaches a response
    for k, v in error.context.items():
        fields[f"ctx_{k}"] = v

    # exc_info only for genuinely unexpected failures; expected validation
    # errors must not fill the log with tracebacks.
    unexpected = error.category in (Category.INTERNAL_ERROR,
                                    Category.CONFIGURATION_ERROR,
                                    Category.RECONCILIATION_FAILED)
    log.log(error.spec.severity, "%s %s", error.code, error.spec.title,
            extra=fields, exc_info=error.__cause__ if unexpected else None)
    error.logged = True


def _ids_for(request: Any) -> tuple[str | None, str | None]:
    """Resolve correlation and request ids, preferring the live context.

    Falls back to the ASGI scope state, which the middleware always sets -
    necessary because exception handlers do not always run inside the
    endpoint's context copy (notably for sync endpoints dispatched to a
    worker thread).
    """
    cid = ctx.current_correlation_id()
    rid = ctx.current_request_id()
    if cid and rid:
        return cid, rid
    state: dict[str, Any] = {}
    if request is not None:
        state = getattr(request, "scope", {}).get("state") or {}
    return cid or state.get("correlation_id"), rid or state.get("request_id")


def build_error_response(error: AppError, *, instance: str | None = None,
                         request: Any = None):
    """Build a JSONResponse. Imported lazily so the module works without FastAPI."""
    from fastapi.responses import JSONResponse

    cid, rid = _ids_for(request)
    body = build_problem(error, correlation_id=cid, request_id=rid,
                         instance=instance)
    return JSONResponse(
        status_code=error.status,
        content=body,
        headers=problem_headers(error, rid),
    )


# --------------------------------------------------------- middleware ---
class CorrelationMiddleware:
    """Pure-ASGI middleware: establishes and always tears down context."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope.get("headers", [])}
        correlation_id = ctx.sanitise_external_id(headers.get("x-correlation-id"))
        request_id = ctx.new_id()        # always ours; never client-supplied

        token = ctx.set_context(ctx.RequestContext(
            correlation_id=correlation_id,
            request_id=request_id,
            operation=f"{scope.get('method','')} {scope.get('path','')}".strip(),
        ))
        started = time.perf_counter()

        # Also stash on the ASGI scope: exception handlers run outside the
        # endpoint's context copy, and a sync endpoint executes in a worker
        # thread. Without this the correlation id is absent from exactly
        # the responses that need it most (unexpected errors).
        scope["state"] = {**scope.get("state", {}),
                          "correlation_id": correlation_id,
                          "request_id": request_id}

        async def send_with_headers(message: dict) -> None:
            if message["type"] == "http.response.start":
                hdrs = message.setdefault("headers", [])
                hdrs.append((REQUEST_HEADER.encode(), request_id.encode()))
                hdrs.append((CORRELATION_HEADER.encode(), correlation_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            # Reset on success, exception AND cancellation - a leaked
            # context would let the next request on this task inherit it.
            ctx.reset_context(token)
            del started


def register_exception_handlers(app: Any) -> None:
    """Install handlers on a FastAPI app."""
    from fastapi import Request
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as StarletteHTTPException

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        log_error(exc, path=request.url.path)
        return build_error_response(exc, instance=request.url.path, request=request)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        field_errors = [
            {"field": ".".join(str(p) for p in e.get("loc", ()) if p != "body"),
             "message": str(e.get("msg", "invalid value"))}
            for e in exc.errors()
        ]
        error = AppError(Category.SELECTION_INVALID,
                         detail="One or more values are not valid.",
                         field_errors=field_errors)
        log_error(error, path=request.url.path)
        return build_error_response(error, instance=request.url.path, request=request)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        # Measured 2026-12-06: `GET` on a POST-only route answered
        # **500 GEN_500 with `retryable: true`** - a client mistake
        # reported as a server fault, telling the caller to retry a
        # request that can never succeed. Cause: 405 was absent from this
        # map, so `.get(..., INTERNAL_ERROR)` swallowed every status but
        # the four listed. 404 worked, which is why it went unnoticed.
        #
        # 405 and 400 map to SELECTION_INVALID because the taxonomy has
        # no dedicated member and SEL_001 is the only USER_CORRECTABLE,
        # non-retryable client-fault category. That DOES change the wire
        # status from 405 to 400 (status comes from the category's spec,
        # not from Starlette). Deliberate, and the lesser error of the
        # two: 400 is accurate about whose fault it is and does not ask
        # for a retry, whereas 500 was wrong on both counts. Giving
        # `AppError` a status override would be the fuller fix, but it
        # alters the shared error contract for every route and belongs in
        # its own change, not folded in here.
        category = {
            400: Category.SELECTION_INVALID,
            401: Category.AUTHENTICATION_REQUIRED,
            403: Category.AUTHORIZATION_DENIED,
            404: Category.NOT_FOUND,
            405: Category.SELECTION_INVALID,
            409: Category.INTEGRITY_VIOLATION,
            429: Category.RATE_LIMITED,
        }.get(exc.status_code, Category.INTERNAL_ERROR)
        error = AppError(category)
        log_error(error, path=request.url.path)
        return build_error_response(error, instance=request.url.path, request=request)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):
        # Never suppressed: always normalised, always logged with a
        # traceback, never echoed to the client.
        error = to_app_error(exc)
        log_error(error, path=request.url.path)
        return build_error_response(error, instance=request.url.path, request=request)
