"""Scoped permission resolution: one row = (source, company, t_code, action).

WHY THIS EXISTS
---------------
`UserAccount` carries three INDEPENDENT tuples - `company_codes`,
`source_systems`, `t_codes` - and `authorize_company` / `authorize_tcode`
each check their own list. That is a Cartesian product: a user granted
{6400, 1885} x {FBL1N, ME2N} silently gets all four combinations, and the
owner's own example

    company 1885 + ME2N -> NO ACCESS
    company 1885 + FBL1N -> VIEW but not EXPORT

is **unrepresentable**. `authorize_export(user)` does not even take a scope
argument, so export is all-or-nothing across every company.

Migration `0023` added `sap_auth.group_scope_grant`, where one row is one
(source_system, company_code, t_code, action) tuple. This module is the
resolver that finally reads it. Until now the table existed and **no
application code touched it** - measured 2026-12-05: the only references
were in migration tests.

THE RULES, AND WHY EACH IS WHAT IT IS
-------------------------------------
* **Default deny.** An action is permitted only if some grant matches. No
  grant, no access - never "unset means allow".

* **`'*'` is an explicit sentinel, never NULL.** A nullable wildcard reads
  as "unset" and is trivially created by omission; a literal `'*'` has to
  be written deliberately. The columns are NOT NULL in the schema.

* **Overlapping groups UNION.** Two groups both assigned to a user grant
  the union of their actions. This is deterministic and order-independent,
  which an "most specific wins" rule is not: with grants from different
  groups there is no principled ordering, so any precedence rule would make
  the outcome depend on which group was written first.

* **A deactivated group grants nothing.** Deactivation is a revocation
  control; if an inactive group still granted access it would be a label.

* **Specificity does not create a deny.** There is no deny grant. A denial
  is the ABSENCE of a matching allow, so adding a narrow grant can never
  reduce access - it can only add. This keeps the model monotonic and means
  an administrator cannot accidentally lock someone out by adding a row.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

#: The explicit wildcard. Never `None` - see the module docstring.
WILDCARD = "*"


class Action(str, Enum):
    """Mirrors the `sap_auth.permission_action` enum, value for value.

    Kept in step with the database by a test that compares both sets, so a
    migration adding an action cannot silently leave the application unable
    to name it.
    """

    VIEW = "VIEW"
    EXECUTE_REPORT = "EXECUTE_REPORT"
    VIEW_TOTALS = "VIEW_TOTALS"
    EXPORT_EXCEL = "EXPORT_EXCEL"
    EXPORT_CSV = "EXPORT_CSV"
    EXPORT_BACKGROUND = "EXPORT_BACKGROUND"
    VIEW_ATTACHMENT = "VIEW_ATTACHMENT"
    DOWNLOAD_ATTACHMENT = "DOWNLOAD_ATTACHMENT"
    VIEW_RESTRICTED_PROVENANCE = "VIEW_RESTRICTED_PROVENANCE"
    MANAGE_IMPORT = "MANAGE_IMPORT"
    RESUME_IMPORT = "RESUME_IMPORT"
    REVIEW_RECONCILIATION = "REVIEW_RECONCILIATION"
    APPROVE_PUBLICATION = "APPROVE_PUBLICATION"
    MANAGE_USERS = "MANAGE_USERS"
    MANAGE_PERMISSIONS = "MANAGE_PERMISSIONS"
    VIEW_AUDIT_LOG = "VIEW_AUDIT_LOG"


#: Actions that are administrative rather than data-scoped. They are still
#: stored with a scope (usually all wildcards) so one table answers every
#: question, but a UI should not offer them per company/T-Code.
ADMINISTRATIVE_ACTIONS: frozenset[Action] = frozenset({
    Action.MANAGE_IMPORT,
    Action.RESUME_IMPORT,
    Action.REVIEW_RECONCILIATION,
    Action.APPROVE_PUBLICATION,
    Action.MANAGE_USERS,
    Action.MANAGE_PERMISSIONS,
    Action.VIEW_AUDIT_LOG,
})


@dataclass(frozen=True, slots=True)
class ScopeGrant:
    """One row of `sap_auth.group_scope_grant`."""

    source_system: str
    company_code: str
    t_code: str
    action: Action
    #: Which group conferred it. Carried so the UI can answer "why does
    #: this user have this?" - an effective-permission view that cannot
    #: name the origin forces an administrator to guess.
    group_name: str = ""

    def matches(self, source_system: str, company_code: str, t_code: str) -> bool:
        return (
            (self.source_system == WILDCARD or self.source_system == source_system)
            and (self.company_code == WILDCARD or self.company_code == company_code)
            and (self.t_code == WILDCARD or self.t_code == t_code)
        )


@dataclass(frozen=True, slots=True)
class EffectivePermissions:
    """What a user may actually do, resolved from every assigned group.

    Constructed from grants; never hand-assembled, so a caller cannot
    fabricate an entitlement by building this object directly from a role
    name.
    """

    grants: tuple[ScopeGrant, ...]

    def actions_for(
        self, source_system: str, company_code: str, t_code: str
    ) -> frozenset[Action]:
        """Every action permitted at this exact scope. Empty = no access."""
        return frozenset(
            g.action
            for g in self.grants
            if g.matches(source_system, company_code, t_code)
        )

    def allows(
        self,
        action: Action,
        *,
        source_system: str,
        company_code: str,
        t_code: str,
    ) -> bool:
        """Default-deny check for one action at one scope."""
        return action in self.actions_for(source_system, company_code, t_code)

    def origins(
        self,
        action: Action,
        *,
        source_system: str,
        company_code: str,
        t_code: str,
    ) -> tuple[str, ...]:
        """The group(s) that confer `action` here.

        Plural deliberately: overlapping groups union, so an action can
        have more than one origin, and revoking one group may not remove
        it. An administrator who cannot see that will revoke the wrong
        group and believe the job is done.
        """
        return tuple(
            sorted({
                g.group_name
                for g in self.grants
                if g.action is action
                and g.matches(source_system, company_code, t_code)
            })
        )

    def companies(self) -> tuple[str, ...]:
        """Distinct company codes named by any grant, wildcard included."""
        return tuple(sorted({g.company_code for g in self.grants}))

    def t_codes(self) -> tuple[str, ...]:
        return tuple(sorted({g.t_code for g in self.grants}))

    def has_any(self, action: Action) -> bool:
        """True if the action is granted at ANY scope.

        For administrative actions only. Using this for a data action
        would reintroduce exactly the Cartesian-product defect this module
        exists to remove, so callers are expected to pass a scope.
        """
        return any(g.action is action for g in self.grants)


EMPTY = EffectivePermissions(grants=())
"""No grants at all. The fail-closed default for an unknown user."""
