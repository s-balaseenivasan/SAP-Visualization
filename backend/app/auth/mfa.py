"""RFC 6238 TOTP multi-factor authentication for local accounts (ADR-018)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6
TOTP_SKEW_STEPS = 1
TOTP_ISSUER = "SAP Historical Data Platform"


def generate_totp_secret() -> str:
    """Return a random 160-bit Base32 secret (unpadded)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _decode_secret(secret: str) -> bytes:
    cleaned = secret.strip().replace(" ", "").upper()
    pad = (-len(cleaned)) % 8
    return base64.b32decode(cleaned + ("=" * pad), casefold=False)


def _hotp(secret: str, counter: int, digits: int = TOTP_DIGITS) -> str:
    key = _decode_secret(secret)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (
        ((digest[offset] & 0x7F) << 24)
        | ((digest[offset + 1] & 0xFF) << 16)
        | ((digest[offset + 2] & 0xFF) << 8)
        | (digest[offset + 3] & 0xFF)
    )
    return str(code_int % (10**digits)).zfill(digits)


def generate_totp_code(secret: str, *, for_time: float | None = None) -> str:
    """Compute the 6-digit TOTP code for `for_time` (defaults to current UTC)."""
    ts = time.time() if for_time is None else for_time
    counter = int(ts // TOTP_PERIOD_SECONDS)
    return _hotp(secret, counter)


def verify_totp_code(
    secret: str,
    code: str,
    *,
    for_time: float | None = None,
    skew_steps: int = TOTP_SKEW_STEPS,
) -> bool:
    """Constant-time verification of a 6-digit TOTP code with clock-skew window."""
    candidate = code.strip()
    if len(candidate) != TOTP_DIGITS or not candidate.isascii() or not candidate.isdigit():
        return False
    ts = time.time() if for_time is None else for_time
    counter = int(ts // TOTP_PERIOD_SECONDS)
    matched = False
    for offset in range(-skew_steps, skew_steps + 1):
        expected = _hotp(secret, counter + offset)
        if hmac.compare_digest(expected, candidate):
            matched = True
    return matched


def provisioning_uri(secret: str, username: str, *, issuer: str = TOTP_ISSUER) -> str:
    """Build an `otpauth://totp/...` URI for authenticator apps."""
    label = quote(f"{issuer}:{username}")
    params = (
        f"secret={quote(secret)}"
        f"&issuer={quote(issuer)}"
        f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_PERIOD_SECONDS}"
    )
    return f"otpauth://totp/{label}?{params}"
