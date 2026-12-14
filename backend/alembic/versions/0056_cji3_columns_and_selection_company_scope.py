"""CJI3 columns on controlling.cost_center_line_item, and selection-company visibility (Q3).

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-08

OWNER DECISIONS, 2026-12-08 ("all a prove", holds items CJI3-3 and CJI3-1/Q3)
------------------------------------------------------------------------------
* CJI3-3: CJI3 (RKPEP003) and KSB1 (RKAEP000) are both CO line-item lists over COEP, so CJI3
  reuses KSB1's approved names AND table. Measured over all 8,836,073 CJI3 package rows: 103 of
  CJI3's 111 SAP fields already exist here under the IDENTICAL English name. This revision adds
  the 8 that do not: AUFNR `order_number`, POSID `wbs_element_code`, PSPID
  `project_definition_code`, PRTPO `partner_wbs_element_code`, PRTLS
  `partner_activity_type_code`, USR00 `wbs_user_field_1`, CNAME `employee_full_name`, PRTPS
  `partner_project_definition`. Plus two lineage columns: `selection_company_code` (the company
  of the PROJECT the list was selected by) and `original_source_unit` (the package's
  `source_unit`, the raw SAP list file a row came from).
* Q3: 6400 users SHOULD see the line items of other company codes posted to 6400 projects
  (T834 5,195 rows and 1885 15 rows, measured). CJI3 selects by project, so a CJI3 row's
  visibility follows `selection_company_code`, not the row's own `company_code`.

THE SECURITY CHANGE, STATED EXACTLY
-----------------------------------
Both policies change from `company_code = ANY(scope)` to
`coalesce(selection_company_code, company_code) = ANY(scope)`. The new CHECK
`cji3_scope_columns` makes `selection_company_code` NOT NULL for CJI3 rows and NULL for every
other T-Code, so for every row that is not CJI3 the predicate is EXACTLY the old one. KSB1's
visibility does not change, and a future T-Code cannot widen its own scope by writing a
selection company, because the CHECK refuses it.
⚠ The consequence the owner accepted: a user granted only 1885 does NOT see the 15 company-1885
line items posted to 6400 projects. They belong to the 6400 project's list.

`controlling_area_code` (KOKRS) is NOT NULL for KSB1, but CJI3's delivered layout has no
KOKRS. The NOT NULL becomes part of the same CHECK (`t_code = 'CJI3' OR controlling_area_code
IS NOT NULL`), so the requirement is unchanged for KSB1 and every future T-Code, and no
controlling area is ever fabricated for CJI3.

Reversibility: REVERSIBLE while no CJI3 row exists. `downgrade` refuses if any row has
`t_code = 'CJI3'`. Otherwise it restores both original policies and the NOT NULL, and drops the
CHECK and the ten columns.

Large-table impact: the table holds 47,046,870 KSB1 rows (39 GB heap) in `historical_data`. The
ten ADD COLUMNs are catalog-only (nullable, no default) and DROP NOT NULL is catalog-only.
The CHECK is added NOT VALID (brief ACCESS EXCLUSIVE, no scan) and then VALIDATEd in ONE pass,
under SHARE UPDATE EXCLUSIVE, which does not block reads or inserts. Both conditions sit in
one constraint so the 39 GB heap is scanned once, not twice. The policy swap is catalog-only.
"""
from __future__ import annotations

from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None

_TABLE = "controlling.cost_center_line_item"

#: name -> type. SAP field in the comment of each (measured widths over 8,836,073 rows:
#: AUFNR 31, POSID 24, PSPID 16, PRTPO 24, PRTLS 5, USR00 6, CNAME 31, PRTPS 10).
_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("order_number", "text", "AUFNR"),
    ("wbs_element_code", "text", "POSID"),
    ("project_definition_code", "text", "PSPID"),
    ("partner_wbs_element_code", "text", "PRTPO"),
    ("partner_activity_type_code", "text", "PRTLS"),
    ("wbs_user_field_1", "text", "USR00"),
    ("employee_full_name", "text", "CNAME"),
    ("partner_project_definition", "text", "PRTPS"),
    ("selection_company_code", "varchar(4)", "-"),
    ("original_source_unit", "varchar(64)", "-"),
)

_SCOPE = "string_to_array(current_setting('app.company_codes', true), ',')"
_SOURCE = "source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))"


def _policies(company_expr: str) -> tuple[str, str]:
    return (
        f"""
        CREATE POLICY ksb1_company_scope ON {_TABLE} FOR SELECT
         USING ({company_expr} = ANY ({_SCOPE}) AND {_SOURCE})
        """,
        f"""
        CREATE POLICY ksb1_insert_scope ON {_TABLE} FOR INSERT
         WITH CHECK ({company_expr} = ANY ({_SCOPE}) AND {_SOURCE})
        """,
    )


_SELECTION = "coalesce(selection_company_code, company_code)"

_CHECK = f"""
ALTER TABLE {_TABLE} ADD CONSTRAINT cji3_scope_columns CHECK (
    ((t_code = 'CJI3') = (selection_company_code IS NOT NULL))
    AND (t_code = 'CJI3' OR controlling_area_code IS NOT NULL)
    AND (selection_company_code IS NULL OR selection_company_code ~ '^[A-Z0-9]{{4}}$')
) NOT VALID
"""

_COMMENTS = (
    f"COMMENT ON COLUMN {_TABLE}.selection_company_code IS "
    "'CJI3 only: company of the PROJECT the SAP list was selected by. RLS visibility follows "
    "it (owner decision Q3, 2026-12-08); NULL for every other T-Code (CHECK cji3_scope_columns).'",
    f"COMMENT ON COLUMN {_TABLE}.original_source_unit IS "
    "'CJI3 only: the raw SAP list unit (file group and period) the row was delivered in. Lineage.'",
)


def upgrade() -> None:
    bind = op.get_bind()
    for name, typ, _sap in _COLUMNS:
        bind.exec_driver_sql(f"ALTER TABLE {_TABLE} ADD COLUMN {name} {typ}")
    bind.exec_driver_sql(f"ALTER TABLE {_TABLE} ALTER COLUMN controlling_area_code DROP NOT NULL")
    bind.exec_driver_sql(_CHECK)
    bind.exec_driver_sql(f"ALTER TABLE {_TABLE} VALIDATE CONSTRAINT cji3_scope_columns")
    bind.exec_driver_sql(f"DROP POLICY ksb1_company_scope ON {_TABLE}")
    bind.exec_driver_sql(f"DROP POLICY ksb1_insert_scope ON {_TABLE}")
    for stmt in _policies(_SELECTION):
        bind.exec_driver_sql(stmt)
    for stmt in _COMMENTS:
        bind.exec_driver_sql(stmt)

    # Verify the controls are IN FORCE, not merely declared.
    rls = bind.exec_driver_sql(
        f"SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = '{_TABLE}'::regclass"
    ).one()
    if not (rls[0] and rls[1]):
        raise RuntimeError(f"{_TABLE} is not RLS-enabled and forced")
    quals = bind.exec_driver_sql(
        "SELECT polname, coalesce(pg_get_expr(polqual, polrelid), ''), "
        "       coalesce(pg_get_expr(polwithcheck, polrelid), '') "
        f" FROM pg_policy WHERE polrelid = '{_TABLE}'::regclass ORDER BY polname"
    ).fetchall()
    if [q[0] for q in quals] != ["ksb1_company_scope", "ksb1_insert_scope"]:
        raise RuntimeError(f"unexpected policies: {[q[0] for q in quals]}")
    for name, using, check in quals:
        expr = using or check
        if "COALESCE(selection_company_code, company_code)" not in expr or "source_system" not in expr:
            raise RuntimeError(f"{name} does not scope on the selection company: {expr}")
    valid = bind.exec_driver_sql(
        "SELECT convalidated FROM pg_constraint "
        f" WHERE conrelid = '{_TABLE}'::regclass AND conname = 'cji3_scope_columns'"
    ).scalar_one()
    if not valid:
        raise RuntimeError("cji3_scope_columns is not validated")


def downgrade() -> None:
    bind = op.get_bind()
    cji3 = bind.exec_driver_sql(
        f"SELECT EXISTS (SELECT 1 FROM {_TABLE} WHERE t_code = 'CJI3')").scalar_one()
    if cji3:
        raise RuntimeError(
            f"{_TABLE} holds CJI3 rows; refusing to remove the columns and the selection scope "
            "they depend on. Retire the dataset version instead."
        )
    bind.exec_driver_sql(f"DROP POLICY ksb1_company_scope ON {_TABLE}")
    bind.exec_driver_sql(f"DROP POLICY ksb1_insert_scope ON {_TABLE}")
    for stmt in _policies("company_code"):
        bind.exec_driver_sql(stmt)
    bind.exec_driver_sql(f"ALTER TABLE {_TABLE} DROP CONSTRAINT cji3_scope_columns")
    bind.exec_driver_sql(f"ALTER TABLE {_TABLE} ALTER COLUMN controlling_area_code SET NOT NULL")
    for name, _typ, _sap in reversed(_COLUMNS):
        bind.exec_driver_sql(f"ALTER TABLE {_TABLE} DROP COLUMN {name}")
