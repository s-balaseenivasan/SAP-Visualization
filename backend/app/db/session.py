"""Database connection configuration and pooling.

Every application session MUST establish its authorisation scope before
running a query. RLS is fail-closed (an unset scope sees nothing), so a
forgotten scope yields empty results rather than a data leak - but an
empty result is still a bug, so set_session_scope() is mandatory and
validates its inputs.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Final, Protocol

from psycopg.abc import Buffer
from psycopg.adapt import Loader

from app.core.settings import DatabaseRole, DatabaseSettings
from app.db.connection_safety import assert_connection_is_safe

# Company codes and source systems are SAP identifiers; restrict hard so
# they can never carry a payload into a SET statement.
_BUKRS = re.compile(r"^[A-Za-z0-9_-]{1,10}$")
_SRCSYS = re.compile(r"^[A-Za-z0-9_-]{1,20}$")


class ScopeError(ValueError):
    """Raised when an authorisation scope is missing or malformed."""


@dataclass(frozen=True)
class SessionScope:
    """The authorisation scope applied to a database session."""

    company_codes: tuple[str, ...]
    source_systems: tuple[str, ...]
    user_id: str | None = None

    def __post_init__(self) -> None:
        if not self.company_codes:
            raise ScopeError("at least one company code is required")
        if not self.source_systems:
            raise ScopeError("at least one source system is required")
        for c in self.company_codes:
            if not _BUKRS.match(c):
                raise ScopeError(f"invalid company code: {c!r}")
        for s in self.source_systems:
            if not _SRCSYS.match(s):
                raise ScopeError(f"invalid source system: {s!r}")


class _Cursor(Protocol):
    def execute(self, query: str, params: Any = ..., /) -> Any: ...

    # Needed by the identity verification below, which READS the
    # session's effective role back rather than assuming the SET ROLE
    # produced it.
    def fetchone(self) -> Any: ...


#: The role every scoped read runs as.
#:
#: A NOLOGIN group role by design (`db/migrations/V001`), so a deployment
#: connects as a login user that is a MEMBER of it. That membership is
#: what makes the SET ROLE below succeed.
SCOPED_READ_ROLE: Final[str] = "sap_app"


def assume_scoped_role(cur: _Cursor, role: str = SCOPED_READ_ROLE) -> None:
    """Drop to the application role before any scoped read.

    WHY THIS IS NOT OPTIONAL

    Row-Level Security does not apply to a superuser, nor to any role
    holding `rolbypassrls`. Setting `app.company_codes` without also
    becoming a non-bypass role therefore applies NO authorization at
    all: the scope variables are set, the policies are in place, and
    every row is still returned.

    Measured 2026-12-05 on the real request path: a user granted company
    6400 only was served a company 1885 record, and its per-currency
    totals included 777.00 INR belonging to a company it cannot access.
    Cause, measured not inferred - the pool connected as `postgres`
    (`rolsuper=t`, `rolbypassrls=t`), so the one control the whole
    authorization model rests on was silently inert. The grid, the
    totals and the export were all affected, because all three resolve
    through this same session.

    `SET ROLE sap_app` fixes it at the session level rather than by
    adding a company predicate to every query: `current_user` becomes a
    role with `rolbypassrls = false`, so PostgreSQL enforces the
    policies whatever the connecting user is. That ordering matters -
    an application-side WHERE clause can be forgotten on one query path,
    while a session that cannot bypass RLS protects every path,
    including hand-written SQL and future ones.

    It is deliberately NOT a no-op when the session is already
    `sap_app`: re-asserting is convergent, and a check-then-set would
    add a round trip to save nothing.
    """
    if not role.replace("_", "").isalnum():
        # Defence in depth: the role name is a module constant today,
        # and SET ROLE cannot take a bound parameter, so the identifier
        # is validated rather than trusted.
        raise ScopeError(f"refusing to SET ROLE with {role!r}")
    cur.execute(f"SET ROLE {role}")


def apply_session_scope(
    cur: _Cursor, scope: SessionScope, *, assume_role: bool = True
) -> None:
    """Apply RLS scope to the current session, and prove it will hold.

    set_config() is used rather than SET so the values are bound as
    parameters; identifiers are additionally validated in SessionScope.

    `assume_role` defaults to True because a scope without the role
    change enforces nothing - see `assume_scoped_role`. It exists only
    for callers that have already assumed a role (an importer running as
    `sap_worker` must not be switched to `sap_app` mid-transaction),
    never as a way to skip the control.

    WHY THE IDENTITY IS VERIFIED HERE AND NOT AT CONNECT TIME

    `assume_scoped_role` issues the SET ROLE; it does not establish that
    the result cannot bypass RLS. Three measured ways that can diverge:

    * The SET ROLE can fail. It succeeds only if the connecting login
      user is a member of the target role, and a caller that swallowed
      the error would carry on as a superuser.
    * The role can be granted BYPASSRLS later. The name in the
      configuration would not change, so a check by name still passes -
      which §2 anticipates: verification must not *"rely solely on
      configuration names."*
    * `RESET ROLE` restores the connecting identity. Measured: after
      `RESET ROLE` the session is `postgres` with `rolsuper=t` and
      `rolbypassrls=t` again. A connect-time check cannot see that.

    So the identity is read back from PostgreSQL on this cursor, after
    the role change, on the path that is about to run the query. The
    cost is one round trip per scoped request, against the measured
    alternative of serving another company's financial records.

    It runs for `assume_role=False` too. That caller has a role of its
    own, and the question is the same one: can this identity bypass RLS?
    """
    if assume_role:
        # FIRST. The scope variables are session-level and survive the
        # role change, whereas reading rows before the role change would
        # read them unscoped.
        assume_scoped_role(cur)
    # SECOND, and before the scope: if the identity can bypass RLS, the
    # scope is decoration and no query may run on this session.
    assert_connection_is_safe(cur)
    cur.execute("SELECT set_config('app.company_codes', %s, false)",
                (",".join(scope.company_codes),))
    cur.execute("SELECT set_config('app.source_systems', %s, false)",
                (",".join(scope.source_systems),))
    if scope.user_id:
        cur.execute("SELECT set_config('app.user_id', %s, false)", (scope.user_id,))
    # Always written, never left to inherit. See `allow_restricted_evidence`.
    set_restricted_evidence(cur, False)


def set_restricted_evidence(cur: _Cursor, allowed: bool) -> None:
    """Open or close the gate on RESTRICTED-scope quarantine evidence.

    WHY THIS EXISTS, AND WHY IT IS NOT A WHERE CLAUSE
    -------------------------------------------------
    `sap_config.import_quarantine_event` carries FORCE row-level
    security with two SELECT policies, measured 2026-12-06:

    * `p_quarantine_company_source` - `COMPANY_SCOPED` rows, visible
      within `app.company_codes` / `app.source_systems`.
    * `p_quarantine_restricted_evidence` - `RESTRICTED` rows, visible
      only when `app.restricted_evidence` is exactly `'on'`.

    The policies were already in the schema. **Nothing in `app/` ever
    set the flag** - measured: zero references to
    `app.restricted_evidence` outside the migration - so RESTRICTED
    evidence was unreachable by every application path, and the one
    control §10 asks for existed without being usable.

    It is a session setting rather than a query predicate for the
    reason this project has already recorded: *"a `WHERE` clause can be
    forgotten on one path; a session that cannot bypass RLS protects
    every path."* A new report, an export or a background job reading
    this table inherits the gate without having to remember it.

    The default is CLOSED, written explicitly on every scope
    application. An unset flag already fails closed (`COALESCE(...,
    'off')` in the policy), but writing it means a pooled connection
    cannot carry an open gate into the next request - the measured
    cross-request hazard that `reset_pooled_connection` exists for.
    """
    cur.execute(
        "SELECT set_config('app.restricted_evidence', %s, false)",
        ("on" if allowed else "off",),
    )


def reset_pooled_connection(conn: Any) -> None:
    """Clear session state before a connection returns to the pool.

    `SET ROLE` and `set_config(..., false)` are SESSION-level, and
    psycopg's pool resets transactions, not sessions. Measured: after
    one scoped request the connection stayed `sap_app`, and the next
    borrower inherited a role and a company scope it never asked for.
    That is a cross-request authorization hazard in both directions - a
    stale narrow scope hides rows the next user may see, and a stale
    wide one shows rows they may not.

    `DISCARD ALL` is deliberately not used: it would also drop the
    `statement_timeout` the pool sets via connection options, silently
    removing a query guard.
    """
    with conn.cursor() as cur:
        cur.execute("RESET ROLE")
        # Cleared explicitly rather than left to expire: an unset
        # `app.company_codes` makes the RLS policy match nothing, which
        # fails closed.
        cur.execute("SELECT set_config('app.company_codes', '', false)")
        cur.execute("SELECT set_config('app.source_systems', '', false)")
        cur.execute("SELECT set_config('app.user_id', '', false)")
        # Closed on return, for the same reason the scope is cleared: a
        # connection that carried an open evidence gate to its next
        # borrower would show RESTRICTED source values to a request that
        # never asked for them and may not hold the grant.
        cur.execute("SELECT set_config('app.restricted_evidence', 'off', false)")
    conn.commit()


def configure_pooled_connection(conn: Any) -> None:
    """Prepare a freshly opened pooled connection.

    ⚠ SAP WRITES `24:00:00`, AND PYTHON CANNOT HOLD IT. PostgreSQL accepts
    `24:00:00` as a valid `time` (end of day), but `datetime.time` allows
    hours 0..23 only, so psycopg raises while CONVERTING a value the
    database stored perfectly well:

        psycopg.DataError: can't parse time '24:00:00':
        hour must be in 0..23, not 24

    served to the user as `500 GEN_500`. Measured on production
    2026-12-08 over all 277,296 COOIS rows: `outline_finish_time` holds it
    in **262,154** rows, `basic_finish_time` in **185,037** and
    `scheduled_finish_time` in **35,308**. That is SAP's ordinary
    end-of-day marker, not corruption - so the majority of a published
    dataset was unreadable through the application.

    The three fixes that alter the VALUE are all refused: coercing to
    `23:59:59` invents a business fact, mapping it to `00:00:00` moves the
    event to the wrong day, and NULLing it is silent field loss on a
    populated column. Instead `time` is loaded AS TEXT, so `24:00:00`
    reaches the UI exactly as SAP wrote it and every other time is
    unchanged.

    This is applied to `time` only. `timestamp`/`timestamptz` keep their
    native loaders: the archive's UTC-to-IST display rule (Q18) depends on
    them being real datetimes.
    """
    conn.adapters.register_loader("time", _TimeAsTextLoader)


class _TimeAsTextLoader(Loader):
    """Return a `time` column verbatim, never via `datetime.time`."""

    def load(self, data: Buffer) -> str:
        return bytes(data).decode()


def pool_kwargs(db: DatabaseSettings) -> dict[str, Any]:
    """Arguments for psycopg_pool.ConnectionPool.

    Transaction pooling via PgBouncer sits in front of this in production,
    so the application pool stays deliberately small.
    """
    return {
        "conninfo": db.dsn(reveal=True),
        "min_size": db.pool_min_size,
        "max_size": db.pool_max_size,
        "timeout": float(db.connect_timeout_s),
        "kwargs": {"options": f"-c statement_timeout={db.statement_timeout_ms}"},
        # Without this a scoped role and company scope outlive the
        # request that set them. See reset_pooled_connection.
        "reset": reset_pooled_connection,
        # Registers the `time` text loader; see its docstring.
        "configure": configure_pooled_connection,
    }


def role_is_read_only(role: DatabaseRole) -> bool:
    return role is DatabaseRole.REPORTING


@contextmanager
def scoped_session(pool: Any, scope: SessionScope) -> Iterator[Any]:
    """Yield a connection with the authorisation scope already applied."""
    with pool.connection() as conn:
        with conn.cursor() as cur:
            apply_session_scope(cur, scope)
        yield conn
