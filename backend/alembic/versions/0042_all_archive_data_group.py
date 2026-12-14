"""Seed an `All Archive Data` group holding the full CONCRETE data scope.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-07

WHY
---
OWNER DECISION, 2026-12-07: *"admin create user, all user see all data no
permission module required"* — the administrator creates accounts, and
every account sees the whole archive. There is to be no per-company,
per-T-Code permission grid to fill in.

Confirmed with the owner before building: the method is **full scope per
user with row-level security left switched on**, NOT removing RLS. Every
FI table carries `relrowsecurity` AND `relforcerowsecurity` with live
policies (measured 2026-12-07), and those policies are the control that
caught a real cross-company leak — a company-1885 record and its
**777.00 INR** served to a user granted company 6400 only. Granting
everything keeps the control, the audit trail and the ability to narrow
one account later; removing RLS would discard all three and is not
reversible by configuration.

WHY A GROUP AND NOT A DEFAULT INSIDE `create_user`
--------------------------------------------------
Grants reach a user only as `user_account -> user_group_assignment ->
permission_group -> group_scope_grant` (`grant_store.effective_permissions`).
Special-casing `create_user` would write grant rows down a second path,
leaving two mechanisms that must agree about what "all data" means. One
group means:

  * existing accounts get the same access by being added to it;
  * narrowing one person later is removing them from one group, not
    unpicking rows nobody recorded a reason for;
  * `permission_change_log` still records every assignment, so "who gave
    this person access" remains answerable.

⚠ THE SCOPE IS CONCRETE, NOT `'*'`, AND THAT IS NOT A STYLE CHOICE.
`'*'` is an APPLICATION sentinel. The RLS policy compares
`company_code = ANY(string_to_array(current_setting('app.company_codes'), ','))`,
so a literal `*` matches a company genuinely NAMED `*` and nothing else.
`app/auth/authorization.py::_concrete` therefore resolves a wildcard to
the codes the user actually holds and **refuses a caller holding nothing
but `'*'`** — measured 2026-12-06, a wildcard-granted administrator took
`ScopeError: invalid company code: '*'`, surfaced as a retryable
`GEN_500`. Its docstring states the rule this migration obeys:

    expanding `'*'` to every company in the catalogue would hand a
    wildcard-granted administrator the whole archive through a session
    variable, which is exactly the over-broadening §9 removed.

So a `(*, *, *)` data grant would confer NOTHING. The rows below name
every catalogued `(source, company, t_code)` triple explicitly. The
over-broadening §9 removed was *silent* widening of a narrow grant; this
is a widening the owner asked for, recorded in a migration, visible in
the group's own grant list, and revocable by removing a membership.

WHAT THIS DOES
--------------
Creates `All Archive Data` (`is_system = false`) granting the **eight
data actions** — VIEW, EXECUTE_REPORT, VIEW_TOTALS, EXPORT_EXCEL,
EXPORT_CSV, EXPORT_BACKGROUND, VIEW_ATTACHMENT, DOWNLOAD_ATTACHMENT —
over every catalogued pair:

    SAP-ECC   x {1885: FBL1N, FBL3N, FBL5N, KSB1}
              x {6400: FBL1N, KE5Z, CJI3, MB51, ME2N}
    SYNTH-DEV x {6400: FBL1N}          (the development fixture)

9 real pairs + 1 fixture pair = 10 triples x 8 actions = **80 rows**.

`is_system = false` deliberately. A system group's definition is
protected from edits (`grant_store.update_group` refuses), and this one
must stay editable: when a new T-Code is onboarded its pair has to be
added here, and T-Code onboarding is additive by project rule. Marking it
system would make the owner's own instruction unmaintainable through the
application.

NO ADMINISTRATIVE ACTION IS GRANTED HERE. `MANAGE_USERS`,
`MANAGE_PERMISSIONS`, `APPROVE_PUBLICATION`, `VIEW_AUDIT_LOG`,
`MANAGE_IMPORT`, `RESUME_IMPORT` and `REVIEW_RECONCILIATION` are
administrative and scope-free; they stay with `Super Administrator` and
`Data Administrator`. "All users see all DATA" is not "all users
administer the archive", and `VIEW_RESTRICTED_PROVENANCE` — raw source
bytes — is held by nobody, not even an administrator, which this
migration does not change.

⚠ NO EXISTING USER IS ADDED TO THIS GROUP BY THIS MIGRATION. Seeding a
definition is a schema concern; changing who can see what is an
administrative act that belongs in the audit log with an actor and a
reason. `scripts/provision_all_data_access.py` does that, so the
assignment is attributable.

Reversibility: FULL. The downgrade deletes this group's grants, its
memberships and the group row, by name, touching nothing else. No other
group, user or grant is read or written.

Large-table impact: NEGLIGIBLE. 80 rows into `sap_auth.group_scope_grant`
and one into `sap_auth.permission_group`. These are configuration tables
read once per request and never in a report's hot path; no index is
rebuilt and no type changed.
"""
from __future__ import annotations

from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None

GROUP_NAME = "All Archive Data"

#: The eight DATA actions. Administrative actions are deliberately absent
#: - see the docstring. Listed literally rather than imported from
#: `app.auth.grants` because a migration must keep describing the rows it
#: wrote even if the enum later changes.
_DATA_ACTIONS = (
    "VIEW",
    "EXECUTE_REPORT",
    "VIEW_TOTALS",
    "EXPORT_EXCEL",
    "EXPORT_CSV",
    "EXPORT_BACKGROUND",
    "VIEW_ATTACHMENT",
    "DOWNLOAD_ATTACHMENT",
)

#: Every catalogued (source_system, company_code, t_code) triple, named
#: explicitly. Taken from `app/contract/catalogue.py` as measured
#: 2026-12-07: 2 companies, 8 T-Codes, 10 entries. `SYNTH-DEV` covers the
#: development fixture, whose rows carry that source system - granting
#: only `SAP-ECC` would make the fixture invisible under working RLS,
#: which is a defect this project has already measured once.
_TRIPLES = (
    ("SAP-ECC", "1885", "FBL1N"),
    ("SAP-ECC", "1885", "FBL3N"),
    ("SAP-ECC", "1885", "FBL5N"),
    ("SAP-ECC", "1885", "KSB1"),
    ("SAP-ECC", "6400", "FBL1N"),
    ("SAP-ECC", "6400", "KE5Z"),
    ("SAP-ECC", "6400", "CJI3"),
    ("SAP-ECC", "6400", "MB51"),
    ("SAP-ECC", "6400", "ME2N"),
    ("SYNTH-DEV", "6400", "FBL1N"),
)

_INSERT_GROUP = """
    INSERT INTO sap_auth.permission_group (name, description, is_system, is_active)
    VALUES (
        'All Archive Data',
        'Read access to every catalogued dataset. Owner decision '
        '2026-12-07: every user sees all archived data, so no per-company '
        'or per-T-Code permission has to be assigned. Data actions only - '
        'confers no administrative permission. Add a newly onboarded '
        'T-Code''s pair here.',
        false,
        true
    )
    ON CONFLICT (name) DO NOTHING
"""

_DELETE_GRANTS = """
    DELETE FROM sap_auth.group_scope_grant
     WHERE group_id = (SELECT group_id FROM sap_auth.permission_group
                        WHERE name = 'All Archive Data')
"""

_DELETE_MEMBERS = """
    DELETE FROM sap_auth.user_group_assignment
     WHERE group_id = (SELECT group_id FROM sap_auth.permission_group
                        WHERE name = 'All Archive Data')
"""

_DELETE_GROUP = """
    DELETE FROM sap_auth.permission_group WHERE name = 'All Archive Data'
"""


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(_INSERT_GROUP)
    group_id = bind.exec_driver_sql(
        "SELECT group_id FROM sap_auth.permission_group "
        "WHERE name = 'All Archive Data'"
    ).scalar_one()

    # Idempotent: re-running re-asserts the same rows. `ON CONFLICT DO
    # NOTHING` rather than a prior DELETE, so a re-run cannot briefly
    # leave a member of this group with no access at all.
    for source, company, t_code in _TRIPLES:
        for action in _DATA_ACTIONS:
            bind.exec_driver_sql(
                """
                INSERT INTO sap_auth.group_scope_grant
                    (group_id, source_system, company_code, t_code, action)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (group_id, source, company, t_code, action),
            )

    written = bind.exec_driver_sql(
        "SELECT count(*) FROM sap_auth.group_scope_grant WHERE group_id = %s",
        (group_id,),
    ).scalar_one()
    expected = len(_TRIPLES) * len(_DATA_ACTIONS)
    if written != expected:
        raise RuntimeError(
            f"{GROUP_NAME} holds {written} grants, expected {expected}. "
            "Refusing to leave a partially granted group: a group that "
            "covers some datasets and not others is exactly the "
            "half-access state this migration exists to remove."
        )


def downgrade() -> None:
    bind = op.get_bind()
    # Memberships first: the assignment table references the group.
    bind.exec_driver_sql(_DELETE_GRANTS)
    bind.exec_driver_sql(_DELETE_MEMBERS)
    bind.exec_driver_sql(_DELETE_GROUP)
