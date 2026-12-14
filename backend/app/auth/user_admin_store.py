"""Reads and writes `sap_auth` for user administration (revision 0064).

Two roles only: an account is an ADMINISTRATOR exactly when
`sap_auth.user_role_grant` holds its `ADMINISTRATOR` row; every other
account is a normal user. Permission groups and scoped grants are retired.

Rules that hold for every function here:

* **Every value is bound.** Identifiers are literal text in the SQL.
* **Admin changes are logged in the SAME transaction** as the change, on the
  caller's cursor, so a change cannot commit without its log row.
* **No password material leaves.** `password_hash` is written, never
  selected; no function returns, logs or echoes a plaintext.
* **No hard delete of a user.** Deactivation keeps the row, so the log can
  always name who did what.
* **Last-administrator protection is the database's.** The 0064 triggers
  refuse deactivating, or removing the role of, the last active
  administrator; an application pre-check could not hold under concurrency.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol


class _Cursor(Protocol):
    def execute(self, query: str, params: Any = ..., /) -> Any: ...
    def fetchone(self) -> Any: ...
    def fetchall(self) -> list[Any]: ...

    @property
    def rowcount(self) -> int: ...


@dataclass(frozen=True, slots=True)
class UserRow:
    user_id: str
    username: str
    display_name: str
    email: str | None
    department: str | None
    is_active: bool
    locked_until: Any
    last_login_at: Any
    must_change_password: bool
    is_admin: bool


class UsernameAlreadyExists(RuntimeError):
    """A username is a stable identity; reusing one would re-point the log
    at a different person."""


class LastAdministratorProtected(RuntimeError):
    """Raised from the DATABASE trigger: the change would leave no active
    administrator. A distinct type so the route answers 409, not 500."""


#: The one column list every user read uses. `password_hash` is absent on
#: purpose: a column that is never selected cannot leak through a later
#: change to a serialiser.
_IS_ADMIN = """EXISTS (SELECT 1 FROM sap_auth.user_role_grant r
                        WHERE r.user_id = u.user_id AND r.role = 'ADMINISTRATOR')"""

# Built only from the module constant above - every user value is a bound
# %s parameter - so there is no injection path. Bandit/ruff cannot see that.
_USER_COLUMNS = f"""
        SELECT u.user_id::text, u.username, u.display_name, u.email,
               u.department, u.is_active, u.locked_until, u.last_login_at,
               u.must_change_password,
               {_IS_ADMIN} AS is_admin
        FROM sap_auth.user_account u
"""  # noqa: S608

_FILTER = f"""
        WHERE (%s::text IS NULL
               OR strpos(lower(u.username), lower(%s::text)) > 0
               OR strpos(lower(u.display_name), lower(%s::text)) > 0)
          AND (%s::boolean IS NULL OR u.is_active = %s::boolean)
          AND (%s::boolean IS NULL OR {_IS_ADMIN} = %s::boolean)
"""

_USER_SORT = {
    "username": "u.username",
    "display_name": "lower(u.display_name)",
    "role": "is_admin",
    "status": "u.is_active",
    "last_signed_in": "u.last_login_at",
}


def _user_row(record: Any) -> UserRow:
    return UserRow(
        user_id=record[0], username=record[1], display_name=record[2],
        email=record[3], department=record[4], is_active=record[5],
        locked_until=record[6], last_login_at=record[7],
        must_change_password=record[8], is_admin=bool(record[9]),
    )


def user_page(
    cur: _Cursor,
    *,
    search: str | None = None,
    active: bool | None = None,
    administrator: bool | None = None,
    sort: str = "username",
    descending: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[UserRow], int]:
    """Filter and order the directory before taking a page."""
    params = (search, search, search, active, active, administrator, administrator)
    cur.execute(
        f"SELECT count(*) FROM sap_auth.user_account u {_FILTER}",  # noqa: S608 - constants; values bound
        params,
    )
    total = int(cur.fetchone()[0])
    ordering = _USER_SORT[sort]
    direction = "DESC" if descending else "ASC"
    cur.execute(
        f"{_USER_COLUMNS} {_FILTER} ORDER BY {ordering} {direction} NULLS LAST, u.username, u.user_id "  # noqa: S608 - allowlisted ordering
        "LIMIT %s OFFSET %s",
        (*params, limit, offset),
    )
    return [_user_row(r) for r in cur.fetchall()], total


def user_summary(cur: _Cursor, user_id: str) -> UserRow | None:
    """One user in the list shape, or None for an unknown id."""
    cur.execute(f"{_USER_COLUMNS} WHERE u.user_id = %s::uuid", (user_id,))
    record = cur.fetchone()
    return _user_row(record) if record is not None else None


def create_user(
    cur: _Cursor,
    *,
    username: str,
    display_name: str,
    password_hash: str,
    is_admin: bool = False,
    email: str | None = None,
    department: str | None = None,
    must_change_password: bool = True,
) -> str:
    """Insert one account (and its ADMINISTRATOR row) and return its id.

    `must_change_password` defaults TRUE: the administrator who set the
    initial password knows it.
    """
    cur.execute(
        "SELECT 1 FROM sap_auth.user_account WHERE lower(username) = lower(%s)",
        (username,),
    )
    if cur.fetchone() is not None:
        raise UsernameAlreadyExists(f"username already in use: {username!r}")

    cur.execute(
        """
        INSERT INTO sap_auth.user_account
            (username, display_name, password_hash, email, department,
             must_change_password)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING user_id
        """,
        (username, display_name, password_hash, email, department,
         must_change_password),
    )
    row = cur.fetchone()
    if row is None:  # pragma: no cover - INSERT ... RETURNING always returns
        raise RuntimeError("user insert returned no id")
    user_id = str(row[0])
    if is_admin:
        cur.execute(
            "INSERT INTO sap_auth.user_role_grant (user_id, role) "
            "VALUES (%s::uuid, 'ADMINISTRATOR')",
            (user_id,),
        )
    return user_id


def set_password(
    cur: _Cursor,
    *,
    user_id: str,
    password_hash: str,
    must_change_password: bool = True,
) -> None:
    """Replace the hash AND clear the lockout.

    An administrator resetting the password of a locked-out user means them
    to be able to sign in; leaving the lock would make the reset silently
    ineffective. Takes a HASH, never a plaintext.
    """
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


def is_last_admin_violation(exc: BaseException) -> bool:
    """True when a database error came from a 0064 last-administrator trigger.

    Matched on the trigger's message: SQLSTATE `restrict_violation` alone
    would also match any other restrict in the schema.
    """
    return "last active administrator" in str(exc).lower()


def record_change(
    cur: _Cursor,
    *,
    actor_username: str,
    change_type: str,
    outcome: str,
    subject_user_id: str,
    actor_user_id: str | None = None,
    previous_value: str | None = None,
    new_value: str | None = None,
    detail: str | None = None,
) -> None:
    """Append one administrative change to `sap_auth.permission_change_log`.

    Same cursor as the change, so both commit or neither does. `outcome` is
    SUCCESS, FAILURE or REFUSED (a CHECK constraint enforces it). A REFUSED
    attempt is logged too: a log of successes cannot show an attempt.
    """
    cur.execute(
        """
        INSERT INTO sap_auth.permission_change_log (
            actor_user_id, actor_username, subject_user_id, change_type,
            previous_value, new_value, outcome, detail
        ) VALUES (%s::uuid, %s, %s::uuid, %s, %s, %s, %s, %s)
        """,
        (actor_user_id, actor_username, subject_user_id, change_type,
         previous_value, new_value, outcome, detail),
    )


_ACTIVITY = """
    FROM (
        SELECT l.occurred_at, 'ADMIN'::text AS source, l.change_type AS event,
               l.outcome, l.actor_username AS actor, s.username AS subject,
               l.detail, l.change_id AS entry_id
          FROM sap_auth.permission_change_log l
          LEFT JOIN sap_auth.user_account s ON s.user_id = l.subject_user_id
        UNION ALL
        SELECT e.occurred_at, 'SIGN_IN'::text, e.event_type, e.outcome,
               COALESCE(e.username, u.username), COALESCE(e.username, u.username),
               e.detail, e.event_id
          FROM sap_auth.audit_event e
          LEFT JOIN sap_auth.user_account u ON u.user_id = e.user_id
    ) t
    WHERE (%s::date IS NULL OR occurred_at >= (%s::date::timestamp AT TIME ZONE 'Asia/Kolkata'))
      AND (%s::date IS NULL OR occurred_at < ((%s::date + 1)::timestamp AT TIME ZONE 'Asia/Kolkata'))
      AND (%s::text IS NULL OR strpos(lower(actor), lower(%s::text)) > 0)
      AND (%s::text IS NULL OR event = %s::text)
      AND (%s::text IS NULL OR strpos(lower(subject), lower(%s::text)) > 0)
"""


def activity_log_page(
    cur: _Cursor, *, limit: int, offset: int, date_from: date | None = None,
    date_to: date | None = None, actor: str | None = None,
    event: str | None = None, subject: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Search both append-only logs, with date bounds in the display timezone."""
    params = (date_from, date_from, date_to, date_to, actor, actor, event, event, subject, subject)
    cur.execute(f"SELECT count(*) {_ACTIVITY}", params)  # noqa: S608 - constant; values bound
    total = int(cur.fetchone()[0])
    cols = ("occurred_at", "source", "event", "outcome", "actor", "subject", "detail")
    cur.execute(
        f"SELECT {', '.join(cols)} {_ACTIVITY} "  # noqa: S608 - constants; values bound
        "ORDER BY occurred_at DESC, source, entry_id DESC LIMIT %s OFFSET %s",
        (*params, limit, offset),
    )
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()], total


def record_auth_event(
    cur: _Cursor,
    *,
    event_type: str,
    outcome: str,
    username: str | None,
    user_id: str | None,
    detail: str | None,
) -> None:
    """Append one sign-in / sign-out event to `sap_auth.audit_event`."""
    cur.execute(
        """
        INSERT INTO sap_auth.audit_event
            (event_type, username, user_id, outcome, detail)
        VALUES (%s, %s, %s::uuid, %s, %s)
        """,
        (event_type, (username or None) and username[:64], user_id, outcome,
         detail),
    )
