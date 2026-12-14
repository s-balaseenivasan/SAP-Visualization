"""Replace the business-column primary key with a surrogate key

Revision ID: 0021
Revises: 0020
Created: 2026-12-05

Reversibility: FORWARD-FIX-ONLY - restoring the business-column primary
                key would make legitimate historical duplicates
                unstorable again, which is the defect this corrects.
Large-table impact: adds a bigint identity column and rebuilds one
                index on the synthetic pilot table. The real fact
                schema does not exist yet, so nothing large is touched.

THE DEFECT, FOUND BY THE END-TO-END DEMONSTRATION

`sap_synthetic.fbl1n_line_item_synthetic` carried:

    PRIMARY KEY (company_code, accounting_document_number,
                 fiscal_year, line_item_number)

The §3 demonstration imports a scenario the real archive demonstrably
contains - two value-identical records sharing a business key - and the
load failed:

    duplicate key value violates unique constraint
      "fbl1n_line_item_synthetic_pkey"
    DETAIL: Key (company_code, accounting_document_number, fiscal_year,
                 line_item_number)=(6400, 0000000113, 2019, 1)
            already exists.

WHY THE CONSTRAINT IS WRONG, NOT THE DATA

This is the owner's §8 prohibition, enforced by the schema against
itself: *"Do not impose a universal business-key uniqueness constraint
across all T-Codes."* The grounds were already measured:

* The upstream extraction tool - the only place with SAP's own
  semantics in view - classifies such records `POSSIBLE_DUPLICATE_
  POSTING`, **keeps every member**, and annotates them *"legitimate in
  SAP"*. It deletes nothing.
* `EBELN` is a purchasing document, not a purchase order: `BSTYP` in
  ME2N_6400 carries `F` (1,173,726) and `L` (25,255). A key assuming
  one document type per identifier rejects 25,255 real rows.

A uniqueness constraint here does not protect data quality. It makes a
faithful archive **unimportable**, and it fails at the end of a batch,
so one duplicate pair rejects thousands of sound records with it. This
project's rule is that a source record is quarantined and reported,
never silently discarded - and a primary-key violation is neither
quarantine nor report, it is an aborted import.

WHAT REPLACES IT

* `fact_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY` - a
  surrogate key, so every row is addressable without asserting
  anything about business uniqueness.
* A **non-unique** index on the former key columns, so the lookups that
  key served stay fast.

Duplicate RELATIONSHIPS are still detected and reported - that is
`app/importer/identity.py`'s seven classifications, which classify and
never delete. Detection belongs there, where a finding can carry
evidence and a human decision; it does not belong in a constraint that
can only abort.

WHAT IS *NOT* RELAXED

Source-replay protection is untouched: `UNIQUE (source_version_key)` on
`sap_config.import_run_claim` still refuses importing the same file
version twice. That is the constraint that genuinely prevents
duplication, and it keys on IMPORT identity rather than business
values. The distinction is the whole point of §8: *"Keep source replay
protection separate from business-record duplicate detection."*
"""
from __future__ import annotations

from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels = None
depends_on = None


UPGRADE_SQL = """
ALTER TABLE sap_synthetic.fbl1n_line_item_synthetic
    DROP CONSTRAINT IF EXISTS fbl1n_line_item_synthetic_pkey;

ALTER TABLE sap_synthetic.fbl1n_line_item_synthetic
    ADD COLUMN IF NOT EXISTS fact_id bigint
        GENERATED ALWAYS AS IDENTITY;

ALTER TABLE sap_synthetic.fbl1n_line_item_synthetic
    ADD CONSTRAINT fbl1n_line_item_synthetic_pkey
        PRIMARY KEY (fact_id);

-- NON-UNIQUE. Serves the same lookups the old primary key served
-- without asserting that a business key identifies one record.
CREATE INDEX IF NOT EXISTS fbl1n_line_item_synthetic_business_key_idx
    ON sap_synthetic.fbl1n_line_item_synthetic
       (company_code, accounting_document_number, fiscal_year,
        line_item_number);

COMMENT ON COLUMN
    sap_synthetic.fbl1n_line_item_synthetic.fact_id IS
    'Surrogate key. The former primary key over (company_code, '
    'accounting_document_number, fiscal_year, line_item_number) made '
    'legitimate historical duplicates unstorable: the upstream '
    'extraction tool keeps every member of its duplicate tier, '
    'annotated "legitimate in SAP". Duplicate relationships are '
    'classified and reported by app/importer/identity.py, which never '
    'deletes - a constraint can only abort an import, which rejects '
    'thousands of sound records alongside the pair.';

COMMENT ON INDEX
    sap_synthetic.fbl1n_line_item_synthetic_business_key_idx IS
    'Deliberately NON-UNIQUE - see the fact_id comment. Source-replay '
    'protection lives on sap_config.import_run_claim '
    '(UNIQUE source_version_key) and keys on IMPORT identity, not '
    'business values.';
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    raise NotImplementedError(
        "Revision 0021 is FORWARD-FIX-ONLY and refuses to downgrade. "
        "Restoring a UNIQUE primary key over business columns would "
        "make legitimate historical duplicates unstorable and abort "
        "any batch containing one - rejecting thousands of sound "
        "records with it. Duplicate relationships are reported by "
        "app/importer/identity.py, not enforced by a constraint."
    )
