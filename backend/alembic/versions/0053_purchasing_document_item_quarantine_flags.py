"""A quarantine flag for every date column of `purchasing.document_item`.

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-08

Reversibility: REVERSIBLE - `downgrade` drops the four columns and their
CHECK constraints. It REFUSES if any of the four flags is set, because
dropping a set flag would erase the only record that the source held an
unusable value.

Large-table impact: LOW. `purchasing.document_item` holds ME2K_6400's
626,621 rows in `historical_data`. Adding a `boolean NOT NULL DEFAULT
false` column is metadata-only in PostgreSQL 11+ (no table rewrite).
Each `ADD CONSTRAINT ... CHECK` validates with one sequential scan, four
scans of a ~0.6 M-row table in all.

WHY THIS REVISION EXISTS
------------------------
`0044` created the table with flags for two of ME2K's six declared date
columns (`purchase_order_date`, `created_on_date`). The same gap was
found and closed for ME2N in `0049`, and `import_purchasing` was then
taught to REFUSE any dataset whose date column has no flag. That refusal
is what surfaced this: the ME2J imports (owner-approved 2026-12-08,
holds item ME2J-3) were refused for `quotation_deadline_date`,
`reference_date`, `validity_period_start_date` and
`validity_period_end_date`. ME2K_6400 itself would be refused the same
way today.

WHAT WAS MEASURED BEFORE WRITING THIS
-------------------------------------
ME2K was loaded BEFORE the refusal existed, so the first question was
whether those four columns had already lost values silently in
production. Every row was parsed through the chain's own `parse_date`,
2026-12-08:

    dataset      rows      four unflagged columns
    ME2K_6400   626,621    0 filled, 0 rejected (all four)
    ME2J_6400   372,099    0 filled, 0 rejected (all four)
    ME2J_1885     2,066    0 filled, 0 rejected (all four)

So **no value was lost**; the columns are empty in every delivered row.
They still get flags: an empty column's content is absence of evidence,
and a later extract that populates one must not be able to lose a
rejected value silently.
"""
from __future__ import annotations

from alembic import op

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

_TABLE = "purchasing.document_item"

#: One flag per date column that `0044` did not give one.
_NEW_FLAGS = (
    "quotation_deadline_date",
    "reference_date",
    "validity_period_start_date",
    "validity_period_end_date",
)


def upgrade() -> None:
    bind = op.get_bind()
    for col in _NEW_FLAGS:
        bind.exec_driver_sql(
            f"ALTER TABLE {_TABLE} "  # noqa: S608
            f"ADD COLUMN {col}_quarantined boolean NOT NULL DEFAULT false"
        )
        # Same CHECK shape as every quarantine flag in this database: a
        # flag set while a value is stored is contradictory, so it is
        # made unstorable rather than discouraged.
        bind.exec_driver_sql(
            f"ALTER TABLE {_TABLE} ADD CONSTRAINT "  # noqa: S608
            f"document_item_{col}_quarantine_consistent "
            f"CHECK (NOT ({col}_quarantined AND {col} IS NOT NULL))"
        )
        bind.exec_driver_sql(
            f"COMMENT ON COLUMN {_TABLE}.{col}_quarantined IS "  # noqa: S608
            f"'True when the source held a value for {col} that could not "
            f"be stored as a date. The value is NOT stored; this flag is "
            f"the record that the source was not empty. DERIVED, NOT "
            f"SOURCED.'"
        )

    # Every date column must now be covered, matched by NAME, not count.
    dates = set(bind.exec_driver_sql(
        "SELECT column_name FROM information_schema.columns "
        " WHERE table_schema = 'purchasing' AND table_name = 'document_item' "
        "   AND data_type = 'date'"
    ).scalars().all())
    flagged = set(bind.exec_driver_sql(
        "SELECT replace(column_name, '_quarantined', '') "
        "  FROM information_schema.columns "
        " WHERE table_schema = 'purchasing' AND table_name = 'document_item' "
        "   AND right(column_name, 12) = '_quarantined'"
    ).scalars().all())
    if dates - flagged:
        raise RuntimeError(
            f"date column(s) {sorted(dates - flagged)} on {_TABLE} have no "
            f"quarantine flag: a rejected value there would be silent "
            f"field loss."
        )
    if flagged - dates:
        raise RuntimeError(
            f"quarantine flag(s) {sorted(flagged - dates)} name no date "
            f"column on {_TABLE}."
        )
    checks = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_constraint "
        " WHERE conrelid = 'purchasing.document_item'::regclass "
        "   AND contype = 'c' "
        "   AND right(conname, 22) = '_quarantine_consistent'"
    ).scalar_one()
    if checks != len(flagged):
        raise RuntimeError(
            f"{_TABLE} carries {checks} quarantine CHECK constraints for "
            f"{len(flagged)} flags. A flag without its CHECK permits a row "
            f"that claims a value was quarantined while storing one."
        )


def downgrade() -> None:
    bind = op.get_bind()
    for col in _NEW_FLAGS:
        # REFUSE rather than erase evidence.
        set_rows = bind.exec_driver_sql(
            f"SELECT count(*) FROM {_TABLE} "  # noqa: S608
            f"WHERE {col}_quarantined"
        ).scalar_one()
        if set_rows:
            raise RuntimeError(
                f"{set_rows} row(s) have {col}_quarantined set. Dropping "
                f"the column would erase the only record that the source "
                f"held a value there. Refusing."
            )
    for col in _NEW_FLAGS:
        bind.exec_driver_sql(
            f"ALTER TABLE {_TABLE} "  # noqa: S608
            f"DROP CONSTRAINT IF EXISTS document_item_{col}_quarantine_consistent"
        )
        bind.exec_driver_sql(
            f"ALTER TABLE {_TABLE} "  # noqa: S608
            f"DROP COLUMN IF EXISTS {col}_quarantined"
        )
