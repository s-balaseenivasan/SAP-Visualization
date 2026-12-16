"""A `UserStore` backed by `sap_auth`, so administration takes effect.

Every call reads the database, so a deactivation, a password reset or a role
change applies on the next request (measured 2026-12-06: an in-memory store
let a deactivated account sign in).

THE ROLE (revision 0064, owner 2026-12-09): an account is an ADMINISTRATOR
exactly when `sap_auth.user_role_grant` holds `(user_id, 'ADMINISTRATOR')`;
every other account is a normal USER. Permission groups and scoped grants
are retired and no longer read: every active user sees every published
record (revision 0063).
"""
from __future__ import annotations

from typing import Any

from app.auth.models import Role, UserAccount

_ACCOUNT_COLUMNS = """
    SELECT u.user_id::text, u.username, u.password_hash, u.display_name,
           u.is_active, u.failed_attempts, u.locked_until,
           EXISTS (SELECT 1 FROM sap_auth.user_role_grant r
                    WHERE r.user_id = u.user_id AND r.role = 'ADMINISTRATOR'),
           u.must_change_password, u.mfa_enabled, u.totp_secret
      FROM sap_auth.user_account u
"""

_ACCOUNT_COLUMNS_LEGACY = """
    SELECT u.user_id::text, u.username, u.password_hash, u.display_name,
           u.is_active, u.failed_attempts, u.locked_until,
           EXISTS (SELECT 1 FROM sap_auth.user_role_grant r
                    WHERE r.user_id = u.user_id AND r.role = 'ADMINISTRATOR'),
           u.must_change_password
      FROM sap_auth.user_account u
"""


def _account(record: Any) -> UserAccount:
    return UserAccount(
        user_id=record[0],
        username=record[1],
        password_hash=record[2],
        display_name=record[3],
        roles=(Role.ADMINISTRATOR,) if record[7] else (Role.USER,),
        is_active=record[4],
        failed_attempts=record[5],
        locked_until=record[6],
        must_change_password=bool(record[8]) if len(record) > 8 else False,
        mfa_enabled=bool(record[9]) if len(record) > 9 else False,
        totp_secret=record[10] if len(record) > 10 else None,
    )


class PostgresUserStore:
    """Reads accounts from `sap_auth` on every call.

    NO CACHING, deliberately. `UserStore.find_by_id` is documented as
    required *"so a revoked grant takes effect immediately instead of at
    the next login"*, and `authenticate_session` calls it on every
    request. A cache here would reintroduce exactly the staleness that
    contract exists to prevent - and would have hidden the measured
    deactivation gap all over again.
    """

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    def find_by_username(self, username: str) -> UserAccount | None:
        name = username.strip()
        if not name:
            return None
        with self._pool.connection() as conn, conn.cursor() as cur:
            try:
                cur.execute(
                    f"{_ACCOUNT_COLUMNS} WHERE lower(u.username) = lower(%s)",
                    (name,),
                )
            except Exception:
                conn.rollback()
                cur.execute(
                    f"{_ACCOUNT_COLUMNS_LEGACY} WHERE lower(u.username) = lower(%s)",
                    (name,),
                )
            record = cur.fetchone()
            return _account(record) if record is not None else None

    def find_by_id(self, user_id: str) -> UserAccount | None:
        if not user_id:
            return None
        with self._pool.connection() as conn, conn.cursor() as cur:
            try:
                cur.execute(
                    f"{_ACCOUNT_COLUMNS} WHERE u.user_id = %s::uuid",
                    (user_id,),
                )
            except Exception:
                conn.rollback()
                try:
                    cur.execute(
                        f"{_ACCOUNT_COLUMNS_LEGACY} WHERE u.user_id = %s::uuid",
                        (user_id,),
                    )
                except Exception:
                    # A malformed id is "no such user", not a 500.
                    conn.rollback()
                    return None
            record = cur.fetchone()
            return _account(record) if record is not None else None

    def replace(self, user: UserAccount) -> None:
        """Persist the mutable sign-in state: lockout counters only.

        The login path calls this to record a failed attempt or a
        lockout. It deliberately writes NEITHER the password hash nor
        the display name nor the grants: those are administrative facts
        owned by the admin API, and letting the authentication path
        overwrite them would mean a sign-in could silently revert an
        administrator's change.
        """
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE sap_auth.user_account
                   SET failed_attempts = %s,
                       locked_until = %s,
                       updated_at = now()
                 WHERE user_id = %s::uuid
                """,
                (user.failed_attempts, user.locked_until, user.user_id),
            )
            conn.commit()

    def update_password(
        self, user_id: str, password_hash: str, *, must_change_password: bool = False
    ) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE sap_auth.user_account
                   SET password_hash = %s,
                       must_change_password = %s,
                       failed_attempts = 0,
                       locked_until = NULL,
                       updated_at = now()
                 WHERE user_id = %s::uuid
                """,
                (password_hash, must_change_password, user_id),
            )
            if getattr(cur, "rowcount", 1) == 0:
                raise KeyError(f"unknown user: {user_id}")
            conn.commit()

    def update_mfa(
        self, user_id: str, *, totp_secret: str | None, mfa_enabled: bool
    ) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE sap_auth.user_account
                   SET totp_secret = %s,
                       mfa_enabled = %s,
                       updated_at = now()
                 WHERE user_id = %s::uuid
                """,
                (totp_secret, mfa_enabled, user_id),
            )
            if getattr(cur, "rowcount", 1) == 0:
                raise KeyError(f"unknown user: {user_id}")
            conn.commit()
