"""The login flow, assembled from the auth primitives.

This is the ONE place where rate limiting, password verification, account
state and session creation meet. Keeping it in a single function is what
makes the ordering reviewable, and the ordering is the security property:

1. Rate-limit check FIRST. A locked-out attacker must not reach the
   password hash at all - Argon2 is deliberately expensive, so verifying
   first would turn the login endpoint into an amplification vector.
2. Look the user up. If absent, run `dummy_verify()` anyway and report the
   same failure. Skipping the hash for an unknown user makes login time a
   username oracle.
3. Verify the password.
4. Check account state (active, not locked).
5. Only then create a session.

Every failure path records the attempt and returns the SAME category,
`AUTHENTICATION_FAILED`, with no hint about which step failed. The reason
travels in the audit context, which goes to the log, never to the client.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.errors.taxonomy import AppError, Category

from .mfa import generate_totp_secret, provisioning_uri, verify_totp_code
from .models import UserAccount
from .passwords import (
    PasswordPolicyError,
    dummy_verify,
    hash_password,
    verify_password,
)
from .rate_limit import LoginRateLimiter
from .sessions import Session, SessionManager, hash_client_value
from .store import UserStore


@dataclass(frozen=True)
class LoginResult:
    user: UserAccount
    session: Session


@dataclass(frozen=True)
class AuditEvent:
    """One security-relevant event, for the append-only trail."""

    event_type: str
    outcome: str          # SUCCESS | FAILURE | DENIED
    username: str | None = None
    user_id: str | None = None
    t_code: str | None = None
    dataset_id: str | None = None
    detail: str | None = None


class AuditSink:
    """Collects audit events. The in-memory default is development-only.

    A production sink writes to `sap_auth.audit_event`, which revision
    0010 created with INSERT-only grants so the application cannot rewrite
    its own trail.
    """

    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    def record(self, event: AuditEvent) -> None:
        self._events.append(event)

    @property
    def events(self) -> tuple[AuditEvent, ...]:
        return tuple(self._events)


_LOG = logging.getLogger(__name__)


class PostgresAuditSink(AuditSink):
    """Writes every sign-in / sign-out event to `sap_auth.audit_event`.

    This is what the administrator's log reads. Before 2026-12-09 nothing
    wrote that table (0 rows in production): sign-ins lived only in memory
    and vanished on restart.

    Written on its own connection and committed at once, so a failed sign-in
    is recorded even though the request that caused it fails. If the write
    itself fails, the sign-in is NOT blocked - an outage of the log must not
    lock every user out - but the failure is logged at ERROR, never silent.
    """

    def __init__(self, pool: Any) -> None:
        super().__init__()
        self._pool = pool

    def record(self, event: AuditEvent) -> None:
        super().record(event)
        from .user_admin_store import record_auth_event

        try:
            with self._pool.connection() as conn, conn.cursor() as cur:
                record_auth_event(
                    cur, event_type=event.event_type, outcome=event.outcome,
                    username=event.username, user_id=event.user_id,
                    detail=event.detail,
                )
                conn.commit()
        except Exception:
            _LOG.exception("audit_event write failed: %s %s",
                           event.event_type, event.outcome)


class AuthService:
    def __init__(
        self,
        *,
        users: UserStore,
        sessions: SessionManager,
        limiter: LoginRateLimiter,
        audit: AuditSink,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._limiter = limiter
        self._audit = audit

    # -- the one failure the client ever sees -------------------------
    def _fail(
        self, username: str, ip: str, now: datetime, reason: str
    ) -> AppError:
        self._limiter.record_failure(username, ip, now)
        self._audit.record(AuditEvent(
            event_type="LOGIN", outcome="FAILURE",
            username=username, detail=reason,
        ))
        # Identical category, identical message, whatever the reason.
        return AppError(
            Category.AUTHENTICATION_FAILED,
            context={"username": username, "reason": reason},
        )

    def login(
        self,
        *,
        username: str,
        password: str,
        ip: str,
        user_agent: str | None,
        now: datetime,
        totp_code: str | None = None,
        require_mfa: bool = False,
        local_auth_allowed: bool = True,
    ) -> LoginResult:
        if not local_auth_allowed:
            self._audit.record(AuditEvent(
                event_type="LOGIN", outcome="DENIED",
                username=username, detail="local_auth_disabled",
            ))
            raise AppError(
                Category.AUTHENTICATION_FAILED,
                context={"username": username, "reason": "local_auth_disabled"},
            )

        # 1. Rate limit before any expensive work.
        try:
            self._limiter.check(username, ip, now)
        except AppError:
            self._audit.record(AuditEvent(
                event_type="LOGIN", outcome="DENIED",
                username=username, detail="rate_limited",
            ))
            raise

        # 2. Look up. An unknown user still pays for a hash.
        user = self._users.find_by_username(username)
        if user is None:
            # Burn an equivalent Argon2 verification so an unknown
            # username costs the same wall-clock time as a wrong
            # password. `dummy_verify()` takes no argument on purpose:
            # it hashes a FIXED plaintext, because feeding the candidate
            # in would make the work depend on the attacker's input.
            dummy_verify()
            raise self._fail(username, ip, now, "unknown_user")

        # 3. Verify.
        if not verify_password(user.password_hash, password):
            raise self._fail(username, ip, now, "bad_password")

        # 4. Account state. Checked AFTER the password so that probing a
        #    disabled account still costs a verification and reveals
        #    nothing a wrong password would not.
        if not user.is_active:
            raise self._fail(username, ip, now, "inactive_account")
        if user.is_locked(now):
            raise self._fail(username, ip, now, "account_locked")

        # 5. MFA check when enrolled or mandated by policy.
        mfa_needed = require_mfa or user.mfa_enabled
        if mfa_needed and user.mfa_enabled and totp_code is not None:
            if not user.totp_secret or not verify_totp_code(user.totp_secret, totp_code):
                raise self._fail(username, ip, now, "invalid_mfa_code")
            mfa_verified = True
        else:
            mfa_verified = not mfa_needed

        # 6. Session.
        session = self._sessions.create(
            user, now,
            ip_hash=hash_client_value(ip),
            user_agent_hash=hash_client_value(user_agent),
            mfa_verified=mfa_verified,
        )
        self._limiter.record_success(username, ip)
        self._audit.record(AuditEvent(
            event_type="LOGIN", outcome="SUCCESS",
            username=user.username, user_id=user.user_id,
            detail=None if mfa_verified else "mfa_pending",
        ))
        return LoginResult(user=user, session=session)

    def change_password(
        self,
        *,
        user: UserAccount,
        current_password: str,
        new_password: str,
        current_session_id: str,
    ) -> UserAccount:
        if not verify_password(user.password_hash, current_password):
            self._audit.record(AuditEvent(
                event_type="PASSWORD_CHANGE", outcome="FAILURE",
                username=user.username, user_id=user.user_id,
                detail="bad_current_password",
            ))
            raise AppError(
                Category.AUTHENTICATION_FAILED,
                detail="Current password is incorrect.",
                context={"reason": "bad_current_password"},
            )
        if new_password == current_password:
            raise AppError(
                Category.SELECTION_INVALID,
                detail="New password must differ from the current password.",
                context={"reason": "password_reused"},
            )
        if new_password.strip().casefold() == user.username.strip().casefold():
            raise AppError(
                Category.SELECTION_INVALID,
                detail="Password cannot match your username.",
                context={"reason": "password_matches_username"},
            )
        try:
            new_hash = hash_password(new_password)
        except PasswordPolicyError as exc:
            raise AppError(
                Category.SELECTION_INVALID,
                detail=str(exc),
                context={"reason": "password_policy"},
            ) from exc

        self._users.update_password(
            user.user_id, new_hash, must_change_password=False
        )
        updated = self._users.find_by_id(user.user_id)
        if updated is None:  # pragma: no cover
            raise AppError(Category.NOT_FOUND)
        self._audit.record(AuditEvent(
            event_type="PASSWORD_CHANGE", outcome="SUCCESS",
            username=user.username, user_id=user.user_id,
        ))
        # Revoke any other sessions while keeping this session active.
        self._sessions.revoke_other_for_user(user.user_id, current_session_id)
        return updated

    def begin_mfa_setup(self, *, user: UserAccount) -> tuple[str, str]:
        secret = generate_totp_secret()
        self._users.update_mfa(
            user.user_id, totp_secret=secret, mfa_enabled=False
        )
        return secret, provisioning_uri(secret, user.username)

    def confirm_mfa_setup(
        self,
        *,
        user: UserAccount,
        session_id: str,
        totp_code: str,
        ip: str,
        now: datetime,
    ) -> tuple[UserAccount, Session]:
        self._limiter.check(user.username, ip, now)
        if not user.totp_secret or not verify_totp_code(user.totp_secret, totp_code):
            raise self._fail(user.username, ip, now, "invalid_mfa_code")
        self._users.update_mfa(
            user.user_id, totp_secret=user.totp_secret, mfa_enabled=True
        )
        self._limiter.record_success(user.username, ip)
        session = self._sessions.mark_mfa_verified(session_id)
        updated = self._users.find_by_id(user.user_id)
        if session is None or updated is None:  # pragma: no cover
            raise AppError(Category.AUTHENTICATION_REQUIRED)
        self._audit.record(AuditEvent(
            event_type="MFA_ENABLE", outcome="SUCCESS",
            username=user.username, user_id=user.user_id,
        ))
        return updated, session

    def verify_mfa(
        self,
        *,
        user: UserAccount,
        session_id: str,
        totp_code: str,
        ip: str,
        now: datetime,
    ) -> Session:
        self._limiter.check(user.username, ip, now)
        if not user.mfa_enabled or not user.totp_secret or not verify_totp_code(
            user.totp_secret, totp_code
        ):
            raise self._fail(user.username, ip, now, "invalid_mfa_code")
        self._limiter.record_success(user.username, ip)
        session = self._sessions.mark_mfa_verified(session_id)
        if session is None:  # pragma: no cover
            raise AppError(Category.AUTHENTICATION_REQUIRED)
        self._audit.record(AuditEvent(
            event_type="MFA_VERIFY", outcome="SUCCESS",
            username=user.username, user_id=user.user_id,
        ))
        return session

    def clear_user_lockout(self, username: str) -> None:
        """Synchronize the in-memory limiter after an administrative unlock."""
        self._limiter.reset(username)

    def logout(
        self,
        session_id: str,
        *,
        user_id: str | None = None,
        username: str | None = None,
    ) -> bool:
        resolved_user_id = user_id
        resolved_username = username
        if resolved_user_id is None or resolved_username is None:
            session = self._sessions.peek(session_id)
            if session is not None:
                resolved_user_id = resolved_user_id or session.user_id
                if resolved_username is None and resolved_user_id:
                    account = self._users.find_by_id(resolved_user_id)
                    if account is not None:
                        resolved_username = account.username
        revoked = self._sessions.revoke(session_id)
        self._audit.record(AuditEvent(
            event_type="LOGOUT",
            outcome="SUCCESS" if revoked else "FAILURE",
            username=resolved_username,
            user_id=resolved_user_id,
        ))
        return revoked

    def authenticate_session(
        self, session_id: str, now: datetime
    ) -> tuple[UserAccount, Session]:
        """Resolve a session cookie to its account.

        Re-reads the ACCOUNT on every request rather than trusting the
        session: a revoked grant or a disabled account must take effect
        immediately, not at the next login. A session that outlives its
        account's rights is the classic stale-authorisation bug.
        """
        session = self._sessions.validate(session_id, now)
        user = self._users.find_by_id(session.user_id)
        if user is None or not user.is_active:
            self._sessions.revoke(session_id)
            raise AppError(
                Category.AUTHENTICATION_REQUIRED,
                context={"reason": "account_unavailable"},
            )
        self._sessions.touch(session_id, now)
        return user, session

    @property
    def audit(self) -> AuditSink:
        return self._audit

    @property
    def sessions(self) -> SessionManager:
        """Exposed so the HTTP layer can align cookie lifetime with the
        session's absolute timeout. A cookie that outlives the session
        leaves the browser presenting a credential the server has already
        discarded; one that dies first logs the user out early."""
        return self._sessions
