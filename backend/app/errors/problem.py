"""RFC 9457 Problem Details responses.

The response body is a deliberate allow-list: only fields built here are
serialised. Nothing is copied from an exception message, a driver error or
a stack trace, so a leak requires adding a field on purpose rather than
forgetting to strip one.
"""
from __future__ import annotations

import re
from typing import Any

from app.core.redaction import redact_text
from app.errors.taxonomy import AppError, Category, Retryability

PROBLEM_CONTENT_TYPE = "application/problem+json"
TYPE_BASE = "https://errors.vayona.example/sap-archive"

# Hard cap so a crafted field name or value cannot bloat a response.
MAX_DETAIL_CHARS = 500
MAX_FIELD_ERRORS = 50
MAX_INSTANCE_CHARS = 200

# Path segments that may carry confidential values (document numbers,
# vendor ids, attachment keys). RFC 9457 `instance` is echoed to the
# client and logged, so the VALUES are replaced with a placeholder while
# the route shape is preserved for diagnostics.
_SENSITIVE_SEGMENT = re.compile(
    r"(?i)/(document|doc|belnr|vendor|lifnr|customer|kunnr|attachment|file|"
    r"material|matnr|order|ebeln|account|hkont|export|export-jobs|job)/[^/?#]+"
)
_NUMERIC_SEGMENT = re.compile(r"/[0-9]{4,}(?=/|$)")


def safe_instance(raw: str | None) -> str | None:
    """Sanitise a request path for use as RFC 9457 `instance`.

    Strips query strings entirely and replaces identifier-bearing path
    segments, so the route shape remains useful without disclosing which
    document or vendor was requested.
    """
    if not raw:
        return None
    path = raw.split("?", 1)[0].split("#", 1)[0]
    path = _SENSITIVE_SEGMENT.sub(lambda m: m.group(0).rsplit("/", 1)[0] + "/{id}", path)
    path = _NUMERIC_SEGMENT.sub("/{id}", path)
    return redact_text(path)[:MAX_INSTANCE_CHARS]


def problem_type(category: Category) -> str:
    return f"{TYPE_BASE}/{category.value}"


def build_problem(
    error: AppError,
    *,
    correlation_id: str | None = None,
    request_id: str | None = None,
    instance: str | None = None,
) -> dict[str, Any]:
    """Build an RFC 9457 body. Allow-list only - never dumps an exception."""
    spec = error.spec

    # Defence in depth: the detail is supposed to be a safe constant, but
    # redact it anyway in case a caller passed something dynamic.
    detail = redact_text(str(error.detail))[:MAX_DETAIL_CHARS]

    body: dict[str, Any] = {
        "type": problem_type(error.category),
        "title": spec.title,
        "status": spec.status,
        "detail": detail,
        "code": error.code,
    }
    safe = safe_instance(instance)
    if safe:
        body["instance"] = safe
    if correlation_id:
        body["correlation_id"] = correlation_id
    if request_id:
        body["request_id"] = request_id

    if error.field_errors:
        cleaned: list[dict[str, str]] = []
        for fe in error.field_errors[:MAX_FIELD_ERRORS]:
            cleaned.append({
                "field": redact_text(str(fe.get("field", "")))[:100],
                "message": redact_text(str(fe.get("message", "")))[:200],
            })
        body["errors"] = cleaned

    if spec.retry is not Retryability.NONE:
        body["retryable"] = error.retryable
        body["retry_guidance"] = spec.retry.value
    if error.retry_after is not None:
        body["retry_after"] = error.retry_after

    return body


def problem_headers(error: AppError, request_id: str | None = None) -> dict[str, str]:
    headers = {"Content-Type": PROBLEM_CONTENT_TYPE}
    if error.retry_after is not None:
        headers["Retry-After"] = str(error.retry_after)
    if request_id:
        headers["X-Request-ID"] = request_id
    # Error bodies must never be cached by a shared cache.
    headers["Cache-Control"] = "no-store"
    return headers


def internal_problem(
    *, correlation_id: str | None = None, request_id: str | None = None
) -> dict[str, Any]:
    """Body for an unexpected exception. Carries no diagnostic detail."""
    return build_problem(
        AppError(Category.INTERNAL_ERROR),
        correlation_id=correlation_id,
        request_id=request_id,
    )
