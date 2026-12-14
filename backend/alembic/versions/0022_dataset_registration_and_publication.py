"""Persist dataset registration and the publication lifecycle

Revision ID: 0022
Revises: 0021
Created: 2026-12-05

Reversibility: REVERSIBLE - creates new tables only; downgrade drops
                them. No existing object is altered, so no data can be
                lost by reverting.
Large-table impact: none. These are catalogue-scale tables (one row per
                dataset, one per version, a handful per import), not
                fact tables.

THE GAP, FOUND BY TRYING TO SATISFY OWNER §6 AND §7

`app/datasets/publication.py` models the lifecycle correctly -
`DatasetVersion`, a total transition table, nine publication
verifications, `VISIBLE_STATES` as a whitelist - but `PublicationLedger`
keeps all of it in a **Python dictionary**. Measured before this
revision: zero tables in any `sap_*` schema matched `%dataset%`.

Three consequences, each blocking an owner requirement:

1. Publication state did not survive the process. A dataset "published"
   by one request was unknown to the next.
2. `QuerySpec.dataset_version_id` - added so retrieval cannot return
   unpublished rows - filtered on a value **no table defined**. The
   predicate was correct and unanchored.
3. The T-Code catalogue (`app/contract/catalogue.py`) is a static dict
   with no publication state, so a T-Code whose dataset was never
   imported was still offerable. §10 forbids exactly this: *"The
   catalogue must resolve it from the actual registered and published
   dataset metadata."*

WHAT IS REGISTERED (§6)

`sap_config.dataset` is the dataset identity: T-Code, source system,
company scope, physical business table, retrieval capabilities,
historical coverage.

`sap_config.dataset_version` is one importable/publishable version:
extraction run, source manifest and checksum, **layout fingerprint**,
approved mapping version, the lifecycle state, and the nine publication
preconditions as explicit columns rather than one `is_complete` flag
(§12 of the earlier decision: *"Do not introduce a single misleading
is_complete flag."*).

`sap_config.dataset_version_history` is append-only: every transition
with its actor and reason. There is no UPDATE grant on it for any role.

WHY `published_version` IS A PARTIAL UNIQUE INDEX, NOT A FLAG

    CREATE UNIQUE INDEX ... ON dataset_version (dataset_id)
        WHERE state = 'PUBLISHED'

Two versions of one dataset cannot both be PUBLISHED - PostgreSQL
refuses it, so "which version does retrieval resolve?" has exactly one
answer and the database is what guarantees it. A boolean
`is_published` column would need application discipline to stay
single-valued, and §7 requires that *"a failed replacement dataset
cannot replace a previously published valid version"* - a constraint
enforces that under concurrency; a flag does not.

The index is deliberately NOT over `(dataset_id, state)`: that would
permit two PUBLISHED rows differing in nothing else.

AUTHORIZATION

`sap_worker` may INSERT and UPDATE versions (it runs imports) but holds
**no DELETE** on any of the three tables - mirroring the import-claim
decision in `0016`: a role that can erase its own publication history
can make an unpublished dataset look published, or hide a failed
replacement.

`sap_app` and `sap_reporting` get SELECT only. Retrieval must be able to
resolve the published version; it must never be able to change it.
"""
from __future__ import annotations

from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels = None
depends_on = None


UPGRADE_SQL = """
-- ------------------------------------------------------------------
-- Dataset identity (§6).
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sap_config.dataset (
    dataset_id              varchar(64)  PRIMARY KEY,
    t_code                  varchar(20)  NOT NULL,
    source_system           varchar(20)  NOT NULL,
    company_code            varchar(10)  NOT NULL,
    -- The physical table retrieval reads. Schema-qualified so a
    -- synthetic pilot table and a future real one cannot be confused.
    business_table          varchar(128) NOT NULL,
    title                   varchar(200) NOT NULL,
    module                  varchar(100) NOT NULL,
    -- Historical coverage, as measured. NULL means not established -
    -- never a guessed range.
    coverage_start          date,
    coverage_end            date,
    -- Retrieval capabilities, so the selection screen offers only what
    -- the dataset actually supports (§11).
    supports_date_range     boolean      NOT NULL DEFAULT false,
    supports_fiscal_period  boolean      NOT NULL DEFAULT false,
    -- Marks pilot/synthetic data so the UI can label it without
    -- inspecting table names.
    is_synthetic            boolean      NOT NULL DEFAULT false,
    created_at              timestamptz  NOT NULL DEFAULT now(),
    updated_at              timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT dataset_coverage_ordered
        CHECK (coverage_start IS NULL
               OR coverage_end IS NULL
               OR coverage_start <= coverage_end)
);

COMMENT ON TABLE sap_config.dataset IS
    'Dataset identity (owner section 6). One row per T-Code/company '
    'archive. business_table names the physical table retrieval reads.';

COMMENT ON COLUMN sap_config.dataset.coverage_start IS
    'NULL means coverage was never established. Never a guessed range: '
    'an invented coverage window would make a partial archive look '
    'complete on the selection screen.';

-- ------------------------------------------------------------------
-- One importable, publishable version (§6, §7).
-- Mirrors app/datasets/publication.py::DatasetVersion rather than
-- inventing a second model.
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sap_config.dataset_version (
    dataset_version_id       varchar(64) PRIMARY KEY,
    dataset_id               varchar(64) NOT NULL
        REFERENCES sap_config.dataset (dataset_id),

    -- Provenance. extraction_run is NOT optional: grouping source files
    -- by bare stem across runs silently discarded 6,328,349 real KE5Z
    -- rows, so a version is always scoped to its run.
    extraction_run           varchar(64)  NOT NULL,
    source_manifest          varchar(500) NOT NULL,
    source_checksum          varchar(64)  NOT NULL,
    -- Layout fingerprint: a hash of the DELIVERED header. The delivered
    -- file's own header is the only authority on its layout, so the
    -- fingerprint records what was actually verified.
    layout_fingerprint       varchar(64)  NOT NULL,
    mapping_version          varchar(64)  NOT NULL,

    state                    varchar(32)  NOT NULL DEFAULT 'REGISTERED',

    -- Publication preconditions as SEPARATE columns, never one
    -- is_complete flag. Each is independently auditable, and a NULL in
    -- reconciled means NOT MEASURED - which must never read as false.
    layout_verified          boolean      NOT NULL DEFAULT false,
    source_manifest_verified boolean      NOT NULL DEFAULT false,
    mapping_approved         boolean      NOT NULL DEFAULT false,
    quarantine_policy_approved boolean    NOT NULL DEFAULT false,
    import_acknowledged      boolean      NOT NULL DEFAULT false,
    checkpoint_consistent    boolean,
    reconciled               boolean,

    -- Measured populations. Separate counters, never merged (section 2
    -- of the earlier decision: do not combine counts of different
    -- scope).
    source_record_count      bigint,
    loaded_record_count      bigint,
    quarantined_record_count bigint,

    import_run_id            varchar(64),
    published_at             timestamptz,
    created_at               timestamptz NOT NULL DEFAULT now(),
    updated_at               timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT dataset_version_state_known CHECK (state IN (
        'REGISTERED', 'IMPORTING', 'INTERRUPTED', 'FAILED', 'LOADED',
        'VALIDATING', 'RECONCILIATION_FAILED', 'READY_FOR_APPROVAL',
        'PUBLISHED', 'SUPERSEDED'
    )),
    -- A published version must say WHEN. Publication is an authorized
    -- act and an audit needs its timestamp.
    CONSTRAINT dataset_version_published_has_time CHECK (
        state <> 'PUBLISHED' OR published_at IS NOT NULL
    ),
    CONSTRAINT dataset_version_counts_nonnegative CHECK (
        coalesce(source_record_count, 0) >= 0
        AND coalesce(loaded_record_count, 0) >= 0
        AND coalesce(quarantined_record_count, 0) >= 0
    ),
    -- One source version imports once. Scoped to the extraction run for
    -- the reason given above.
    CONSTRAINT dataset_version_source_unique
        UNIQUE (dataset_id, extraction_run, source_checksum)
);

-- AT MOST ONE published version per dataset, enforced by PostgreSQL.
-- See the module docstring for why this is an index and not a flag.
CREATE UNIQUE INDEX IF NOT EXISTS dataset_version_one_published_idx
    ON sap_config.dataset_version (dataset_id)
    WHERE state = 'PUBLISHED';

CREATE INDEX IF NOT EXISTS dataset_version_dataset_state_idx
    ON sap_config.dataset_version (dataset_id, state);

CREATE INDEX IF NOT EXISTS dataset_version_import_run_idx
    ON sap_config.dataset_version (import_run_id);

COMMENT ON INDEX sap_config.dataset_version_one_published_idx IS
    'At most one PUBLISHED version per dataset, enforced by the '
    'database. A boolean is_published column would need application '
    'discipline to stay single-valued; owner section 7 requires that a '
    'failed replacement cannot replace a published valid version, which '
    'a constraint guarantees under concurrency and a flag does not.';

COMMENT ON COLUMN sap_config.dataset_version.reconciled IS
    'NULL means NOT MEASURED, which must never be rendered as false: '
    'a boolean would report an absent measurement as "a difference was '
    'detected". Matches ReconciliationOutcome.NOT_MEASURED.';

COMMENT ON COLUMN sap_config.dataset_version.layout_fingerprint IS
    'Hash of the DELIVERED header. A column map is not proof of the '
    'delivered layout (KSB1_1885 agrees positionally at 36/130), so the '
    'fingerprint records the header that was actually verified.';

-- ------------------------------------------------------------------
-- Append-only transition history (§7).
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sap_config.dataset_version_history (
    history_id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset_version_id varchar(64) NOT NULL
        REFERENCES sap_config.dataset_version (dataset_version_id),
    from_state         varchar(32),
    to_state           varchar(32) NOT NULL,
    actor              varchar(100) NOT NULL,
    reason             text,
    recorded_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS dataset_version_history_version_idx
    ON sap_config.dataset_version_history
       (dataset_version_id, history_id);

COMMENT ON TABLE sap_config.dataset_version_history IS
    'Append-only. No role holds UPDATE or DELETE: a publication history '
    'that can be rewritten is not evidence. Mirrors the reasoning for '
    'sap_config.import_run_claim in revision 0016.';

-- ------------------------------------------------------------------
-- Grants. sap_worker runs imports; it must never be able to erase the
-- record of one.
-- ------------------------------------------------------------------
GRANT SELECT ON sap_config.dataset TO sap_app, sap_reporting, sap_worker;
GRANT SELECT ON sap_config.dataset_version
    TO sap_app, sap_reporting, sap_worker;
GRANT SELECT ON sap_config.dataset_version_history
    TO sap_app, sap_reporting, sap_worker;

GRANT INSERT, UPDATE ON sap_config.dataset TO sap_worker;
GRANT INSERT, UPDATE ON sap_config.dataset_version TO sap_worker;
-- INSERT only: history is append-only.
GRANT INSERT ON sap_config.dataset_version_history TO sap_worker;
GRANT USAGE ON SEQUENCE
    sap_config.dataset_version_history_history_id_seq TO sap_worker;
"""


DOWNGRADE_SQL = """
DROP TABLE IF EXISTS sap_config.dataset_version_history;
DROP TABLE IF EXISTS sap_config.dataset_version;
DROP TABLE IF EXISTS sap_config.dataset;
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)
