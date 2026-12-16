"""Server-side sessions for local authentication (B2).

Design rules:
  * Two independent timeouts, both enforced:
      - IDLE: `now - last_seen_at > idle_timeout`. Slides on activity.
      - ABSOLUTE: `now >= expires_at`. Fixed when the session is created
        and NEVER extended, whatever the user does. That is the whole
        point of an absolute timeout - a session stolen from an active
        user still dies on schedule.
    Both raise AppError(SESSION_EXPIRED).
  * Session IDs come from `secrets.token_urlsafe(32)` (256 bits). They are
    bearer tokens, so every comparison uses `secrets.compare_digest`.
  * The store is a Protocol. The in-memory implementation is for the test
    suite and single-process local development; a Redis or PostgreSQL
    implementation satisfies the same Protocol without touching the
    manager.
  * The session record holds HASHES of the IP and user agent, never the
    values. They exist to detect a moved session, not to profile a user.
  * No clock is read in this module. `now` is always a parameter.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from threading import Lock
from typing import Protocol

from app.errors.taxonomy import AppError, Category

from .models import UserAccount

SESSION_ID_BYTES = 32


def hash_client_value(value: str | None, *, salt: str = "") -> str | None:
    """One-way digest of an IP or user agent for session binding.

    Returns None for a missing value so "absent" stays distinguishable
    from "present but unknown" - the project forbids collapsing those.
    """
    if value is None:
        return None
    return hashlib.sha256(f"{salt}|{value}".encode()).hexdigest()


@dataclass(frozen=True)
class Session:
    """An authenticated server-side session.

    `session_id` is a bearer token: it is excluded from the repr so it
    cannot reach a log via an f-string or an exception message.
    """

    session_id: str = field(repr=False)
    user_id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    ip_hash: str | None = None
    user_agent_hash: str | None = None
    mfa_verified: bool = True

    def is_idle_expired(self, now: datetime, idle: timedelta) -> bool:
        return (now - self.last_seen_at) > idle

    def is_absolute_expired(self, now: datetime) -> bool:
        return now >= self.expires_at

    def __repr__(self) -> str:
        # Explicit so a new field can never silently start logging a token.
        return (
            f"Session(user_id={self.user_id!r}, created_at={self.created_at!r}, "
            f"last_seen_at={self.last_seen_at!r}, expires_at={self.expires_at!r})"
        )

    __str__ = __repr__


class SessionStore(Protocol):
    """Persistence for sessions. Implementations must not read the clock."""

    def get(self, session_id: str) -> Session | None: ...

    def put(self, session: Session) -> None: ...

    def record_activity(self, session_id: str, now: datetime) -> datetime | None: ...

    def delete(self, session_id: str) -> bool: ...

    def delete_for_user(self, user_id: str) -> int: ...

    def delete_other_for_user(self, user_id: str, keep_session_id: str) -> int: ...

    def mark_mfa_verified(self, session_id: str) -> bool: ...


class InMemorySessionStore:
    """Dict-backed store for tests and single-process local development.

    Not suitable for more than one process: a second worker would not see
    a revocation. A shared implementation of SessionStore is required
    before this is deployed behind more than one worker.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = Lock()

    def get(self, session_id: str) -> Session | None:
        # Dict lookup is not constant-time with respect to the key's
        # value, but it leaks nothing useful: the key is a 256-bit random
        # token, so there is no neighbouring guess to refine. The
        # confirming comparison below is constant-time regardless.
        with self._lock:
            found = self._sessions.get(session_id)
        if found is None:
            return None
        if not secrets.compare_digest(found.session_id, session_id):
            return None
        return found

    def put(self, session: Session) -> None:
        with self._lock:
            self._sessions[session.session_id] = session

    def record_activity(self, session_id: str, now: datetime) -> datetime | None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            last_seen_at = max(now, session.last_seen_at)
            self._sessions[session_id] = replace(session, last_seen_at=last_seen_at)
            return last_seen_at

    def delete(self, session_id: str) -> bool:
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def delete_for_user(self, user_id: str) -> int:
        with self._lock:
            doomed = [
                sid for sid, s in self._sessions.items()
                if hmac.compare_digest(s.user_id, user_id)
            ]
            for sid in doomed:
                del self._sessions[sid]
            return len(doomed)

    def delete_other_for_user(self, user_id: str, keep_session_id: str) -> int:
        with self._lock:
            doomed = [
                sid for sid, s in self._sessions.items()
                if hmac.compare_digest(s.user_id, user_id)
                and not secrets.compare_digest(sid, keep_session_id)
            ]
            for sid in doomed:
                del self._sessions[sid]
            return len(doomed)

    def mark_mfa_verified(self, session_id: str) -> bool:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return False
            self._sessions[session_id] = replace(session, mfa_verified=True)
            return True

    def __len__(self) -> int:
        with self._lock:
            return len(self._sessions)


class SessionManager:
    """Creates, validates and revokes sessions.

    Timeouts are configuration (SecuritySettings.session_idle_timeout_min
    and session_absolute_timeout_h), passed in rather than read here so
    this stays free of settings and of the clock.
    """

    def __init__(
        self,
        store: SessionStore,
        *,
        idle_timeout: timedelta,
        absolute_timeout: timedelta,
    ) -> None:
        if idle_timeout <= timedelta(0):
            raise ValueError("idle_timeout must be positive")
        if absolute_timeout <= timedelta(0):
            raise ValueError("absolute_timeout must be positive")
        self._store = store
        self._idle = idle_timeout
        self._absolute = absolute_timeout

    @property
    def idle_timeout(self) -> timedelta:
        return self._idle

    @property
    def absolute_timeout(self) -> timedelta:
        return self._absolute

    def create(
        self,
        user: UserAccount,
        now: datetime,
        *,
        ip_hash: str | None = None,
        user_agent_hash: str | None = None,
        mfa_verified: bool = True,
    ) -> Session:
        """Open a session for an account that has already authenticated.

        Refuses an inactive or locked account: a session must never
        outlive the account's right to one.
        """
        if not user.is_active:
            raise AppError(
                Category.AUTHENTICATION_FAILED,
                context={"user_id": user.user_id, "reason": "inactive_account"},
            )
        if user.is_locked(now):
            raise AppError(
                Category.AUTHENTICATION_FAILED,
                context={"user_id": user.user_id, "reason": "account_locked"},
            )
        session = Session(
            session_id=secrets.token_urlsafe(SESSION_ID_BYTES),
            user_id=user.user_id,
            created_at=now,
            last_seen_at=now,
            # Fixed here, once. Nothing in this class ever moves it.
            expires_at=now + self._absolute,
            ip_hash=ip_hash,
            user_agent_hash=user_agent_hash,
            mfa_verified=mfa_verified,
        )
        self._store.put(session)
        return session

    def validate(self, session_id: str, now: datetime) -> Session:
        """Return the live session, or raise.

        AUTHENTICATION_REQUIRED when there is no such session (an unknown
        or already-revoked id is indistinguishable to the caller, by
        design - "expired" would confirm that the id once existed).
        SESSION_EXPIRED on either timeout.
        """
        session = self._store.get(session_id)
        if session is None:
            raise AppError(
                Category.AUTHENTICATION_REQUIRED,
                context={"reason": "unknown_session"},
            )
        # Absolute first: a session past its absolute deadline is dead
        # even if it was touched a moment ago.
        if session.is_absolute_expired(now):
            self._store.delete(session.session_id)
            raise AppError(
                Category.SESSION_EXPIRED,
                context={"user_id": session.user_id, "reason": "absolute_timeout"},
            )
        if session.is_idle_expired(now, self._idle):
            self._store.delete(session.session_id)
            raise AppError(
                Category.SESSION_EXPIRED,
                context={"user_id": session.user_id, "reason": "idle_timeout"},
            )
        return session

    def touch(self, session_id: str, now: datetime) -> Session:
        """Validate, then slide the IDLE window only.

        `expires_at` is copied unchanged. Activity cannot buy a session
        more than its absolute lifetime.
        """
        session = self.validate(session_id, now)
        last_seen_at = self._store.record_activity(session_id, now)
        if last_seen_at is None:
            raise AppError(
                Category.AUTHENTICATION_REQUIRED,
                context={"reason": "unknown_session"},
            )
        return replace(session, last_seen_at=last_seen_at)

    def revoke(self, session_id: str) -> bool:
        """Drop one session. True when something was removed."""
        return self._store.delete(session_id)

    def peek(self, session_id: str) -> Session | None:
        """Return the stored session without sliding activity or raising on expiry."""
        return self._store.get(session_id)

    def mark_mfa_verified(self, session_id: str) -> Session | None:
        """Upgrade a pending session after MFA verification."""
        if not self._store.mark_mfa_verified(session_id):
            return None
        return self._store.get(session_id)

    def revoke_all_for_user(self, user_id: str) -> int:
        """Log the user out everywhere. Returns the number removed."""
        return self._store.delete_for_user(user_id)

    def revoke_other_for_user(self, user_id: str, keep_session_id: str) -> int:
        """Revoke all sessions for `user_id` except `keep_session_id`."""
        return self._store.delete_other_for_user(user_id, keep_session_id)
