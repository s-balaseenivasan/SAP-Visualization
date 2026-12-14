"""Q3: a CJI3 row is visible to the company of the PROJECT it was selected by.

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-08

OWNER DECISION Q3, 2026-12-08 ("all a prove"; split into this revision by "keep 0056, split Q3")
--------------------------------------------------------------------------------------------
6400 users SHOULD see the line items of other company codes posted to 6400 projects (measured
in the package: T834 5,195 rows, 1885 15 rows; 8 further rows show company `0` and are a
TAB-shift artefact, holds item CJI3-5). CJI3 selects by project, so a CJI3 row's visibility
follows `selection_company_code`, not the row's own `company_code`.

THE SECURITY CHANGE, STATED EXACTLY
-----------------------------------
Both policies on `controlling.cost_center_line_item` change from `company_code = ANY(scope)` to
`coalesce(selection_company_code, company_code) = ANY(scope)`. CHECK `cji3_scope_columns`
(0056, commented a SECURITY CONTROL by 0057) makes `selection_company_code` NOT NULL for CJI3
rows and NULL for every other T-Code, so for every non-CJI3 row the predicate is EXACTLY the old
one: KSB1's visibility does not change, and no other T-Code can widen its own scope by writing a
selection company. ⚠ Accepted consequence: a user granted only 1885 does NOT see the 1885 line
items posted to 6400 projects; they belong to the 6400 project's list.

The upgrade refuses unless that CHECK exists and is validated, because this policy is only safe
with it.

Proven by `tests/integration/test_cji3_selection_scope_db.py` (7 tests, rolled back).

Reversibility: REVERSIBLE, catalog-only. `downgrade` returns to `company_code` (0058's state);
once CJI3 rows exist that WITHDRAWS the visibility Q3 granted (it never widens anything), so it
is a business decision, not a safety one.

Large-table impact: none. Policy DDL only (brief ACCESS EXCLUSIVE, no scan).
"""
from __future__ import annotations

from alembic import op

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None

_TABLE = "controlling.cost_center_line_item"
_SCOPE = "string_to_array(current_setting('app.company_codes', true), ',')"
_SOURCE = "source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))"


def _policies(company_expr: str) -> tuple[str, ...]:
    return (
        f"DROP POLICY ksb1_company_scope ON {_TABLE}",
        f"DROP POLICY ksb1_insert_scope ON {_TABLE}",
        f"CREATE POLICY ksb1_company_scope ON {_TABLE} FOR SELECT"
        f" USING ({company_expr} = ANY ({_SCOPE}) AND {_SOURCE})",
        f"CREATE POLICY ksb1_insert_scope ON {_TABLE} FOR INSERT"
        f" WITH CHECK ({company_expr} = ANY ({_SCOPE}) AND {_SOURCE})",
    )


def _assert_policies(bind, *, selection: bool) -> None:
    rls = bind.exec_driver_sql(
        f"SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = '{_TABLE}'::regclass"
    ).one()
    if not (rls[0] and rls[1]):
        raise RuntimeError(f"{_TABLE} is not RLS-enabled and forced")
    quals = bind.exec_driver_sql(
        "SELECT polname, coalesce(pg_get_expr(polqual, polrelid), '') || "
        "       coalesce(pg_get_expr(polwithcheck, polrelid), '') "
        f" FROM pg_policy WHERE polrelid = '{_TABLE}'::regclass ORDER BY polname"
    ).fetchall()
    if [q[0] for q in quals] != ["ksb1_company_scope", "ksb1_insert_scope"]:
        raise RuntimeError(f"unexpected policies: {[q[0] for q in quals]}")
    for name, expr in quals:
        has = "COALESCE(selection_company_code, company_code)" in expr
        if has != selection or "source_system" not in expr:
            raise RuntimeError(f"{name} has the wrong company predicate: {expr}")


def upgrade() -> None:
    bind = op.get_bind()
    check = bind.exec_driver_sql(
        "SELECT convalidated FROM pg_constraint "
        f" WHERE conrelid = '{_TABLE}'::regclass AND conname = 'cji3_scope_columns'"
    ).scalar_one_or_none()
    if not check:
        raise RuntimeError(
            "CHECK cji3_scope_columns is missing or not validated; without it any T-Code could "
            "write a selection company and widen its own visibility"
        )
    for stmt in _policies("coalesce(selection_company_code, company_code)"):
        bind.exec_driver_sql(stmt)
    _assert_policies(bind, selection=True)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in _policies("company_code"):
        bind.exec_driver_sql(stmt)
    _assert_policies(bind, selection=False)
