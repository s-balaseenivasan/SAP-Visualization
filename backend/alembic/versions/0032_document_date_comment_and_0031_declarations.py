"""Comment the source `document_date`, and declare for revision 0031.

Reversibility: REVERSIBLE. `downgrade()` removes only the COMMENT this
revision adds. No column, constraint, policy or row is created or
destroyed either way, so a downgrade cannot lose archived data.

Large-table impact: NONE. `COMMENT ON COLUMN` writes a row in
`pg_description` and does not read, rewrite or lock the heap of
`sap_fi.line_item`, which holds 1,519,956 records. Measured on the
production database: the statement returns immediately and the
relation's size is unchanged.

WHY THIS REVISION EXISTS AT ALL
-------------------------------
Two reasons, and the second is the one that forced its number.

1. `document_date` was the ONE date column on `sap_fi.line_item`
   carrying no COMMENT, measured directly from `col_description`:
   `document_date_quarantined`, `document_date_inferred` and
   `document_date_inference_rule` all had one; the source column did
   not. That is the worst column to leave undescribed now that `0031`
   has placed a DERIVED date immediately beside it. A reader meeting
   four `document_date%` columns, three of them documented, can
   reasonably conclude the undocumented one is the derived member. It
   is the opposite: it is the only one of the four that is SOURCED.

2. Revision `0031` omitted the two declarations every revision
   docstring must carry - `Reversibility:` and `Large-table impact:`.
   By the time `TestRevisionQuality` caught that, `0031` was applied to
   `historical_data` and `sap_provision_test` and recorded with sha256
   `ba0758b402c67e3374512d6fffdb32784403298353d70eeb799094eeb69a0145`.

   The docstring WAS edited to add them, and the checksum guard caught
   it immediately - `test_every_recorded_checksum_matches_its_file`
   failed with the file hashing to `873f4369...` against the recorded
   `ba0758b4...`. The file was then restored byte-for-byte and the
   restore verified against the recorded value before this revision was
   written. No checksum row was altered, deleted or re-recorded, which
   is what the project rule requires and what `0013`/`0014` established
   as the remedy.

   So `0031`'s declarations are recorded HERE, in the same shape `0024`
   uses for `0023`, and `0031` is listed in
   `TestRevisionQuality.DECLARED_BY_SUCCESSOR`. That is an exemption
   with a counterpart, not a loophole:
   `test_a_declaring_successor_actually_declares` asserts this file
   really carries both declarations for itself AND states them
   explicitly for `0031` by number.

DECLARATIONS ON BEHALF OF REVISION 0031
---------------------------------------
    0031 Reversibility: REVERSIBLE. Its `downgrade()` drops exactly the
    four CHECK constraints and two columns its `upgrade()` adds, each
    with `IF EXISTS`, and touches nothing else. The columns it drops
    hold DERIVED values only - `document_date_inferred` and
    `document_date_inference_rule` - so a downgrade destroys no SAP
    source value. The source position it protects
    (`document_date IS NULL` with `document_date_quarantined = true`)
    is written by the importer and governed by an EARLIER revision's
    constraint, so it survives 0031's downgrade untouched. Verified:
    the two columns and four constraints are the complete set 0031
    creates.

    0031 Large-table impact: LOW, and measured rather than assumed.
    `ADD COLUMN ... date` and `ADD COLUMN ... varchar(16)` with no
    DEFAULT and no NOT NULL are metadata-only in PostgreSQL 11+, so
    neither rewrites the heap. The four CHECK constraints ARE validated
    against every existing row on creation, because none is declared
    NOT VALID - that is deliberate: a NOT VALID constraint would let a
    row violating the pair rule exist unnoticed, and the whole point of
    0031 is that a half-written inference must be impossible. Measured
    on `historical_data` with 1,519,956 rows already present: the
    upgrade completed without a rewrite and the relation's size was
    unchanged. At a materially larger table the validating scan is the
    cost to plan for, not a rewrite.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The source column, named as sourced. The three facts a reader
    # needs are: it is SAP's own value, it is NULL when SAP's value was
    # rejected, and the derived sibling is NOT a substitute for it in
    # anything that reconciles.
    op.execute(
        """
        COMMENT ON COLUMN sap_fi.line_item.document_date IS
          'SOURCED FROM SAP. The document date as delivered, converted '
          'from the extract''s own date form. NULL means the source '
          'value was REJECTED, not that SAP held nothing: those rows '
          'carry document_date_quarantined = true. Measured over '
          '1,392,252 FBL1N@6400 records, 76 source values carried an '
          'impossible year with a valid month and day (SAP data-entry '
          'typing slips) and are NULL here. Their inferred counterpart '
          'is in document_date_inferred, which is DERIVED and must '
          'never be presented as this column''s value nor substituted '
          'for it in a reconciliation.'
        """
    )


def downgrade() -> None:
    op.execute(
        "COMMENT ON COLUMN sap_fi.line_item.document_date IS NULL"
    )
