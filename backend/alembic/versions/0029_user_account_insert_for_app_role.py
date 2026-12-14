"""Let the application create user accounts (owner section 6).

Revision ID: 0029
Revises: 0028

Reversibility: FULLY REVERSIBLE. The downgrade revokes exactly the one
privilege the upgrade grants, so the role returns to its previous
SELECT, UPDATE state. No data is touched in either direction.

Large-table impact: NONE. A GRANT is a catalogue-only change.

WHY
---
Measured 2026-12-06. `sap_app` held `SELECT, UPDATE` on
`sap_auth.user_account` and NOT `INSERT`:

    user_account   sap_app   SELECT,UPDATE

So every administrative control that UPDATES an existing row worked -
activation, deactivation, unlock, profile edit, password reset - and the
one that INSERTS a new row failed:

    psycopg.errors.InsufficientPrivilege:
        permission denied for table user_account

Owner section 6 requires user CREATION in the administration surface, so
the application role needs INSERT. This is the narrowest change that
permits it.

WHY NOT DELETE, AND WHY THAT IS NOT AN OVERSIGHT
------------------------------------------------
`DELETE` is deliberately still withheld, and the upgrade does not grant
it. Owner section 6: *"Do not hard-delete historical user identities."*
A retrieval the archive served is attributable to the identity that
asked for it, and an identity that can be erased makes that attribution
a fiction - an audit row naming a deleted `user_id` is an audit row that
cannot be read.

So deactivation (`is_active = false`, with `deactivated_at` and
`deactivated_by` stamped) is the only retirement path, and it is an
UPDATE the role already had. The absence of DELETE is a control, not a
gap: PostgreSQL refuses the operation even if application code one day
asks for it.

WHY THE OTHER GRANTS ARE LEFT ALONE
-----------------------------------
`user_group_assignment` already carries `DELETE, INSERT, SELECT`, which
is what group assignment needs - and a membership genuinely is removable,
unlike an identity. `user_role_grant`, `user_company_grant`,
`user_source_grant` and `user_tcode_grant` stay SELECT-only: those are
the pre-0023 flat grant tables, measured to hold 0 rows, and the scoped
model in `group_scope_grant` is what the application writes.
"""
from __future__ import annotations

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

#: Named explicitly rather than looped over a pattern. The project's own
#: measured lesson: a cluster-wide statement driven by `LIKE 'sap\\_%'`
#: matched `sap_app_local -> sap_app` and REVOKEd the runtime logins'
#: memberships cluster-wide, and the symptom surfaced as an application
#: defect. A grant statement names its role.
_ROLE = "sap_app"


def upgrade() -> None:
    op.execute(f"GRANT INSERT ON sap_auth.user_account TO {_ROLE}")


def downgrade() -> None:
    # Exactly the privilege the upgrade granted. NOT a blanket
    # `REVOKE ALL`, which would also strip the SELECT and UPDATE this
    # revision never touched and leave the application unable to
    # authenticate anyone.
    op.execute(f"REVOKE INSERT ON sap_auth.user_account FROM {_ROLE}")
