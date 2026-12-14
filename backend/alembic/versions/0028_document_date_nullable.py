"""Keep financially valid records whose `document_date` is corrupt.

Revision ID: 0028
Revises: 0027

Reversibility: REVERSIBLE only while no row has a NULL
`document_date`. The downgrade refuses otherwise rather than deleting
records to satisfy a constraint - which would be exactly the silent
discard this revision exists to stop.

Large-table impact: `DROP NOT NULL` is a catalogue-only change in
PostgreSQL. No table rewrite, no index rebuild. Measured target:
1,392,252 rows.

WHY
---
Measured 2026-12-05 on the real FBL1N_6400 extract: importing all
1,392,252 records rejected **75** of them, and every rejection was the
same reason on the same column:

    DATE_IMPLAUSIBLE_YEAR  75   document_date  (posting_date valid in ALL 75)

The values are SAP data-entry typing slips - `1010-04-19` for
`2010-04-19`, `1010-01-23` for `2010-01-23` - with a valid month and
day and a mistyped year. They are NOT repaired from the sibling
`posting_date`: that is a one-line change and it would be fabricating
a business fact.

The problem is what rejecting them costs. Those 75 records carry

    -26,576,677.50 INR

of real financial value, and `posting_date` - the date that determines
the fiscal period, and therefore which reporting window the record
belongs to - is **valid in every one of them**. So the record is
financially sound and fiscally placeable; only one descriptive date
field is corrupt.

Owner section 18 is explicit: *"Do not silently discard financially
valid records."* And this project's own rule, learned from the earlier
quarantine work: *"Never stop development over one unresolved column.
Block the COLUMN, report the gap in the output, carry on."* Rejecting
the whole record blocks 20 sound fields to punish one bad one.

WHY THIS IS NOT THE "QUARANTINE ON A NULLABLE COLUMN IS SILENT LOSS"
TRAP
--------------------------------------------------------------------
This project previously recorded that a field-level quarantine on a
NULLABLE column can be SILENT FIELD LOSS: the record loads, the value
vanishes, the grid shows a blank cell, and the only evidence is a
quarantine row nobody reads.

That trap is avoided here by making the loss LOUD rather than by
keeping the column NOT NULL:

* the original value (`'1010-04-19'`) is preserved verbatim in
  `sap_config.import_quarantine_event` (migration 0025), with its
  reason code, record number and financial contribution;
* `document_date_quarantined` is a column ON THE FACT ROW, so the UI
  can mark the cell as *corrupt in the source* rather than rendering an
  indistinguishable blank. A blank that means "SAP never supplied one"
  and a blank that means "SAP supplied an impossible value" are
  different facts, and the grid must not merge them.

The alternative - keeping NOT NULL - is what the measurement showed to
be worse: it converts a one-field defect into the loss of a whole
financial record.

WHY `posting_date` STAYS NOT NULL
---------------------------------
It determines the fiscal period and is therefore the basis of every
date filter and every period-scoped total. It was valid in all 75
affected records, so nothing in the measured population requires it to
be nullable, and a nullable fiscal anchor would let a record exist
outside every reporting window.
"""
from __future__ import annotations

from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE sap_fi.line_item "
        "ALTER COLUMN document_date DROP NOT NULL"
    )

    # The marker that keeps the loss LOUD. NOT NULL with a default of
    # false: every existing row genuinely had a valid document date, so
    # false is a measured fact about them rather than an assumption.
    op.execute(
        """
        ALTER TABLE sap_fi.line_item
          ADD COLUMN document_date_quarantined boolean
              NOT NULL DEFAULT false
        """
    )

    # A quarantined document date must have no date, and a present date
    # must not be flagged. Without this the two could disagree and the
    # grid would have no reliable basis for its marker.
    op.execute(
        """
        ALTER TABLE sap_fi.line_item
          ADD CONSTRAINT line_item_document_date_quarantine_consistent
          CHECK (
              (document_date_quarantined AND document_date IS NULL)
              OR (NOT document_date_quarantined
                  AND document_date IS NOT NULL)
          )
        """
    )

    op.execute(
        """
        COMMENT ON COLUMN sap_fi.line_item.document_date_quarantined IS
        'True when the source supplied a document date that could not '
        'be stored - measured: 75 SAP typing slips with year 1010 in '
        'FBL1N_6400, carrying -26576677.50 INR. The original value is '
        'preserved in sap_config.import_quarantine_event. Display this '
        'as "corrupt in source", never as an empty cell: a blank '
        'meaning "none supplied" and a blank meaning "impossible value '
        'supplied" are different facts.';
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE n bigint;
        BEGIN
            SELECT count(*) INTO n FROM sap_fi.line_item
             WHERE document_date IS NULL;
            IF n > 0 THEN
                RAISE EXCEPTION
                    'refusing to restore NOT NULL on '
                    'sap_fi.line_item.document_date: % row(s) have a '
                    'quarantined document date. Restoring the '
                    'constraint would require deleting financially '
                    'valid archived records, which is the silent '
                    'discard this revision exists to prevent.', n
                    USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """
    )
    op.execute(
        "ALTER TABLE sap_fi.line_item "
        "DROP CONSTRAINT IF EXISTS "
        "line_item_document_date_quarantine_consistent"
    )
    op.execute(
        "ALTER TABLE sap_fi.line_item "
        "DROP COLUMN IF EXISTS document_date_quarantined"
    )
    op.execute(
        "ALTER TABLE sap_fi.line_item "
        "ALTER COLUMN document_date SET NOT NULL"
    )
