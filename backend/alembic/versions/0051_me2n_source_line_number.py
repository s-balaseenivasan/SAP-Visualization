"""`source_line_number` on `purchasing.me2n`, for ME2N_1885.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-07

Reversibility: REVERSIBLE - `downgrade` drops the one column. It is
nullable, so no existing row changes and ME2N_6400's 1,198,981 rows keep
NULL (they have no such value to carry; see below).

Large-table impact: NONE. Adding a NULLABLE column with no default is a
catalogue-only operation in PostgreSQL and does not rewrite the table,
which holds 1,198,981 ME2N_6400 rows at the time this applies.

WHY ME2N_1885 NEEDS NO OTHER SCHEMA CHANGE
------------------------------------------
`purchasing.me2n` already carries all 46 business columns ME2N_1885 maps
to, because every one of its names was already approved for ME2N_6400
and the owner approved reusing them on 2026-12-07 rather than minting a
second vocabulary for the same concepts. Measured against the live table
before writing this revision: 46 of 46 present, the four NOT NULLs the
loader must supply are all infrastructure columns, and
`me2n_currency_iso` permits any `^[A-Z]{3}$` value, so `LKR` - new to
this archive's purchasing data - is admitted without change.

That is the additive-onboarding property the single-fact-table decision
was taken for: a new dataset is an INSERT, not a migration. This
revision exists for ONE column that genuinely did not exist.

WHAT `source_line_number` IS, AND WHY `source_record_number` CANNOT
SERVE
-------------------------------------------------------------------
ME2N_1885's deliverable carries a column the extractor added itself:
`Source_Line`, documented in its README as *"the line in SAP's export"*.
It is NOT the importer's record counter. Measured over all 8,719
delivered rows, 2026-12-07:

    Source_Line        min 5, max 10,455, 8,719 values
    distinct           yes
    monotonic          yes, strictly increasing
    contiguous         NO - 1,732 gaps
    subtotal rows      1,737 further values, 0 overlapping the items
    items + subtotals  10,456 values = SAP's own grid row count

The 1,732 gaps are exactly the per-PO subtotal rows, which occupy line
numbers in SAP's grid and are delivered in a separate file. So
`Source_Line` addresses SAP's export, while `source_record_number` - 1,
2, 3 ... over records the importer consumed - addresses the import. They
disagree by a growing offset (`Source_Line` 1829 is record ~1824), and
storing only the latter would leave no key back to the delivered line.

That key is needed concretely: the owner approved quarantining 6 rows
whole (`Source_Line` 1829, 1830, 1831, 5845, 6111, 6618), and a
quarantine record that cannot name its source line is evidence nobody
can act on.

`text`, not an integer. SAP's own value is what gets stored, and the
project's rule is to keep source values as delivered rather than
re-typing them for convenience - the same reason every other identifier
on this table (`purchasing_document_number`, `purchasing_document_item`)
is `text`.

NULLABLE, DELIBERATELY
----------------------
ME2N_6400's 1,198,981 published rows predate this column and its
deliverable has no equivalent - its 83 columns carry no line-number
field at all. Provenance is never fabricated, not even to make a column
NOT NULL, so those rows keep NULL and the column is nullable. The same
reasoning as `0020`, which added provenance columns nullable because
existing rows predated them.

NO QUARANTINE FLAG
------------------
Flags exist for DATE columns, where a rejected value would be NULLed and
the absence would read as *"the source held nothing here"*. This is a
text column stored as delivered: there is no conversion that can reject
a value, so there is nothing to record. The importer's refusal for
unflagged date columns is unaffected - `source_line_number` is not in
`date_columns`.
"""
from __future__ import annotations

from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(
        "ALTER TABLE purchasing.me2n ADD COLUMN source_line_number text"
    )
    bind.exec_driver_sql(
        "COMMENT ON COLUMN purchasing.me2n.source_line_number IS "
        "'The line number of this row in SAP''s own ALV export, as the "
        "extractor recorded it (ME2N_1885 column ''Source_Line''). "
        "SOURCED, NOT DERIVED. Not contiguous: the per-PO subtotal rows "
        "occupy line numbers too and are delivered separately, so this "
        "is NOT the same as source_record_number, which counts records "
        "the importer consumed. NULL for datasets whose deliverable "
        "carries no such column, including every ME2N_6400 row.'"
    )

    # Verify the column exists, is nullable and is text - the three
    # properties the docstring claims. Asserted rather than assumed,
    # because a revision that silently did something else is worse than
    # one that fails.
    row = bind.exec_driver_sql(
        "SELECT data_type, is_nullable FROM information_schema.columns "
        " WHERE table_schema = 'purchasing' AND table_name = 'me2n' "
        "   AND column_name = 'source_line_number'"
    ).fetchone()
    if row is None:
        raise RuntimeError(
            "purchasing.me2n.source_line_number was not created."
        )
    data_type, is_nullable = row
    if data_type != "text":
        raise RuntimeError(
            f"source_line_number is {data_type!r}, expected 'text'. SAP's "
            f"own value is stored as delivered, never re-typed."
        )
    if is_nullable != "YES":
        raise RuntimeError(
            "source_line_number must be NULLABLE: ME2N_6400's published "
            "rows predate it and its deliverable has no equivalent "
            "column, so a NOT NULL would require fabricating provenance."
        )

    # ⚠ The flag/date correspondence `0049` established must still hold.
    # A text column must not have acquired a quarantine flag, and no
    # date column may have lost one.
    dates = set(bind.exec_driver_sql(
        "SELECT column_name FROM information_schema.columns "
        " WHERE table_schema = 'purchasing' AND table_name = 'me2n' "
        "   AND data_type = 'date'"
    ).scalars().all())
    flagged = set(bind.exec_driver_sql(
        "SELECT replace(column_name, '_quarantined', '') "
        "  FROM information_schema.columns "
        " WHERE table_schema = 'purchasing' AND table_name = 'me2n' "
        "   AND right(column_name, 12) = '_quarantined'"
    ).scalars().all())
    if dates != flagged:
        raise RuntimeError(
            f"date columns {sorted(dates)} and quarantine flags "
            f"{sorted(flagged)} no longer correspond; `0049` guarantees "
            f"they do. A date column without a flag is silent field loss."
        )


def downgrade() -> None:
    bind = op.get_bind()
    # ⚠ REFUSE rather than erase. A stored line number is the only key
    # from a fact row back to its line in the delivered file, and for
    # ME2N_1885 it is how the 6 quarantined rows are identified.
    stored = bind.exec_driver_sql(
        "SELECT count(*) FROM purchasing.me2n "
        " WHERE source_line_number IS NOT NULL"
    ).scalar_one()
    if stored:
        raise RuntimeError(
            f"{stored} row(s) carry a source_line_number. Dropping the "
            f"column would erase the only key back to the delivered "
            f"source line. Refusing."
        )
    bind.exec_driver_sql(
        "ALTER TABLE purchasing.me2n DROP COLUMN IF EXISTS source_line_number"
    )
