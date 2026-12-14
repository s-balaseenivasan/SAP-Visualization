"""Per-T-Code tables: integer fiscal year/period, and the report's indexes.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-07

WHY
---
The owner asked for the report to show every delivered column
(2026-12-07, *"i want all column show ui"*), so the report now reads
`financial_accounting.fbl1n/fbl3n/fbl5n` (revision 0036) instead of the
13-column `line_item`. Two things in those tables were measured unfit for
that:

1. `fiscal_year` and `posting_period` are `text`. `0036` kept
   integer-shaped columns as text because a leading zero in an SAP CODE
   is data (`posting_key` '02'). A fiscal year and a posting period are
   NUMBERS, not codes, and `line_item` stores both as `integer`. As text:
   * sorting by period orders 1, 10, 11, 12, 13, 2, ... (measured values
     in FBL3N_1885: '1'..'13', unpadded);
   * an integer filter (`fiscal_period eq 7`, which FBL1N_6400 permits -
     its fiscal calendar is verified) fails with `operator does not
     exist: text = integer`;
   * the attachment evidence joins on an integer `fiscal_year`.
   The conversion is REFUSED if any stored value would change: every
   non-null value must be all digits with no leading zero, so
   `value = value::integer::text` holds and the downgrade restores the
   identical text. An empty value is already NULL (the loader stores
   empty as NULL).

2. The tables carry only scope/run/version indexes. Every report query
   filters by company and posting date (or fiscal range) and orders by
   the document key, which `line_item` serves from `line_item_scope`,
   `line_item_document` and `line_item_fiscal`. The same three are added
   here, without `t_code` (constant per table, CHECK-enforced).

Reversibility: FULL. Downgrade drops the three indexes per table and
converts both columns back to `text` with `::text`, which reproduces the
original values exactly because the upgrade refused any value that does
not round-trip.

Large-table impact: the type change REWRITES each table (ACCESS EXCLUSIVE
for its duration) and the indexes are built non-concurrently. Measured
sizes at writing: fbl3n 126,874 rows, fbl5n 830 rows; fbl1n up to
1,403,940 rows once loaded. Run while no import is writing these tables.
`line_item` is not touched.
"""
from __future__ import annotations

from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None

_TABLES = ("fbl1n", "fbl3n", "fbl5n")
_COLUMNS = ("fiscal_year", "posting_period")


def upgrade() -> None:
    for table in _TABLES:
        qualified = f"financial_accounting.{table}"
        for column in _COLUMNS:
            # Static names from the tuples above; nothing is interpolated
            # from data. The check refuses rather than coerces.
            op.execute(
                f"""
                DO $$
                DECLARE bad bigint;
                BEGIN
                    SELECT count(*) INTO bad FROM {qualified}
                     WHERE {column} IS NOT NULL
                       AND {column} !~ '^(0|[1-9][0-9]{{0,8}})$';
                    IF bad > 0 THEN
                        RAISE EXCEPTION
                            '0040 refused: % value(s) of {qualified}.{column} '
                            'would not survive an integer round trip', bad;
                    END IF;
                END $$
                """
            )
            op.execute(
                f"ALTER TABLE {qualified} ALTER COLUMN {column} "
                f"TYPE integer USING {column}::integer"
            )
        op.execute(
            f"CREATE INDEX ix_{table}_posting ON {qualified} "
            f"(company_code, posting_date)"
        )
        op.execute(
            f"CREATE INDEX ix_{table}_document ON {qualified} "
            f"(company_code, document_number, fiscal_year)"
        )
        op.execute(
            f"CREATE INDEX ix_{table}_fiscal ON {qualified} "
            f"(company_code, fiscal_year, posting_period)"
        )


def downgrade() -> None:
    for table in _TABLES:
        qualified = f"financial_accounting.{table}"
        for suffix in ("posting", "document", "fiscal"):
            op.execute(f"DROP INDEX IF EXISTS financial_accounting.ix_{table}_{suffix}")
        for column in _COLUMNS:
            op.execute(
                f"ALTER TABLE {qualified} ALTER COLUMN {column} "
                f"TYPE text USING {column}::text"
            )
