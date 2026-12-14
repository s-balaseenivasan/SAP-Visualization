"""ME2K: rename the account-assignment net value; add the item net value counted once per item.

Revision ID: 0068
Revises: 0067

Owner 2026-12-09, after measurement showed ME2K's "Net Order Value" column is SAP's
ACCOUNT-ASSIGNMENT net value (EKKN-NETWR): 0.00 in all 3,705 rows of 1885 (both
original extracts say so) and in 619,262 of 6400's 626,621 rows, while net price is
populated:

* "Rename Account Assignment Net Value - Approve"
* "1885 Totals use Item Net Value - Approve"
* "6400 calculated Item Net Value - Approve with conditions"
* "Prevent duplicate item counting - Mandatory"

1. `materials_management.me2k.net_order_value_amount` is RENAMED to
   `account_assignment_net_value_amount`. Metadata only: no value changes.
2. Two DERIVED columns, `counted_item_net_value_amount` and
   `counted_item_net_value_basis`, filled by the rule below. They are DERIVED, NOT
   SOURCED (the same standing as FBL1N's `document_date_inferred`, 0031), and their
   comments say so.

THE RULE (one item = purchasing document + item, inside one dataset version)

* The item's value is stored on ONE row only: its first account-assignment row
  (lowest sequence number, then source record order). Every other row of the item
  holds NULL with basis `COUNTED_ON_ANOTHER_ROW_OF_ITEM`. MEASURED: 126 items of 6400
  are split over 365 rows and EVERY row repeats the item's full quantity and price, so
  a row-by-row sum would double-count them. This is the mandatory condition.
* On that row: SAP's own item net value (EKPO-NETWR, `item_net_order_value_amount`)
  when the extract delivered it - every 1885 row; basis `SAP_ITEM_NET_VALUE`.
  Measured: it equals quantity x net price / price unit in all 3,705 rows.
* Otherwise (6400, which delivered no item net value) it is CALCULATED as
  round(order quantity x net price / price unit, 2); basis
  `CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT`. Validated against 6400's own data: on
  the 6,994 unsplit rows where SAP did give a non-zero value, the formula equals it in
  6,990 (the 4 others are on POs 41771219 and 42145693, where SAP's value is not
  explained by the price).
* NOT calculated, value NULL, never 0 or a guess:
  - price unit 0 or empty: `NOT_CALCULATED_NO_PRICE_UNIT` (10,744 rows of 6400, every
    one with net price 0);
  - order price unit differs from the order unit: `NOT_CALCULATED_PRICE_UNIT_DIFFERS`
    (672 rows of 6400; the extract carries no conversion factor);
  - quantity or price empty: `NOT_CALCULATED_MISSING_INPUT`.

Independent targets, computed from the ORIGINAL extracts (not from this table) and
pinned in `app.datasets.me2k_package`: 6400 614,966 calculated / 10,744 / 672 / 239;
1885 3,705 SAP values, 0 split items.

⚠ The same SQL is in `app/datasets/me2k_package.py` (`DERIVE_COUNTED_ITEM_NET_VALUE_SQL`),
which the importer runs for a new load; a test asserts the two are equal.

Reversibility: REVERSIBLE. The downgrade drops the two derived columns (they are
recomputable from stored columns) and renames the column back. No source value is
changed in either direction.

Large-table impact: one UPDATE of every `me2k` row (630,326 today), inside this
revision's transaction, with the fence bypass a migration is allowed. PostgreSQL
writes a new version of each row, so the table's file roughly doubles until VACUUM
reclaims the old versions (VACUUM returns the space to the table, not the disk).
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None

TABLE: Final = "materials_management.me2k"
OLD_NAME: Final = "net_order_value_amount"
NEW_NAME: Final = "account_assignment_net_value_amount"

BASES: Final[tuple[str, ...]] = (
    "SAP_ITEM_NET_VALUE",
    "CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT",
    "NOT_CALCULATED_NO_PRICE_UNIT",
    "NOT_CALCULATED_PRICE_UNIT_DIFFERS",
    "NOT_CALCULATED_MISSING_INPUT",
    "COUNTED_ON_ANOTHER_ROW_OF_ITEM",
)

#: ⚠ Equal to me2k_package.DERIVE_COUNTED_ITEM_NET_VALUE_SQL (test-pinned). The
#: importer replaces /*VERSION*/ with a bound dataset_version_id predicate.
DERIVE_SQL: Final = """
UPDATE materials_management.me2k t
SET counted_item_net_value_amount = d.amount,
    counted_item_net_value_basis = d.basis
FROM (
    SELECT fact_id,
        CASE
            WHEN rn > 1 THEN NULL
            WHEN item_net_order_value_amount IS NOT NULL THEN item_net_order_value_amount
            WHEN price_unit IS NULL OR price_unit = 0 THEN NULL
            WHEN order_price_unit IS DISTINCT FROM order_unit_of_measure THEN NULL
            WHEN order_quantity IS NULL OR net_price_amount IS NULL THEN NULL
            ELSE round(order_quantity * net_price_amount / price_unit, 2)
        END AS amount,
        CASE
            WHEN rn > 1 THEN 'COUNTED_ON_ANOTHER_ROW_OF_ITEM'
            WHEN item_net_order_value_amount IS NOT NULL THEN 'SAP_ITEM_NET_VALUE'
            WHEN price_unit IS NULL OR price_unit = 0 THEN 'NOT_CALCULATED_NO_PRICE_UNIT'
            WHEN order_price_unit IS DISTINCT FROM order_unit_of_measure
                THEN 'NOT_CALCULATED_PRICE_UNIT_DIFFERS'
            WHEN order_quantity IS NULL OR net_price_amount IS NULL
                THEN 'NOT_CALCULATED_MISSING_INPUT'
            ELSE 'CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT'
        END AS basis
    FROM (
        SELECT e.*, row_number() OVER (
            PARTITION BY dataset_version_id, purchasing_document_number,
                         purchasing_document_item
            ORDER BY account_assignment_sequence_number NULLS LAST,
                     source_record_number, fact_id
        ) AS rn
        FROM materials_management.me2k e
        WHERE true /*VERSION*/
    ) ranked
) d
WHERE t.fact_id = d.fact_id
"""

AMOUNT_COMMENT: Final = (
    "DERIVED, NOT SOURCED (revision 0068, owner 2026-12-09). The item's net order value, "
    "stored on ONE row per item (its first account-assignment row) so a sum never "
    "counts a split item twice; NULL on the item's other rows. 1885: SAP's own item net "
    "value (EKPO-NETWR). 6400 (no item net value delivered): round(order quantity x net "
    "price / price unit, 2). NULL where it cannot be calculated; the basis column says "
    "why. This is the column ME2K's totals sum."
)
BASIS_COMMENT: Final = (
    "DERIVED, NOT SOURCED (revision 0068). How counted_item_net_value_amount was "
    "obtained for this row: " + ", ".join(BASES) + "."
)
RENAMED_COMMENT: Final = (
    "SAP field NETWR as the ME2K report delivers it on an account-assignment row "
    "(EKKN-NETWR): the ACCOUNT ASSIGNMENT's net value, not the item's order value. "
    "0.00 in every 1885 row and in 619,262 of 6400's 626,621 rows, as in the original "
    "extracts. Renamed from net_order_value_amount by revision 0068 (owner 2026-12-09). "
    "The item's value is counted_item_net_value_amount."
)


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def upgrade() -> None:
    op.execute(f"ALTER TABLE {TABLE} RENAME COLUMN {OLD_NAME} TO {NEW_NAME}")
    op.execute(f"COMMENT ON COLUMN {TABLE}.{NEW_NAME} IS {_literal(RENAMED_COMMENT)}")
    domain = ", ".join(_literal(b) for b in BASES)
    op.execute(
        f"ALTER TABLE {TABLE} "
        "ADD COLUMN counted_item_net_value_amount numeric(23,2), "
        "ADD COLUMN counted_item_net_value_basis varchar(48), "
        f"ADD CONSTRAINT me2k_counted_basis_domain CHECK (counted_item_net_value_basis IN ({domain})), "
        "ADD CONSTRAINT me2k_counted_value_matches_basis CHECK ("
        "(counted_item_net_value_amount IS NOT NULL) = (counted_item_net_value_basis IN "
        "('SAP_ITEM_NET_VALUE', 'CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT')))"
    )
    op.execute(f"COMMENT ON COLUMN {TABLE}.counted_item_net_value_amount IS {_literal(AMOUNT_COMMENT)}")
    op.execute(f"COMMENT ON COLUMN {TABLE}.counted_item_net_value_basis IS {_literal(BASIS_COMMENT)}")
    # A migration may write archived rows; the fence trigger admits exactly this value.
    op.execute("SET LOCAL app.fencing_bypass = 'migration'")
    op.execute(DERIVE_SQL)
    op.execute("RESET app.fencing_bypass")


def downgrade() -> None:
    op.execute(
        f"ALTER TABLE {TABLE} "
        "DROP CONSTRAINT me2k_counted_value_matches_basis, "
        "DROP CONSTRAINT me2k_counted_basis_domain, "
        "DROP COLUMN counted_item_net_value_basis, "
        "DROP COLUMN counted_item_net_value_amount"
    )
    op.execute(f"ALTER TABLE {TABLE} RENAME COLUMN {NEW_NAME} TO {OLD_NAME}")
    op.execute(f"COMMENT ON COLUMN {TABLE}.{OLD_NAME} IS " + _literal(
        "SAP field NETWR. Net Order Value. Populated rows in the package: "
        "6400 626,621, 1885 3,705."
    ))
