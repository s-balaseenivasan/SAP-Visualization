"""Durable import claims, checkpoints and reconciliation evidence

Revision ID: 0016
Revises: 0015
Created: 2026-12-05

Reversibility: REVERSIBLE - creates new tables in sap_config only; the
                downgrade drops exactly what the upgrade created and
                touches no business data.
Large-table impact: none - metadata tables, one row per import run.

WHY THESE TABLES EXIST

Phase D2/D9 require that *"the same authorized source version must not be
imported simultaneously by multiple workers"* and explicitly forbid
relying on an in-memory Python lock. An in-process lock protects one
process; imports run as separate workers, so the only thing that can
actually refuse a second claim is the database.

`import_run_claim` therefore carries a UNIQUE constraint on
`source_version_key`. That is the enforcement - not the application code
that checks before inserting, which always has a race between the check
and the insert. Two workers racing both run the INSERT; exactly one
succeeds and the other gets a unique violation, with no window in
between.

WHY THERE IS A FENCING TOKEN

A worker can die while holding a claim, so a lapsed lease must be
recoverable or a source version stays locked forever. But a "dead" worker
may only be paused - it can wake after its lease was taken over and keep
writing. `fencing_token` increments on every takeover, and a writer whose
token is behind the recorded one is refused. Lease expiry alone cannot
give that guarantee: it is a timeout, and a timeout cannot distinguish a
dead worker from a slow one.

WHY THE CHECKPOINT LIVES WITH THE CLAIM

`records_committed` is in the same row as the claim and is written in the
SAME transaction as the records it counts (§7: *"A checkpoint must never
advance before the associated records are committed"*). Splitting them
into two tables would allow a commit ordering where one advances without
the other.

WHY `records_committed` IS A LOGICAL RECORD COUNT

Not a byte or line offset. Measured: a quoted CSV field may contain a
newline, so `splitlines()` on a 4-line file with one multiline field
reports 3 data rows where there are 2. A physical offset does not
identify a record, and §7 forbids using one.

SECURITY

The tables live in `sap_config`, which already holds migration metadata
and is protected by 0008. `sap_worker` gets only SELECT/INSERT/UPDATE on
the claim table - never DELETE, so an import run's history cannot be
erased by the role that creates it. `sap_app` and `sap_reporting` get
SELECT only: retrieval needs to know which dataset version is published,
and must not be able to alter a claim.
"""
from __future__ import annotations

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels = None
depends_on = None


UPGRADE_SQL = """
-- ---------------------------------------------------------------------
-- Import run claims. One row per attempted import of a source version.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sap_config.import_run_claim (
    import_run_id        varchar(64)  PRIMARY KEY,

    -- THE concurrency control. Two workers submitting the same source
    -- version both attempt this INSERT; the constraint refuses one.
    source_version_key   char(64)     NOT NULL UNIQUE,

    -- Identity components, stored separately so a claim can be
    -- explained and queried without recomputing the digest.
    dataset_id           varchar(64)  NOT NULL,
    extraction_run       varchar(128) NOT NULL,
    relative_path        text         NOT NULL,
    content_sha256       char(64)     NOT NULL,
    mapping_version      varchar(64)  NOT NULL,
    layout_fingerprint   varchar(128) NOT NULL,

    -- Ownership and liveness.
    worker_id            varchar(128) NOT NULL,
    fencing_token        bigint       NOT NULL DEFAULT 1
                             CHECK (fencing_token >= 1),
    claimed_at           timestamptz  NOT NULL DEFAULT now(),
    heartbeat_at         timestamptz  NOT NULL DEFAULT now(),
    lease_expires_at     timestamptz  NOT NULL,

    -- Lifecycle. The ten states are D4's, enumerated here so a row
    -- cannot hold a state the application does not recognise.
    state                varchar(32)  NOT NULL DEFAULT 'IMPORTING'
        CHECK (state IN (
            'REGISTERED', 'IMPORTING', 'INTERRUPTED', 'FAILED',
            'LOADED', 'VALIDATING', 'RECONCILIATION_FAILED',
            'READY_FOR_APPROVAL', 'PUBLISHED', 'SUPERSEDED'
        )),

    -- Durable checkpoint, in LOGICAL records. Written in the same
    -- transaction as the records it counts.
    records_committed    bigint       NOT NULL DEFAULT 0
                             CHECK (records_committed >= 0),
    batches_committed    bigint       NOT NULL DEFAULT 0
                             CHECK (batches_committed >= 0),

    -- Set only when the worker acknowledged the final commit. A run
    -- whose records are committed but which died before acknowledging
    -- is distinguishable from one that finished cleanly (section 7).
    acknowledged_at      timestamptz,

    note                 text,

    CHECK (lease_expires_at >= claimed_at),
    CHECK (heartbeat_at >= claimed_at)
);

COMMENT ON TABLE sap_config.import_run_claim IS
    'One row per import attempt. UNIQUE(source_version_key) is the '
    'concurrency control: an in-memory lock cannot refuse a second '
    'worker in another process.';

COMMENT ON COLUMN sap_config.import_run_claim.fencing_token IS
    'Incremented on lease takeover. A paused worker that wakes after '
    'takeover carries a stale token and is refused; lease expiry alone '
    'cannot tell a dead worker from a slow one.';

COMMENT ON COLUMN sap_config.import_run_claim.records_committed IS
    'LOGICAL source records, never a byte or line offset: a quoted '
    'field may contain a newline, so a physical offset does not '
    'identify a record.';

CREATE INDEX IF NOT EXISTS import_run_claim_dataset_idx
    ON sap_config.import_run_claim (dataset_id, state);

CREATE INDEX IF NOT EXISTS import_run_claim_lease_idx
    ON sap_config.import_run_claim (lease_expires_at)
    WHERE state IN ('IMPORTING', 'INTERRUPTED');

-- ---------------------------------------------------------------------
-- Reconciliation evidence. One row per import run, written after the
-- load so a publication decision cites measurements, not recollection.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sap_config.import_reconciliation (
    import_run_id        varchar(64)  PRIMARY KEY
        REFERENCES sap_config.import_run_claim (import_run_id),

    -- Mutually exclusive record counters (section 10).
    source_records           bigint NOT NULL CHECK (source_records >= 0),
    accepted_clean           bigint NOT NULL CHECK (accepted_clean >= 0),
    accepted_with_quarantine bigint NOT NULL
                                 CHECK (accepted_with_quarantine >= 0),
    rejected_row_level       bigint NOT NULL
                                 CHECK (rejected_row_level >= 0),
    malformed_records        bigint NOT NULL DEFAULT 0
                                 CHECK (malformed_records >= 0),
    excluded_by_selection    bigint NOT NULL DEFAULT 0
                                 CHECK (excluded_by_selection >= 0),

    -- Measured INDEPENDENTLY by querying the database, never copied
    -- from the parser's own count (section 10).
    loaded_records           bigint NOT NULL CHECK (loaded_records >= 0),

    -- Exact decimals. numeric, never float: past 2^53 cents a float is
    -- not exactly representable and repr() still round-trips, so the
    -- naive check passes while the value is wrong.
    source_amount_total      numeric(23,2),
    accepted_amount_total    numeric(23,2),
    rejected_amount_total    numeric(23,2),
    loaded_amount_total      numeric(23,2),
    amount_business_column   varchar(64),

    unparseable_amounts     bigint NOT NULL DEFAULT 0
                                CHECK (unparseable_amounts >= 0),

    reconciled              boolean NOT NULL,
    difference_detail       text,
    measured_at             timestamptz NOT NULL DEFAULT now(),

    -- A reconciliation that claims to balance must actually balance.
    -- Enforced here so a wrong verdict cannot be stored at all.
    CHECK (
        NOT reconciled
        OR (source_records = accepted_clean
                             + accepted_with_quarantine
                             + rejected_row_level
                             + malformed_records
            AND loaded_records = accepted_clean
                                 + accepted_with_quarantine)
    ),
    CHECK (reconciled OR difference_detail IS NOT NULL)
);

COMMENT ON TABLE sap_config.import_reconciliation IS
    'Per-run reconciliation evidence. The CHECK constraint makes a '
    'reconciled=true row that does not balance unstorable.';

-- Per-currency totals. A single aggregate over mixed currencies is a
-- misleading number: measured, FBL1N_6400 carries 15 document
-- currencies, so sum(wrshb) across them has no financial meaning.
CREATE TABLE IF NOT EXISTS sap_config.import_currency_total (
    import_run_id        varchar(64)  NOT NULL
        REFERENCES sap_config.import_reconciliation (import_run_id)
        ON DELETE CASCADE,
    -- ISO 4217 reporting code (Q19). RMB is normalised to CNY for
    -- reporting; the original code is preserved alongside it.
    currency_code        varchar(3)   NOT NULL,
    source_currency_code varchar(10)  NOT NULL,
    record_count         bigint       NOT NULL CHECK (record_count >= 0),
    amount_total         numeric(23,2) NOT NULL,
    PRIMARY KEY (import_run_id, currency_code, source_currency_code)
);

COMMENT ON COLUMN sap_config.import_currency_total.source_currency_code IS
    'Preserved unchanged (Q19). RMB and CNY both occur for the same '
    'currency in FBL1N_6400; no monetary conversion is performed.';

-- ---------------------------------------------------------------------
-- Duplicate findings. Reported, never acted on: nothing in this schema
-- deletes a business record.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sap_config.import_duplicate_finding (
    finding_id       bigserial    PRIMARY KEY,
    import_run_id    varchar(64)  NOT NULL
        REFERENCES sap_config.import_run_claim (import_run_id),
    duplicate_class  varchar(48)  NOT NULL
        CHECK (duplicate_class IN (
            'EXACT_SOURCE_REPLAY',
            'DUPLICATE_SOURCE_REPRESENTATION',
            'SAME_KEY_OTHER_VALUES',
            'POSSIBLE_DUPLICATE_POSTING',
            'LEGITIMATE_DUPLICATE_VALUES',
            'SUPERSEDED_EXTRACTION',
            'UNRESOLVED_DUPLICATE_RELATIONSHIP'
        )),
    business_key     text         NOT NULL,
    record_numbers   bigint[]     NOT NULL
        CHECK (array_length(record_numbers, 1) >= 2),
    detail           text         NOT NULL,
    recorded_at      timestamptz  NOT NULL DEFAULT now()
);

COMMENT ON TABLE sap_config.import_duplicate_finding IS
    'Duplicate classifications are evidence for a human decision. No '
    'row here causes a record to be dropped: the upstream extraction '
    'tool keeps every member of both duplicate tiers.';

-- ---------------------------------------------------------------------
-- Grants. Least privilege, and deliberately no DELETE for the worker:
-- the role that creates import history must not be able to erase it.
-- ---------------------------------------------------------------------
GRANT SELECT, INSERT, UPDATE ON sap_config.import_run_claim TO sap_worker;
GRANT SELECT, INSERT, UPDATE ON sap_config.import_reconciliation
    TO sap_worker;
GRANT SELECT, INSERT, UPDATE, DELETE ON sap_config.import_currency_total
    TO sap_worker;
GRANT SELECT, INSERT ON sap_config.import_duplicate_finding TO sap_worker;
GRANT USAGE, SELECT ON SEQUENCE
    sap_config.import_duplicate_finding_finding_id_seq TO sap_worker;

GRANT SELECT ON sap_config.import_run_claim TO sap_app, sap_reporting;
GRANT SELECT ON sap_config.import_reconciliation TO sap_app, sap_reporting;
GRANT SELECT ON sap_config.import_currency_total TO sap_app, sap_reporting;

REVOKE ALL ON sap_config.import_run_claim FROM PUBLIC;
REVOKE ALL ON sap_config.import_reconciliation FROM PUBLIC;
REVOKE ALL ON sap_config.import_currency_total FROM PUBLIC;
REVOKE ALL ON sap_config.import_duplicate_finding FROM PUBLIC;
"""


DOWNGRADE_SQL = """
DROP TABLE IF EXISTS sap_config.import_duplicate_finding;
DROP TABLE IF EXISTS sap_config.import_currency_total;
DROP TABLE IF EXISTS sap_config.import_reconciliation;
DROP TABLE IF EXISTS sap_config.import_run_claim;
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)
