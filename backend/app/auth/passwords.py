"""Argon2id password hashing for local accounts (B2).

Design rules:
  * Argon2id via argon2-cffi with the RFC 9106 LOW MEMORY profile
    (t=3, m=64 MiB, p=4). MEASURED on the development machine:
    ~73 ms to hash, ~52 ms to verify. Fast enough for an interactive
    sign-in, slow enough to make offline cracking expensive.
  * `verify_password` NEVER raises for a bad password or a malformed
    stored hash - it returns False. A raised exception on the sign-in path
    becomes a 500 and tells an attacker that the stored value is unusual.
  * A password hash must never appear in a repr, a str or a log line.
    Nothing in this module formats a hash into a message.
  * Minimum length 12 (ADR-018 local accounts bypass tenant conditional
    access). Maximum length 1024 because Argon2 work is proportional to
    the input: a 10 MB "password" is a denial-of-service vector, and the
    check must happen BEFORE any hashing work is done.
  * `dummy_verify()` exists so the HTTP layer can spend the same Argon2
    work for an unknown username as for a known one. Without it, response
    timing enumerates valid usernames.
"""
from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import (
    HashingError,
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)
from argon2.profiles import RFC_9106_LOW_MEMORY

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024

_HASHER = PasswordHasher.from_parameters(RFC_9106_LOW_MEMORY)

# A fixed hash of a value that is not a usable credential, used only to
# burn the same CPU time as a real verification. It is generated at import
# time so no literal hash is committed to source control.
_DUMMY_PLAINTEXT = "dummy-verify-not-a-credential"
_DUMMY_HASH = _HASHER.hash(_DUMMY_PLAINTEXT)


class PasswordPolicyError(ValueError):
    """Raised when a candidate password violates the length policy.

    Deliberately NOT an AppError: policy violation on *setting* a password
    is a validation concern for the caller to map, and the message must
    never be allowed to echo the password itself.
    """


def validate_password_length(plain: str) -> None:
    """Check the length policy. Raises PasswordPolicyError, never echoes."""
    n = len(plain)
    if n < MIN_PASSWORD_LENGTH:
        raise PasswordPolicyError(
            f"password must be at least {MIN_PASSWORD_LENGTH} characters"
        )
    if n > MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError(
            f"password must be at most {MAX_PASSWORD_LENGTH} characters"
        )


def hash_password(plain: str) -> str:
    """Hash a password with Argon2id. Raises PasswordPolicyError on length."""
    validate_password_length(plain)
    try:
        return _HASHER.hash(plain)
    except HashingError as exc:
        # Never include `plain` or any derived value in the message.
        raise RuntimeError("password hashing failed") from exc


def verify_password(password_hash: str, plain: str) -> bool:
    """Verify a password against a stored hash. Returns False, never raises.

    False is returned for a mismatch, a malformed/unsupported stored hash,
    and for an over-long candidate (which is rejected before any Argon2
    work, so an over-long input cannot be used to burn CPU).

    The minimum length is NOT enforced here: an existing account whose
    hash predates a policy change must still be able to sign in, and
    rejecting short candidates early would leak the policy through timing.
    """
    if len(plain) > MAX_PASSWORD_LENGTH:
        return False
    try:
        return _HASHER.verify(password_hash, plain)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when the stored hash was made with weaker-than-current parameters.

    A malformed or unreadable hash is reported as needing a rehash: it
    cannot be trusted, and the caller's remedy (re-hash on next successful
    sign-in) is the correct one.
    """
    try:
        return _HASHER.check_needs_rehash(password_hash)
    except (InvalidHashError, VerificationError):
        return True


def dummy_verify() -> bool:
    """Burn one Argon2 verification so an unknown user costs the same time.

    Call this on the sign-in path when the username does not exist, or the
    account has no usable hash. Always returns False.
    """
    try:
        _HASHER.verify(_DUMMY_HASH, "not-the-dummy-plaintext")
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return False
