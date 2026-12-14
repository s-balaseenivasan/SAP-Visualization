"""ME2K: split "Vendor/supplying plant" into a vendor column and a supplying-plant column.

Revision ID: 0069
Revises: 0068

Owner 2026-12-09: *"me2k vender or suppling plant is single column now split two
cloumns vendor and suppling plant"*.

SAP's ME2K layout field SUPERFIELD ("Vendor/supplying plant",
`vendor_or_supplying_plant`) shows the vendor (code padded to 10, then the name) or,
for a stock-transport order, the supplying plant (4-digit plant code, one space, the
plant name). MEASURED over all 630,326 rows:

* 10,746 cells (all 6400) have the plant shape `^[0-9]{4} `; EVERY one is on a
  stock-transport document type (ZUB 8,150, ZUBX 2,595, ZUBN 1), and NO other cell is
  on one of those types - the shape and the document type agree in every row.
* 619,580 cells have the vendor shape (6- or 7-digit code). For 1885 the code equals
  SAP's own vendor field EKKO-LIFNR (`vendor_code`) in 3,705 of 3,705 rows; 4 of
  those rows also carry a supplying plant (EKKO-RESWK 6404) and the report showed the
  VENDOR, so a vendor-shaped cell is the vendor.
* 0 empty cells.

Two DERIVED columns, filled from that one cell and nothing else:
`vendor_code_and_name` (the cell when vendor-shaped) and
`supplying_plant_code_and_name` (the cell when plant-shaped). The cell is copied
verbatim, never re-padded or trimmed. At most one of the two is set (a CHECK). The
source column `vendor_or_supplying_plant` is unchanged.

⚠ The same SQL is in `app/datasets/me2k_package.py` (`DERIVE_PARTY_SQL`), which the
importer runs for a new load; a test asserts the two are equal.

Reversibility: REVERSIBLE. The downgrade drops the two derived columns; no source
value changes in either direction.

Large-table impact: one UPDATE of every `me2k` row (630,326), inside this
revision's transaction, with the migration fence bypass. As with 0068, the table's
file grows until VACUUM reclaims the old row versions.
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0069"
down_revision = "0068"
branch_labels = None
depends_on = None

TABLE: Final = "materials_management.me2k"

#: ⚠ Equal to me2k_package.DERIVE_PARTY_SQL (test-pinned).
DERIVE_SQL: Final = """
UPDATE materials_management.me2k
SET vendor_code_and_name = CASE
        WHEN vendor_or_supplying_plant IS NULL OR vendor_or_supplying_plant = '' THEN NULL
        WHEN vendor_or_supplying_plant ~ '^[0-9]{4} ' THEN NULL
        ELSE vendor_or_supplying_plant
    END,
    supplying_plant_code_and_name = CASE
        WHEN vendor_or_supplying_plant ~ '^[0-9]{4} ' THEN vendor_or_supplying_plant
        ELSE NULL
    END
WHERE true /*VERSION*/
"""

VENDOR_COMMENT: Final = (
    "DERIVED, NOT SOURCED (revision 0069, owner 2026-12-09). The ME2K cell "
    "'Vendor/supplying plant' (vendor_or_supplying_plant), copied verbatim when it shows a "
    "VENDOR (vendor code then name); NULL when it shows a supplying plant. For 1885 the "
    "code equals EKKO-LIFNR in every row."
)
PLANT_COMMENT: Final = (
    "DERIVED, NOT SOURCED (revision 0069, owner 2026-12-09). The ME2K cell "
    "'Vendor/supplying plant', copied verbatim when it shows a SUPPLYING PLANT (4-digit "
    "plant code then name) - measured only on stock-transport orders (ZUB, ZUBX, ZUBN); "
    "NULL when it shows a vendor."
)


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def upgrade() -> None:
    op.execute(
        f"ALTER TABLE {TABLE} "
        "ADD COLUMN vendor_code_and_name varchar(64), "
        "ADD COLUMN supplying_plant_code_and_name varchar(64), "
        "ADD CONSTRAINT me2k_vendor_or_plant_not_both CHECK ("
        "num_nonnulls(vendor_code_and_name, supplying_plant_code_and_name) <= 1)"
    )
    op.execute(f"COMMENT ON COLUMN {TABLE}.vendor_code_and_name IS {_literal(VENDOR_COMMENT)}")
    op.execute(f"COMMENT ON COLUMN {TABLE}.supplying_plant_code_and_name IS {_literal(PLANT_COMMENT)}")
    op.execute("SET LOCAL app.fencing_bypass = 'migration'")
    op.execute(DERIVE_SQL)
    op.execute("RESET app.fencing_bypass")


def downgrade() -> None:
    op.execute(
        f"ALTER TABLE {TABLE} "
        "DROP CONSTRAINT me2k_vendor_or_plant_not_both, "
        "DROP COLUMN supplying_plant_code_and_name, "
        "DROP COLUMN vendor_code_and_name"
    )
