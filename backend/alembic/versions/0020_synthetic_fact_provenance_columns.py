"""Add import provenance columns to the synthetic fact table

Revision ID: 0020
Revises: 0019
Created: 2026-12-05

Reversibility: REVERSIBLE - drops exactly the four columns it adds.
                They carry provenance, not business values, so dropping
                them loses no historical record content.
Large-table impact: ALTER TABLE ADD COLUMN with no DEFAULT is a
                catalogue-only change in PostgreSQL 11+, so this does
                not rewrite the table. The index is built on a table
                holding only synthetic pilot rows.

THE GAP, FOUND WHILE TRYING TO PROVE SOMETHING

`sap_synthetic.fbl1n_line_item_synthetic` carried **only business
columns** - measured from `information_schema`, 19 columns, none of them
provenance. `LoadTarget` has required `dataset_version_id`,
`mapping_version`, `source_file_id` and `import_run_id` since C5, and
validates that all four are non-empty, but they were never persisted
with the rows.

Two owner requirements are unsatisfiable without them:

* §3: *"Prove that records displayed in the browser originate from that
  exact import run."* There is nothing in a row to prove it with.
* §7: reconciliation must measure *"the intended dataset version"* and
  *"the intended import scope"*. `measure_database_totals` already
  filters on `dataset_version_id` and `import_run_id` - against a table
  that had neither, so it could only ever have been pointed at a
  different table.

The C5 integration tests scoped their counts by document-number prefix
instead. That was adequate for C5's claims about COPY and rollback, and
it is NOT adequate for a provenance claim: a document number is business
data, and two import runs of the same source carry the same ones.

WHY NOT NULLABLE-AND-FORGOTTEN

The columns are added nullable because existing synthetic rows predate
them and this project does not fabricate values for historical records -
not even synthetic ones, since a test fixture that quietly acquires a
made-up provenance is indistinguishable from a real one that did.

New rows get them from `LoadTarget`, which already requires them. A
later revision may add NOT NULL once the pilot table is reloaded; doing
it here would mean inventing provenance for the rows already present.

THE INDEX

`(dataset_version_id, import_run_id)` supports exactly the predicate
`measure_database_totals` and the retrieval scope use. Without it,
reconciliation over a published version is a sequential scan of the
whole fact table.
"""
from __future__ import annotations

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels = None
depends_on = None


UPGRADE_SQL = """
ALTER TABLE sap_synthetic.fbl1n_line_item_synthetic
    ADD COLUMN IF NOT EXISTS dataset_version_id varchar(64),
    ADD COLUMN IF NOT EXISTS import_run_id      varchar(64),
    ADD COLUMN IF NOT EXISTS source_file_id     varchar(64),
    ADD COLUMN IF NOT EXISTS mapping_version    varchar(64);

COMMENT ON COLUMN
    sap_synthetic.fbl1n_line_item_synthetic.dataset_version_id IS
    'Which published dataset version this row belongs to. Retrieval, '
    'counts, totals and exports all resolve the same value, so a '
    'partially imported or superseded version cannot leak into a '
    'report.';

COMMENT ON COLUMN
    sap_synthetic.fbl1n_line_item_synthetic.import_run_id IS
    'The import run that loaded this row. Required to prove a record '
    'displayed in the browser came from a specific run: a document '
    'number cannot, because two runs of the same source carry the '
    'same ones.';

COMMENT ON COLUMN
    sap_synthetic.fbl1n_line_item_synthetic.source_file_id IS
    'The source file version this row was parsed from. Scoped to its '
    'extraction run - the measured KE5Z case has one filename in three '
    'places across two runs.';

COMMENT ON COLUMN
    sap_synthetic.fbl1n_line_item_synthetic.mapping_version IS
    'The approved mapping version in force when this row was loaded. A '
    'change here is a different import, not a continuation.';

CREATE INDEX IF NOT EXISTS fbl1n_line_item_synthetic_provenance_idx
    ON sap_synthetic.fbl1n_line_item_synthetic
       (dataset_version_id, import_run_id);
"""


DOWNGRADE_SQL = """
DROP INDEX IF EXISTS
    sap_synthetic.fbl1n_line_item_synthetic_provenance_idx;

ALTER TABLE sap_synthetic.fbl1n_line_item_synthetic
    DROP COLUMN IF EXISTS mapping_version,
    DROP COLUMN IF EXISTS source_file_id,
    DROP COLUMN IF EXISTS import_run_id,
    DROP COLUMN IF EXISTS dataset_version_id;
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)
