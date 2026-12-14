"""Fail-closed verification of the effective database identity (§2, §3).

THE DEFECT THIS EXISTS TO MAKE IMPOSSIBLE

Row-Level Security does not apply to a superuser, nor to any role
holding `rolbypassrls`. Measured 2026-12-05 on the real request path: a
user granted company 6400 only was served a company 1885 record, and
its per-currency totals included 777.00 INR it cannot access. The
policies were in place and the scope variables were set; only
`current_user` was wrong, and nothing checked `current_user`.

`SET ROLE sap_app` corrected that case. It is not sufficient on its own,
for three measured reasons:

1. `SET ROLE` succeeds only if the connecting login user is a MEMBER of
   the target role. Where it is not, the statement ERRORS - but a
   caller that swallowed the error would carry on as a superuser.
2. A role can be GRANTED `BYPASSRLS` later. The role name would not
   change, so a configuration check by name would still pass.
3. `SET ROLE` is reversible. `RESET ROLE` anywhere between the scope
   and the query restores the superuser, and the query still runs.

So this module asks PostgreSQL what the session can actually do, after
the role change and immediately before protected data is served. It
reads `current_user`, `rolsuper` and `rolbypassrls` from the live
session rather than from settings: §2 is explicit that verification must
not *"rely solely on configuration names."*

WHAT THE CHECK IS, AND WHAT IT IS NOT

It tests two privilege ATTRIBUTES - `rolsuper` and `rolbypassrls` -
because those are the only two that let a session read past a policy.
It does NOT test the role's name.

That distinction was established by measurement, not reasoning, after a
first version of this module got it wrong. A login user holding neither
attribute but merely INHERITING `sap_app` was fully protected - 99 rows,
**0** out-of-scope company-1885 rows, with no `SET ROLE` - while the
same query as `postgres` returned 100 rows including the 1885 one. A
name check would have refused that sound configuration, and would have
accepted a role still called `sap_app` after being granted BYPASSRLS.
Both failures point the same way: *"A standard enforced by name matching
is satisfied by the NAME, not the intent."*

WHY IT RAISES INSTEAD OF RETURNING FALSE

An unsafe connection must fail closed. A boolean invites a caller to
log it and continue, and the failure mode of continuing is silently
serving unauthorized records - which is precisely the defect. There is
no `force`, `allow_superuser` or `skip_check` parameter.

WHY PROVISIONING IS EXEMPTED BY SEPARATION, NOT BY A FLAG

Migrations, provisioning and the synthetic demonstration legitimately
need elevated rights. They do not call this function, because they do
not serve protected data. §3: *"keep that process separate from
ordinary application request handling."* Adding an escape hatch here
would put the two back on one path.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Final

from app.errors.taxonomy import AppError, Category

_LOG: Final = logging.getLogger(__name__)

__all__ = [
    "KNOWN_RUNTIME_ROLES",
    "EffectiveIdentity",
    "UnsafeConnectionError",
    "assert_connection_is_safe",
    "read_effective_identity",
]

#: Roles known to be intended for serving protected data.
#:
#: ADVISORY ONLY - it is NOT part of the safety decision. An earlier
#: version of this module refused any session whose `current_user` was
#: not in this set, and that was wrong, measured 2026-12-05:
#:
#:   A login user `lp_test_worker` (NOSUPERUSER, NOBYPASSRLS) that
#:   merely INHERITS `sap_app` saw 99 rows and **0** company-1885 rows
#:   with no `SET ROLE` at all - fully protected - while the same query
#:   as `postgres` returned 100 rows including the 1885 one.
#:
#: So RLS is enforced on the strength of the session's PRIVILEGE
#: ATTRIBUTES, not its name. A name check would have refused that
#: correctly-configured least-privilege connection while accepting a
#: role called `sap_app` that had since been granted BYPASSRLS.
#:
#: This is the exact error class the project already records: *"A
#: standard enforced by name matching is satisfied by the NAME, not the
#: intent."* The set is kept only to flag an unrecognised identity as a
#: configuration smell worth logging - never to authorise one.
KNOWN_RUNTIME_ROLES: Final[frozenset[str]] = frozenset(
    {"sap_app", "sap_reporting", "sap_worker"}
)

#: Reads BOTH identities, because they answer different questions.
#:
#:   current_user - who PostgreSQL evaluates RLS against RIGHT NOW
#:   session_user - who AUTHENTICATED, and who the session can always
#:                  return to with RESET ROLE
#:
#: Measured 2026-12-05 why both are needed: on a `postgres` connection
#: that had executed `SET ROLE sap_app`, `current_user` was `sap_app`,
#: RLS DID apply, and 0 out-of-scope rows were returned - so an
#: effective-identity check alone ACCEPTS it. One `RESET ROLE` later the
#: same session returned the company-1885 row. The escalation path is
#: the defect, not the momentary state.
_IDENTITY_SQL: Final[str] = """
SELECT current_user,
       session_user,
       eff.rolsuper,
       eff.rolbypassrls,
       (SELECT bool_or(g.rolbypassrls)
          FROM pg_auth_members m
          JOIN pg_roles g ON g.oid = m.roleid
         WHERE m.member = eff.oid),
       auth.rolsuper,
       auth.rolbypassrls
  FROM pg_roles eff
  JOIN pg_roles auth ON auth.rolname = session_user
 WHERE eff.rolname = current_user
"""


class UnsafeConnectionError(RuntimeError):
    """The effective database identity could bypass RLS."""


@dataclass(frozen=True)
class EffectiveIdentity:
    """What the session can actually do, read from PostgreSQL."""

    current_user: str
    session_user: str
    is_superuser: bool
    can_bypass_rls: bool
    #: True when a role this one is a member of holds BYPASSRLS.
    #:
    #: Checked because `rolbypassrls` is NOT inherited in the way table
    #: privileges are - PostgreSQL evaluates it on the CURRENT role
    #: only. So an inherited-bypass role is not an immediate RLS hole,
    #: but it IS an escalation path: the session can `SET ROLE` to that
    #: member role and then bypass. Recorded rather than ignored.
    inherits_bypass_rls: bool

    #: Attributes of the AUTHENTICATED role (`session_user`), which a
    #: `SET ROLE` does not change and `RESET ROLE` restores.
    #:
    #: §4: *"A runtime connection authenticated as a superuser must be
    #: rejected even if it subsequently executes SET ROLE sap_app."*
    #: Required, because the momentary effective identity is not the
    #: security boundary when the session can revert at will.
    authenticated_is_superuser: bool = False
    authenticated_can_bypass_rls: bool = False

    @property
    def is_safe(self) -> bool:
        """Can PostgreSQL enforce RLS against this session?

        Exactly two attributes decide it, because exactly two let a
        session read past a policy: `rolsuper` and `rolbypassrls`. The
        role NAME is deliberately not consulted - see
        `KNOWN_RUNTIME_ROLES` for the measurement that settled it.
        """
        return (
            not self.is_superuser
            and not self.can_bypass_rls
            # The authenticated role matters even when the effective
            # one is sound: RESET ROLE is always available to the
            # session, so a privileged login is a standing escalation
            # path rather than a past state.
            and not self.authenticated_is_superuser
            and not self.authenticated_can_bypass_rls
        )

    @property
    def is_recognised(self) -> bool:
        """Whether the identity is one the application expects.

        Not a safety property. A safe-but-unrecognised identity is
        served, and logged.
        """
        return self.current_user in KNOWN_RUNTIME_ROLES

    def describe(self) -> str:
        return (
            f"current_user={self.current_user!r} "
            f"session_user={self.session_user!r} "
            f"superuser={self.is_superuser} "
            f"bypassrls={self.can_bypass_rls} "
            f"inherits_bypassrls={self.inherits_bypass_rls} "
            f"authenticated_superuser={self.authenticated_is_superuser} "
            f"authenticated_bypassrls={self.authenticated_can_bypass_rls}"
        )

    def why_unsafe(self) -> tuple[str, ...]:
        """Every reason this identity is rejected, not just the first.

        An operator fixing one cause should not have to rerun to
        discover the next.
        """
        reasons: list[str] = []
        if self.is_superuser:
            reasons.append(
                f"{self.current_user!r} is a SUPERUSER, and RLS policies "
                f"do not apply to a superuser - every row would be "
                f"returned regardless of the company scope"
            )
        if self.can_bypass_rls:
            reasons.append(
                f"{self.current_user!r} holds BYPASSRLS, so RLS policies "
                f"are not enforced for it"
            )
        if self.authenticated_is_superuser:
            reasons.append(
                f"the connection AUTHENTICATED as {self.session_user!r}, "
                f"which is a SUPERUSER - a SET ROLE does not remove that, "
                f"and RESET ROLE restores it at any point in the session"
            )
        if self.authenticated_can_bypass_rls:
            reasons.append(
                f"the connection AUTHENTICATED as {self.session_user!r}, "
                f"which holds BYPASSRLS - RESET ROLE restores it"
            )
        return tuple(reasons)


def read_effective_identity(cur: Any) -> EffectiveIdentity:
    """Ask PostgreSQL what this session is, right now.

    Deliberately reads `current_user` rather than `session_user`: after
    `SET ROLE` they differ, and `current_user` is the one PostgreSQL
    evaluates RLS against.
    """
    cur.execute(_IDENTITY_SQL)
    row = cur.fetchone()
    if row is None:
        # current_user has no pg_roles row. This should be impossible;
        # treating it as safe would be the one interpretation that
        # could serve data.
        raise UnsafeConnectionError(
            "could not determine the effective database identity; "
            "refusing to serve protected data"
        )
    return EffectiveIdentity(
        current_user=str(row[0]),
        session_user=str(row[1]),
        is_superuser=bool(row[2]),
        can_bypass_rls=bool(row[3]),
        inherits_bypass_rls=bool(row[4]),
        authenticated_is_superuser=bool(row[5]),
        authenticated_can_bypass_rls=bool(row[6]),
    )


def assert_connection_is_safe(cur: Any) -> EffectiveIdentity:
    """Refuse to serve protected data on an unsafe connection.

    Called AFTER the role change and BEFORE any protected query. Raises
    `AppError(DATABASE_UNAVAILABLE)` so the client gets a generic
    failure - the reasons name roles and privilege attributes, which is
    operator-facing detail and must not reach a response body (§3:
    *"Do not expose database administrator credentials through
    application configuration, logs or frontend responses."*).

    The full reason is attached as `context`, which the error layer
    logs and redacts from the payload.
    """
    identity = read_effective_identity(cur)
    if identity.is_safe:
        if not identity.is_recognised:
            # Safe but unexpected. Served, because the attributes are
            # what enforce RLS - but recorded, because an identity the
            # application does not recognise is a configuration smell
            # and the operator should see it before it becomes one.
            _LOG.warning(
                "database identity is not a recognised runtime role",
                extra={
                    "effective_identity": identity.describe(),
                    "known_roles": sorted(KNOWN_RUNTIME_ROLES),
                },
            )
        return identity
    raise AppError(
        Category.DATABASE_UNAVAILABLE,
        detail=(
            "The service is not configured to serve this data safely."
        ),
        context={
            "reason": "unsafe_database_identity",
            # Role names, not credentials. Needed to diagnose, and the
            # error layer keeps context out of the response body.
            "effective_identity": identity.describe(),
            "causes": "; ".join(identity.why_unsafe()),
        },
    )
