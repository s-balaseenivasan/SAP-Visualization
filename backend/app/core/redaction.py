"""Secret redaction for logs, errors and diagnostics.

Rule: a secret must never reach a log sink, an error message, a health
endpoint, or a stack trace. Redaction is applied at the boundary rather
than trusted to call sites, because the failure mode is silent and
permanent (brief 26: 'sensitive information exposure in logs').
"""
from __future__ import annotations

import re
from typing import Any

MASK = "***REDACTED***"

# Key names whose VALUE is always secret, matched case-insensitively on a
# substring basis so 'DB_PASSWORD' and 'azure_client_secret' both hit.
SECRET_KEY_PARTS: tuple[str, ...] = (
    "password", "passwd", "secret", "token", "apikey", "api_key",
    "private_key", "client_secret", "connection_string", "dsn",
    "credential", "authorization", "auth", "cookie", "session_key",
    "sas", "access_key", "encryption_key", "salt", "pepper",
)

# Confidential SAP business data that must not be logged raw (R-36).
SAP_SENSITIVE_KEY_PARTS: tuple[str, ...] = (
    "pernr", "personnel", "bankn", "iban", "swift", "gstin", "tin_no",
    "pan_number", "permanent_account",
)

# postgres://user:password@host/db  -> mask the password only
_URI_CRED = re.compile(r"(?P<scheme>[a-zA-Z0-9+.\-]+://)(?P<user>[^:/@\s]+):(?P<pw>[^@/\s]+)@")
# key=value / key: value inside free text.
# The key may carry a prefix or suffix (DB_PASSWORD, AZURE_CLIENT_SECRET,
# x_api_key), so a plain  boundary is wrong: "_" is a word character and
# would block the match, silently leaking the most common env-var spelling.
_KV = re.compile(
    r"(?i)(?P<key>[A-Za-z0-9_.\-]*"
    r"(?:" + "|".join(re.escape(k) for k in SECRET_KEY_PARTS) + r")"
    r"[A-Za-z0-9_.\-]*)"
    r"(?P<sep>\s*[=:]\s*)"
    r"(?P<val>\"[^\"]*\"|'[^']*'|[^\s,;}\)]+)"
)
# PostgreSQL keyword/value DSN: password=secret
_PG_KV = re.compile(r"(?i)\bpassword\s*=\s*(?P<val>'[^']*'|\"[^\"]*\"|[^\s]+)")


def is_secret_key(key: str) -> bool:
    k = key.lower()
    return any(p in k for p in SECRET_KEY_PARTS)


def is_sap_sensitive_key(key: str) -> bool:
    k = key.lower()
    return any(p in k for p in SAP_SENSITIVE_KEY_PARTS)


def redact_text(text: str) -> str:
    """Redact secrets appearing inside a free-text string."""
    if not text:
        return text
    out = _URI_CRED.sub(lambda m: f"{m.group('scheme')}{m.group('user')}:{MASK}@", text)
    out = _PG_KV.sub(f"password={MASK}", out)
    out = _KV.sub(lambda m: f"{m.group('key')}{m.group('sep')}{MASK}", out)
    return out


def redact_value(key: str, value: Any) -> Any:
    """Redact a single key/value pair by key name, then by value content."""
    if is_secret_key(key):
        return MASK
    if is_sap_sensitive_key(key):
        return MASK
    if isinstance(value, str):
        return redact_text(value)
    return value


def redact_mapping(data: Any, *, _depth: int = 0) -> Any:
    """Recursively redact a mapping/sequence for safe logging."""
    if _depth > 12:
        return "***DEPTH_LIMIT***"
    if isinstance(data, dict):
        return {k: (MASK if (is_secret_key(str(k)) or is_sap_sensitive_key(str(k)))
                    else redact_mapping(v, _depth=_depth + 1))
                for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        seq = [redact_mapping(v, _depth=_depth + 1) for v in data]
        return type(data)(seq) if isinstance(data, tuple) else seq
    if isinstance(data, str):
        return redact_text(data)
    return data
