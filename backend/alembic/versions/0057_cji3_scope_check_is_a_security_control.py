"""Declare `cji3_scope_columns` a SECURITY control, on the constraint itself.

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-08

Migration 0056 made RLS on `controlling.cost_center_line_item` scope on
`coalesce(selection_company_code, company_code)`. A row whose `selection_company_code` is set
becomes visible to the SELECTION company and NOT to its own `company_code`. What keeps KSB1's
visibility exactly as before is the CHECK `cji3_scope_columns`: `selection_company_code` is NULL
for every non-CJI3 row. So that CHECK is a security control, not a domain rule. If it is
dropped, or re-added NOT VALID and left unvalidated, rows can silently change which company
sees them. Raised by a peer review on 2026-12-08. Stated here and in the database, where the
next reader will meet it. 0056 is already applied and checksummed, so its file is not edited.

Reversibility: REVERSIBLE; `downgrade` restores the constraint's comment to none.

Large-table impact: NONE; COMMENT ON CONSTRAINT is catalog-only.
"""
from __future__ import annotations

from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None

_COMMENT = (
    "COMMENT ON CONSTRAINT cji3_scope_columns ON controlling.cost_center_line_item IS "
    "'SECURITY CONTROL, not a domain rule. RLS scopes this table on "
    "coalesce(selection_company_code, company_code) (migration 0056, owner decision Q3). This "
    "CHECK keeps selection_company_code NULL for every non-CJI3 row, which is what keeps KSB1 "
    "visibility on company_code. Never drop it or leave it NOT VALID. "
    "Tests: tests/integration/test_cji3_selection_scope_db.py.'"
)


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(_COMMENT)
    got = bind.exec_driver_sql(
        "SELECT obj_description(oid, 'pg_constraint') FROM pg_constraint "
        " WHERE conname = 'cji3_scope_columns' "
        "   AND conrelid = 'controlling.cost_center_line_item'::regclass AND convalidated"
    ).scalar_one()
    if not got or not got.startswith("SECURITY CONTROL"):
        raise RuntimeError("cji3_scope_columns is missing, unvalidated or uncommented")


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "COMMENT ON CONSTRAINT cji3_scope_columns ON controlling.cost_center_line_item IS NULL")
