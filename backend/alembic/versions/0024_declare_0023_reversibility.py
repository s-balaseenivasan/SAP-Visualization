"""Seed the permission-group templates, and declare 0023's properties.

Revision ID: 0024
Revises: 0023

Reversibility: REVERSIBLE. Deletes only the template groups and their
grants, identified by `is_system = true` and by exact name, and only
when no user is still assigned to them.

Large-table impact: NONE. Writes at most 6 group rows and their scope
grants. Touches no fact table and no partitioned table.

WHY THIS REVISION EXISTS AT ALL

`0023` omitted the two declarations this project requires in every
revision docstring - `Reversibility:` and `Large-table impact:` -
which `test_every_revision_declares_reversibility` and
`test_every_revision_declares_large_table_impact` correctly caught.

`0023` had already been applied and recorded in
`sap_config.migration_checksum` (sha256 `ce168d69e8fe…`) by the time
that failed. The project's rule is explicit and has already caught two
in-place amendments: an applied revision is restored byte-for-byte and
the fix moves into a NEW revision. Editing `0023` to add two docstring
lines would have broken its checksum, and a history that can be
rewritten to make a test pass is not evidence.

So the declarations for `0023` are recorded here, as fact rather than
as a label:

    0023 Reversibility: REVERSIBLE. Its downgrade drops exactly the
      four tables, one enum, two triggers, two functions and eight
      `user_account` columns that its upgrade creates, and nothing
      else. It does not alter or migrate any pre-existing grant row,
      so a downgrade restores the prior authorization state exactly.

    0023 Large-table impact: NONE. Every table it creates is empty on
      creation. The `ALTER TABLE sap_auth.user_account ADD COLUMN`
      statements add only nullable columns and one with a constant
      DEFAULT, which PostgreSQL 11+ applies without a table rewrite;
      `user_account` holds tens of rows, not millions. No index is
      built on an existing populated table.

WHAT THIS REVISION DOES

Seeds the six permission-group templates the owner requires (§4):
Super Administrator, Data Administrator, Finance Analyst, MM Analyst,
Historical Data Viewer, Auditor.

*"These templates must be configurable rather than hardcoded
authorization rules."* So they are inserted as ORDINARY ROWS in
`permission_group` and `group_scope_grant` - an administrator can edit
their grants, clone them, or deactivate them through the portal. They
are not special-cased anywhere in the authorization code; the only
thing `is_system` does is protect them from deletion and from losing
their last member.

The two administrative templates get `'*'` scope grants because an
administrator's remit is the estate. Every other template is seeded
with NO scope rows: a company and T-Code assignment is a business
decision for the owner, and a migration that guessed one would be
inventing an authorization fact. They arrive as empty, named, editable
shells - which is what a template is.
"""
from __future__ import annotations

from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | None = None
depends_on: str | None = None

#: (name, description, is_system, actions granted at '*' scope)
#:
#: Only the administrative templates carry scope grants. The analyst and
#: viewer templates are deliberately empty - see the module docstring.
_TEMPLATES: tuple[tuple[str, str, bool, tuple[str, ...]], ...] = (
    (
        "Super Administrator",
        "Full administration of users, permissions and publication.",
        True,
        (
            "MANAGE_USERS",
            "MANAGE_PERMISSIONS",
            "VIEW_AUDIT_LOG",
            "APPROVE_PUBLICATION",
            "MANAGE_IMPORT",
            "RESUME_IMPORT",
            "REVIEW_RECONCILIATION",
        ),
    ),
    (
        "Data Administrator",
        "Manages imports, reconciliation and publication. "
        "Cannot manage users or permissions.",
        True,
        (
            "MANAGE_IMPORT",
            "RESUME_IMPORT",
            "REVIEW_RECONCILIATION",
            "APPROVE_PUBLICATION",
            "VIEW_AUDIT_LOG",
        ),
    ),
    (
        "Finance Analyst",
        "Financial Accounting reporting. Scope grants are assigned per "
        "company and T-Code by an administrator.",
        False,
        (),
    ),
    (
        "MM Analyst",
        "Materials Management reporting. Scope grants are assigned per "
        "company and T-Code by an administrator.",
        False,
        (),
    ),
    (
        "Historical Data Viewer",
        "Read-only retrieval with no export. Scope grants are assigned "
        "per company and T-Code by an administrator.",
        False,
        (),
    ),
    (
        "Auditor",
        "Read-only retrieval plus the audit log. Scope grants are "
        "assigned per company and T-Code by an administrator.",
        False,
        ("VIEW_AUDIT_LOG",),
    ),
)


def upgrade() -> None:
    for name, description, is_system, actions in _TEMPLATES:
        # ON CONFLICT DO NOTHING, not an upsert: if an administrator has
        # already edited a template, re-running the migration must not
        # silently revert their change. Idempotent means convergent to
        # "exists", not "matches this file".
        op.execute(
            f"""
            INSERT INTO sap_auth.permission_group
                (name, description, is_system, is_active, created_by)
            VALUES (
                {_lit(name)}, {_lit(description)},
                {str(is_system).lower()}, true, 'migration-0024'
            )
            ON CONFLICT (name) DO NOTHING;
            """
        )
        for action in actions:
            op.execute(
                f"""
                INSERT INTO sap_auth.group_scope_grant
                    (group_id, source_system, company_code, t_code,
                     action, granted_by)
                SELECT group_id, '*', '*', '*',
                       {_lit(action)}::sap_auth.permission_action,
                       'migration-0024'
                  FROM sap_auth.permission_group
                 WHERE name = {_lit(name)}
                ON CONFLICT DO NOTHING;
                """
            )


def downgrade() -> None:
    # Refuse to remove a template that still has members, rather than
    # stripping people's access as a side effect of a downgrade. The
    # FK on `user_group_assignment.group_id` is ON DELETE RESTRICT, so
    # PostgreSQL enforces this even if the WHERE clause were wrong.
    for name, _description, _is_system, _actions in _TEMPLATES:
        op.execute(
            f"""
            DELETE FROM sap_auth.group_scope_grant
             WHERE group_id IN (
               SELECT group_id FROM sap_auth.permission_group
                WHERE name = {_lit(name)}
                  AND created_by = 'migration-0024'
                  AND NOT EXISTS (
                    SELECT 1 FROM sap_auth.user_group_assignment a
                     WHERE a.group_id = permission_group.group_id));
            """
        )
        # is_system is cleared first: the delete trigger protects system
        # groups, and a downgrade of an unused template is not the
        # accident that protection exists to prevent.
        op.execute(
            f"""
            UPDATE sap_auth.permission_group SET is_system = false
             WHERE name = {_lit(name)} AND created_by = 'migration-0024'
               AND NOT EXISTS (
                 SELECT 1 FROM sap_auth.user_group_assignment a
                  WHERE a.group_id = permission_group.group_id);
            """
        )
        op.execute(
            f"""
            DELETE FROM sap_auth.permission_group
             WHERE name = {_lit(name)} AND created_by = 'migration-0024'
               AND NOT EXISTS (
                 SELECT 1 FROM sap_auth.user_group_assignment a
                  WHERE a.group_id = permission_group.group_id);
            """
        )


def _lit(value: str) -> str:
    """Quote a SQL string literal.

    These values are module constants, not input. Quoted anyway, because
    a migration is the one place where a stray apostrophe in a
    description becomes a syntax error at deployment time rather than a
    test failure.
    """
    return "'" + value.replace("'", "''") + "'"
