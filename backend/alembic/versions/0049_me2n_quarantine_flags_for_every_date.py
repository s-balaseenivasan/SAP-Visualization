"""A quarantine flag for every ME2N date column, not just two.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-07

Reversibility: REVERSIBLE - `downgrade` drops the three columns and
their CHECK constraints. It REFUSES if any of the three flags is set,
because dropping a set flag would erase the only record that the source
held an unusable value.

Large-table impact: NONE. `purchasing.me2n` is empty when this applies
(`0048` created it in the same session and the ME2N import had not yet
run). Adding a `boolean NOT NULL DEFAULT false` column is a metadata-
only operation in PostgreSQL 11+, so it would not rewrite the table
even if it were populated.

WHY THIS IS A SUCCESSOR AND NOT AN EDIT TO `0048`
-------------------------------------------------
`0048` was applied to `sap_alembic_test`, `sap_provision_test` and
`historical_data` before this gap was found, and its checksum is
recorded. Applied revisions are immutable in practice: the remedy is a
new revision, never an edit plus a re-recorded row.

WHAT WAS MEASURED, AND WHY TWO FLAGS WERE NOT ENOUGH
----------------------------------------------------
`0048` gave `purchasing.me2n` flags for `document_date` and
`purchase_order_date` - copied in shape from ME2K's table, whose date
columns are different. ME2N declares **five** date columns. Parsing all
1,198,981 delivered rows through the import chain's own `parse_date`,
2026-12-07:

    document_date                1,198,981 filled      0 rejected
    purchase_order_date          1,198,981 filled      0 rejected
    validity_period_start_date      25,350 filled      0 rejected
    validity_period_end_date        25,347 filled    442 rejected
    quotation_deadline_date              0 filled      0 rejected

So the one column with real rejections was the one with no flag. With
`0048` alone those 442 values would have been NULLed with nothing
recording that the source held anything - the measured "quarantine on a
nullable column is silent field loss" failure, where the record loads,
the value vanishes and the grid shows a blank cell that reads as *"the
source held nothing here"*.

`import_purchasing` now REFUSES a dataset whose date column has no
flag, so this cannot recur silently; that refusal is what surfaced it.

⚠ THE 442 VALUES ARE NOT TYPING SLIPS, AND THEY ARE NOT RESOLVED HERE.
Three distinct values: `12/31/9999` (437 rows), `12/31/2999` (4) and
`05/31/3011` (1). Year 9999 is SAP's HIGH DATE, conventionally "valid
indefinitely" - which is a DIFFERENT thing from the null date
(`SAP_NULL_DATE_YEARS` = {0000, 0001}) that the chain already records as
an absence. No ruling on year 9999 exists anywhere in this project, and
inventing one would be inventing SAP business semantics. So these rows
are quarantined with the flag set: the value does not enter
`validity_period_end_date`, and the flag preserves the fact that the
source held something, so a later ruling can be applied without
re-reading 470 MiB. Recorded as an open question, not decided here.

⚠ `quotation_deadline_date` IS EMPTY IN EVERY ROW AND STILL GETS A
FLAG. An empty column's content is absence of evidence: a later
extraction may populate it, and a column that can be rejected without a
flag is the defect above.
"""
from __future__ import annotations

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

#: One flag per date column that `0048` did not give one.
_NEW_FLAGS = (
    "validity_period_start_date",
    "validity_period_end_date",
    "quotation_deadline_date",
)


def upgrade() -> None:
    bind = op.get_bind()
    for col in _NEW_FLAGS:
        bind.exec_driver_sql(
            f"ALTER TABLE purchasing.me2n "  # noqa: S608
            f"ADD COLUMN {col}_quarantined boolean NOT NULL DEFAULT false"
        )
        # The same CHECK shape as every other quarantine flag in this
        # database: a flag set with a value present is contradictory,
        # and the constraint makes that unstorable rather than merely
        # discouraged.
        bind.exec_driver_sql(
            f"ALTER TABLE purchasing.me2n ADD CONSTRAINT "  # noqa: S608
            f"me2n_{col}_quarantine_consistent "
            f"CHECK (NOT ({col}_quarantined AND {col} IS NOT NULL))"
        )
        bind.exec_driver_sql(
            f"COMMENT ON COLUMN purchasing.me2n.{col}_quarantined IS "  # noqa: S608
            f"'True when the source held a value for {col} that could not "
            f"be stored as a date. The value is NOT stored; this flag is "
            f"the record that the source was not empty. DERIVED, NOT "
            f"SOURCED.'"
        )

    # Verify every date column now has a flag AND a CHECK - the point of
    # the revision, so asserted rather than assumed.
    flags = bind.exec_driver_sql(
        "SELECT count(*) FROM information_schema.columns "
        " WHERE table_schema = 'purchasing' AND table_name = 'me2n' "
        "   AND right(column_name, 12) = '_quarantined'"
    ).scalar_one()
    if flags != 5:
        raise RuntimeError(
            f"purchasing.me2n carries {flags} quarantine flags, expected 5 "
            f"- one per date column. A date column without a flag turns a "
            f"rejected value into silent field loss."
        )
    checks = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_constraint "
        " WHERE conrelid = 'purchasing.me2n'::regclass AND contype = 'c' "
        "   AND right(conname, 22) = '_quarantine_consistent'"
    ).scalar_one()
    if checks != 5:
        raise RuntimeError(
            f"purchasing.me2n carries {checks} quarantine CHECK "
            f"constraints, expected 5. A flag without its CHECK permits a "
            f"row that claims a value was quarantined while storing one."
        )

    # Every date column must be covered, matched by NAME rather than by
    # count - 5 and 5 could be five flags for four dates plus a stray.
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
    if dates - flagged:
        raise RuntimeError(
            f"date column(s) {sorted(dates - flagged)} on purchasing.me2n "
            f"have no quarantine flag: a rejected value there would be "
            f"silent field loss."
        )
    if flagged - dates:
        raise RuntimeError(
            f"quarantine flag(s) {sorted(flagged - dates)} name no date "
            f"column on purchasing.me2n."
        )


def downgrade() -> None:
    bind = op.get_bind()
    for col in _NEW_FLAGS:
        # ⚠ REFUSE rather than erase evidence. A set flag is the only
        # record that the source held an unusable value; dropping the
        # column would delete that silently.
        set_rows = bind.exec_driver_sql(
            f"SELECT count(*) FROM purchasing.me2n "  # noqa: S608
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
            f"ALTER TABLE purchasing.me2n "  # noqa: S608
            f"DROP CONSTRAINT IF EXISTS me2n_{col}_quarantine_consistent"
        )
        bind.exec_driver_sql(
            f"ALTER TABLE purchasing.me2n "  # noqa: S608
            f"DROP COLUMN IF EXISTS {col}_quarantined"
        )
