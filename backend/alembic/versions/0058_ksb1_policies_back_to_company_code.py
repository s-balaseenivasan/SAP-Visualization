"""Return the cost-center line-item policies to `company_code` only, so Q3 can stand alone.

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-08

OWNER DECISION, 2026-12-08 ("keep 0056, split Q3", holds item QG-6)
---------------------------------------------------------------------
Q3 was approved as "a security change, built and mutation-tested in ITS OWN revision", but
`0056` bundled it with CJI3's columns. `0056` is applied and is therefore immutable, so the
split is done forward: this revision puts back the two policies exactly as they were before
`0056` (`company_code = ANY(scope)`), and `0059` re-introduces the selection-company
visibility on its own. After both, Q3 is owned by `0059` alone and can be reverted alone
(`downgrade 0058`, catalog-only) without touching the columns, whose own downgrade scans the
39 GB heap under ACCESS EXCLUSIVE.

WHY THIS INTERMEDIATE STATE IS NEUTRAL
--------------------------------------
Measured before applying: **0 of 47,084,405** rows carry a `selection_company_code`, and CHECK
`cji3_scope_columns` (0056) makes it non-NULL only for CJI3, of which there are 0 rows. So
`coalesce(selection_company_code, company_code)` equals `company_code` on every existing row and
the policy swap changes no row's visibility in either direction. The upgrade REFUSES if any CJI3
row exists, because then this revision would withdraw visibility the owner granted.

The CHECK stays. It keeps `selection_company_code` meaningful (CJI3 only, 4-character code)
whatever the policy, and becomes load-bearing as a security control again under `0059`.

Reversibility: REVERSIBLE. `downgrade` restores the `0056` selection-company policies.

Large-table impact: none. Both statements are catalog-only policy DDL (brief ACCESS EXCLUSIVE,
no scan); the CJI3 existence probe is an index-free `EXISTS` that stops at the first row, and
on the current table (no CJI3) it reads the heap once. Measured on `historical_data` before
applying: see the QG-6 row of `docs/reports/overnight-holds-2026-12-07.md`.
"""
from __future__ import annotations

from alembic import op

revision = "0058"
down_revision = "0057"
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
        has = "selection_company_code" in expr
        if has != selection or "company_code" not in expr or "source_system" not in expr:
            raise RuntimeError(f"{name} has the wrong company predicate: {expr}")


def upgrade() -> None:
    bind = op.get_bind()
    cji3 = bind.exec_driver_sql(
        f"SELECT EXISTS (SELECT 1 FROM {_TABLE} WHERE t_code = 'CJI3')").scalar_one()
    if cji3:
        raise RuntimeError(
            f"{_TABLE} holds CJI3 rows; returning to company_code-only visibility would withdraw "
            "what owner decision Q3 granted. This split is only neutral before the CJI3 load."
        )
    for stmt in _policies("company_code"):
        bind.exec_driver_sql(stmt)
    _assert_policies(bind, selection=False)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in _policies("coalesce(selection_company_code, company_code)"):
        bind.exec_driver_sql(stmt)
    _assert_policies(bind, selection=True)
