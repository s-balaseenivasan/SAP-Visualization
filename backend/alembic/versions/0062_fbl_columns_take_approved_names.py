"""Rename six FBL column terms to the owner-approved names (Q17).

Revision ID: 0062
Revises: 0061

Reversibility: REVERSIBLE. `ALTER TABLE ... RENAME COLUMN` changes catalog
metadata only. No row is read, rewritten or moved, and the downgrade renames
each column back. Column comments, which record the SAP field, move with
the column.

Large-table impact: NONE beyond a brief ACCESS EXCLUSIVE lock per table.
Rename is catalog-only, so its cost does not grow with the 1,530,644 rows
loaded (LOADED, unpublished) on 2026-12-09.

WHY
---
0061 took the verified packages' own column names. They are consistent
with each other, but for two fields they contradict the owner-prescribed
Q17 names: LIFNR is `vendor_code`, KOSTL is `cost_center`. The owner ruled
on 2026-12-09 that the Q17 / registry names apply to every T-Code. The
package term is replaced wherever it occurs, so one English term means one
thing throughout:

    vendor_account_number             -> vendor_code         (LIFNR; Q17)
    line_item_vendor_account_number   -> line_item_vendor_code   (U_LIFNR)
    cost_center_code                  -> cost_center         (KOSTL; Q17)
    custom_cost_center_code           -> custom_cost_center  (ZZKOSTL)
    customer_account_number           -> customer_code       (KUNNR / U_KUNNR)
    material_number                   -> material_code       (U_MATNR)

`customer_code` and `material_code` are the names the owner approved with
the MB51 package on 2026-12-07. This is a change of TERM, not a claim of
equivalence. U_LIFNR, U_KUNNR and U_MATNR keep their own columns, and each
column comment still names its SAP field. Q20 (LIFNR vs U_LIFNR) stays
open, and both vendor columns stay withheld from the read path.

NOT RENAMED, and why: MB51's approved names were checked for every other
SAP field the FBL tables share with it. WAERS is `local_currency_code` in
MB51 but the DOCUMENT currency here, so that name would be false. BUZEI is
`line_item_number` in the registry but `accounting_document_line_item` in
MB51, two approved names that disagree. Neither is changed without a
ruling.
"""

from __future__ import annotations

from typing import Final

from alembic import op

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None

SCHEMA: Final = "financial_accounting"

#: Package term -> approved term. Order is irrelevant: no new name is an old one.
RENAMES: Final[dict[str, str]] = {
    "vendor_account_number": "vendor_code",
    "line_item_vendor_account_number": "line_item_vendor_code",
    "cost_center_code": "cost_center",
    "custom_cost_center_code": "custom_cost_center",
    "customer_account_number": "customer_code",
    "material_number": "material_code",
}

#: Measured from 0061's column lists: which table carries which old name.
PRESENT: Final[dict[str, tuple[str, ...]]] = {
    "fbl1n": (
        "vendor_account_number", "line_item_vendor_account_number", "cost_center_code",
        "custom_cost_center_code", "customer_account_number", "material_number",
    ),
    "fbl3n": (
        "vendor_account_number", "line_item_vendor_account_number", "cost_center_code",
        "custom_cost_center_code", "customer_account_number", "material_number",
    ),
    "fbl5n": (
        "vendor_account_number", "line_item_vendor_account_number", "cost_center_code",
        "custom_cost_center_code", "customer_account_number", "material_number",
    ),
}


def upgrade() -> None:
    for table, olds in PRESENT.items():
        for old in olds:
            op.execute(
                f"ALTER TABLE {SCHEMA}.{table} RENAME COLUMN {old} TO {RENAMES[old]}"
            )


def downgrade() -> None:
    for table, olds in PRESENT.items():
        for old in olds:
            op.execute(
                f"ALTER TABLE {SCHEMA}.{table} RENAME COLUMN {RENAMES[old]} TO {old}"
            )
