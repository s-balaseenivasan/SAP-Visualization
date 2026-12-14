"""Durable quarantine evidence and durable import counters (Q-DUR).

Revision ID: 0025
Revises: 0024

Reversibility: REVERSIBLE. The downgrade drops exactly the two tables,
two enums and the grants this upgrade creates, and nothing else. It
alters no pre-existing table, so a downgrade restores the prior state
exactly - at the cost of the evidence itself, which is why the
downgrade refuses while any run still references it.

Large-table impact: NONE at apply time. Both tables are empty on
creation and no index is built on an existing populated table. The
quarantine event table is expected to GROW large during a real import
(FBL1N_6400 carries 231 invalid date occurrences across 96 distinct
records, so evidence volume is a small fraction of record volume, but
it is per-OCCURRENCE and must be sized as such - see
docs/reports/process-recovery-evidence-2026-12-05.md).

WHAT THIS FIXES (blocker Q-DUR)
-------------------------------
Measured 2026-12-05: there was **no quarantine table in any `sap_*`
schema**. Quarantine counts lived in `LoadStats`, which is in the
worker's memory, and `import_reconciliation` is a whole-run summary
written once at the end. So a worker killed after committing batches
lost the quarantine evidence for those batches entirely, and a resumed
run's reconciliation UNDERCOUNTED quarantine for everything before the
crash.

That made the owner's §10 requirement *"no duplicated quarantine
evidence"* unverifiable in both directions, and it would have
understated the quarantine figures in the real-import approval package.

WHY ONE EVENT TABLE AND NOT A COUNTER TABLE
-------------------------------------------
A counter cannot be reconciled. The owner's §7 asks to verify "exact
field-level quarantine occurrences" AND "exact distinct affected-record
population" independently - those are different units, and deriving one
from the other is exactly the counting-unit confusion this project has
already recorded (153/231/4,056/2,183 all described different things).
One row per EVENT lets both be measured by query, and lets an
investigator reach the affected record.

WHY CLASSIFICATION IS AN ENUM AND NOT A BOOLEAN
-----------------------------------------------
§2 requires distinguishing seven outcomes, and explicitly states:
*"Valid absent values and unmapped fields must not automatically be
counted as defects."* A boolean `is_quarantined` would collapse
`VALID_ABSENT_VALUE` and `UNMAPPED_SOURCE_FIELD` into the defect count -
the precise error that made 4,056 SAP null-date sentinels look like
4,056 defects and buried the 139 that were real.

So `quarantine_classification` names the outcome, and
`counts_as_defect` is a GENERATED column derived from it, not a flag an
inserter can set independently. A caller cannot record a sentinel as a
defect even by mistake.

WHY business_column_id IS NOT A FOREIGN KEY
-------------------------------------------
Measured: `sap_config.business_column.business_column_id` is a **uuid**
with **one** row, while the importer's `FieldPolicy`/`ConvertedValue`
carry **integer** ids, and the application registry
(`app/columns/registry_seed.py`) uses `1001-1021`. The synthetic pilot
mapping uses `7000-7013`, which is **disjoint** from the registry
(verified: 0 overlap) and deliberately so - a synthetic pilot must not
masquerade as an approved registry concept.

A foreign key to `business_column` would therefore refuse every pilot
row, and minting uuids to satisfy it would FABRICATE a registry
identity. So the column is a nullable integer reference plus
`business_column_id_space`, which records WHICH id space the value
belongs to. When the real registry is wired in, the space becomes
`REGISTRY` and a check can be added in a later revision - without
having invented a join today.

WHY MALFORMED RECORDS GET A RESTRICTED SCOPE
--------------------------------------------
§3: *"For malformed or unauthorized records whose company scope cannot
be established, use a restricted administrative evidence scope. Do not
expose such records through ordinary historical retrieval."*

A record whose `company_code` failed to convert cannot be authorised by
company - there is no company to authorise against. Defaulting it to
the run's company would ASSERT an authorization fact that was never
read from the record. So `company_code` is nullable and
`evidence_scope` is `RESTRICTED` whenever it is NULL, enforced by a
CHECK rather than by application discipline.

RLS applies the same company/source predicate as the fact table, with
one addition: a `RESTRICTED` row is visible only to a session holding
the administrative evidence scope. `sap_reporting` gets no access at
all - ordinary historical reporting must not reach raw source values
(§3: *"Protect sensitive source values and raw SAP technical
metadata."*).
"""
from __future__ import annotations

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # ---------------------------------------------------------------
    # Classifications. Seven members, one per §2 outcome.
    # ---------------------------------------------------------------
    op.execute(
        """
        CREATE TYPE sap_config.quarantine_classification AS ENUM (
            'ROW_LEVEL_REJECTION',
            'FIELD_LEVEL_QUARANTINE',
            'INVALID_SOURCE_FIELD_OCCURRENCE',
            'VALID_ABSENT_VALUE',
            'UNMAPPED_SOURCE_FIELD',
            'UNPARSEABLE_VALUE',
            'MALFORMED_RECORD'
        );
        """
    )
    op.execute(
        """
        CREATE TYPE sap_config.evidence_scope AS ENUM (
            'COMPANY_SCOPED',
            'RESTRICTED'
        );
        """
    )

    # ---------------------------------------------------------------
    # The event table. One row per (record, field, classification).
    # ---------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE sap_config.import_quarantine_event (
            quarantine_event_id     bigserial PRIMARY KEY,

            -- Existing authoritative identities (§3). import_run_id
            -- carries the FK because the claim table is the one row
            -- that always exists for a run, written before any batch.
            import_run_id           varchar(64) NOT NULL
                REFERENCES sap_config.import_run_claim(import_run_id),
            dataset_id              varchar(64)  NOT NULL,
            dataset_version_id      varchar(64)  NOT NULL,
            source_file_id          varchar(128) NOT NULL,
            source_checksum         char(64)     NOT NULL,
            mapping_version         varchar(64)  NOT NULL,
            processing_policy_version varchar(64) NOT NULL,

            -- Position. LOGICAL record number, never a byte or line
            -- offset: a quoted field may contain a newline, so a
            -- physical offset does not identify a record.
            source_record_number    bigint NOT NULL
                CHECK (source_record_number >= 1),
            source_line             bigint,
            source_column_position  integer
                CHECK (source_column_position IS NULL
                       OR source_column_position >= 0),

            -- Column identity. NOT a foreign key - see the module
            -- docstring. The id space is recorded so a pilot id can
            -- never be mistaken for an approved registry concept.
            business_column_id       integer,
            business_column_id_space varchar(16) NOT NULL
                DEFAULT 'UNSPECIFIED'
                CHECK (business_column_id_space IN
                       ('REGISTRY', 'SYNTHETIC_PILOT', 'UNSPECIFIED')),
            -- The English business name, never a SAP technical name
            -- (Q17). Nullable only for an UNMAPPED_SOURCE_FIELD, which
            -- by definition has no business name yet.
            business_column_name    varchar(128),
            source_header           varchar(256),

            -- What happened.
            quarantine_classification
                sap_config.quarantine_classification NOT NULL,
            validation_reason_code  varchar(64) NOT NULL,
            applied_handling_policy varchar(64) NOT NULL,
            field_criticality       varchar(32),
            absence_kind            varchar(32),

            -- The original source value, exactly as delivered. Retained
            -- because a reconciliation dispute is settled by comparing
            -- against the exact source text, and re-reading a 7 GiB
            -- file to recover it is not a plan. The COMPLETE record is
            -- deliberately NOT duplicated (§3).
            original_source_value   text,
            original_value_length   integer
                CHECK (original_value_length IS NULL
                       OR original_value_length >= 0),

            -- Scope. NULL company means the company could not be
            -- established from the record, which is why the CHECK
            -- below forces RESTRICTED rather than letting a caller
            -- assert a company nobody read.
            company_code            varchar(10),
            source_system           varchar(32),
            evidence_scope          sap_config.evidence_scope NOT NULL,

            -- Financial contribution, where calculable. Never
            -- aggregated across currencies: a single total across
            -- currencies is not a financial figure, so the currency
            -- basis travels with the amount and a CHECK refuses an
            -- amount without one.
            financial_contribution  numeric(23,2),
            currency_code           varchar(3),
            source_currency_code    varchar(3),

            recorded_at             timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT quarantine_restricted_when_company_unknown
                CHECK (
                    (company_code IS NOT NULL
                     AND evidence_scope = 'COMPANY_SCOPED')
                    OR evidence_scope = 'RESTRICTED'
                ),
            CONSTRAINT quarantine_amount_needs_currency
                CHECK (
                    financial_contribution IS NULL
                    OR currency_code IS NOT NULL
                ),
            -- A mapped classification must name its business column.
            -- An UNMAPPED_SOURCE_FIELD must not: it has no approved
            -- English name, and inventing one is forbidden.
            CONSTRAINT quarantine_mapped_has_business_name
                CHECK (
                    (quarantine_classification
                        = 'UNMAPPED_SOURCE_FIELD'
                     AND business_column_id IS NULL)
                    OR (quarantine_classification
                        <> 'UNMAPPED_SOURCE_FIELD'
                        AND business_column_name IS NOT NULL)
                )
        );
        """
    )

    # `counts_as_defect` is GENERATED, not a column an inserter sets.
    # §2: valid absent values and unmapped fields must NOT automatically
    # count as defects. Deriving it means a caller cannot record a
    # sentinel as a defect even by mistake - the 4,056-sentinel error
    # class is structurally unavailable.
    op.execute(
        """
        ALTER TABLE sap_config.import_quarantine_event
          ADD COLUMN counts_as_defect boolean
            GENERATED ALWAYS AS (
              quarantine_classification NOT IN (
                'VALID_ABSENT_VALUE', 'UNMAPPED_SOURCE_FIELD'
              )
            ) STORED;
        """
    )

    # ---------------------------------------------------------------
    # Durable identity and replay prevention (§4).
    #
    # The identity is (dataset_version, run, source_file, record,
    # column position, classification). It distinguishes separate
    # invalid FIELDS within one record - two bad dates in record 7 are
    # two events - while a replayed batch re-inserting the same event
    # is refused by the database.
    #
    # Deliberately NOT a business key and NOT a raw-value hash (§4):
    # legitimate repeated source values exist (KE5Z's 88 rows differ in
    # one text column yet are the same business event), and independent
    # extraction runs legitimately carry identical records. The
    # extraction run is already inside dataset_version_id.
    #
    # `source_column_position` is COALESCEd to -1 so a row-level event,
    # which has no single column, participates in the constraint
    # instead of escaping it via NULL. A NULL in a unique index means
    # "always distinct", which would silently permit duplicate
    # row-level evidence.
    # ---------------------------------------------------------------
    op.execute(
        """
        CREATE UNIQUE INDEX import_quarantine_event_identity
            ON sap_config.import_quarantine_event (
                dataset_version_id,
                import_run_id,
                source_file_id,
                source_record_number,
                COALESCE(source_column_position, -1),
                quarantine_classification
            );
        """
    )
    op.execute(
        """
        CREATE INDEX import_quarantine_event_by_run
            ON sap_config.import_quarantine_event
               (import_run_id, quarantine_classification);
        """
    )
    op.execute(
        """
        CREATE INDEX import_quarantine_event_by_reason
            ON sap_config.import_quarantine_event
               (import_run_id, validation_reason_code);
        """
    )
    op.execute(
        """
        CREATE INDEX import_quarantine_event_by_record
            ON sap_config.import_quarantine_event
               (import_run_id, source_record_number);
        """
    )

    # ---------------------------------------------------------------
    # Durable per-run counters (§6). Separate counting UNITS, because
    # this project has already recorded how easily they are conflated.
    #
    # Written inside the batch transaction, so they are authoritative
    # rather than a display of in-memory state (§5: *"Do not make
    # in-memory LoadStats the authoritative source for committed import
    # totals."*)
    # ---------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE sap_config.import_counter (
            import_run_id varchar(64) PRIMARY KEY
                REFERENCES sap_config.import_run_claim(import_run_id),

            -- §6's ten units, named unambiguously in English.
            -- `source_records_processed` is the unambiguous name for
            -- what `import_run_claim.records_committed` has always
            -- meant: LOGICAL source records consumed, accepted and
            -- rejected alike. The applied column is NOT renamed; this
            -- is the compatible companion the owner asked for.
            source_records_processed      bigint NOT NULL DEFAULT 0,
            accepted_clean_records        bigint NOT NULL DEFAULT 0,
            accepted_with_field_issues    bigint NOT NULL DEFAULT 0,
            row_level_rejected_records    bigint NOT NULL DEFAULT 0,
            invalid_field_occurrences     bigint NOT NULL DEFAULT 0,
            distinct_affected_records     bigint NOT NULL DEFAULT 0,
            loaded_business_records       bigint NOT NULL DEFAULT 0,
            valid_absent_values           bigint NOT NULL DEFAULT 0,
            prevented_source_replays      bigint NOT NULL DEFAULT 0,
            committed_record_checkpoint   bigint NOT NULL DEFAULT 0,

            batches_committed             bigint NOT NULL DEFAULT 0,
            updated_at timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT import_counter_non_negative CHECK (
                source_records_processed   >= 0
                AND accepted_clean_records     >= 0
                AND accepted_with_field_issues >= 0
                AND row_level_rejected_records >= 0
                AND invalid_field_occurrences  >= 0
                AND distinct_affected_records  >= 0
                AND loaded_business_records    >= 0
                AND valid_absent_values        >= 0
                AND prevented_source_replays   >= 0
                AND committed_record_checkpoint >= 0
                AND batches_committed          >= 0
            ),
            -- Every processed record lands in exactly one bucket. This
            -- is a COUNTING identity, not a financial reconciliation,
            -- and it is enforced rather than merely reported: a counter
            -- set that does not add up is how a silently discarded
            -- record hides.
            CONSTRAINT import_counter_records_accounted_for CHECK (
                source_records_processed =
                    accepted_clean_records
                    + accepted_with_field_issues
                    + row_level_rejected_records
            ),
            -- Loaded rows are exactly the accepted ones. A row-level
            -- rejection is never loaded.
            CONSTRAINT import_counter_loaded_equals_accepted CHECK (
                loaded_business_records =
                    accepted_clean_records + accepted_with_field_issues
            ),
            -- The checkpoint advances over committed REJECTED records
            -- as well as accepted ones (§6), so it equals the records
            -- processed - never the rows loaded. Enforcing this makes
            -- the resume arithmetic a database invariant instead of a
            -- convention.
            CONSTRAINT import_counter_checkpoint_counts_all CHECK (
                committed_record_checkpoint = source_records_processed
            ),
            -- An affected record carries at least one occurrence, and
            -- never more distinct records than occurrences.
            CONSTRAINT import_counter_affected_within_occurrences CHECK (
                distinct_affected_records <= invalid_field_occurrences
            )
        );
        """
    )

    # ---------------------------------------------------------------
    # RLS. The same company/source predicate as the fact table, plus
    # the administrative evidence scope for RESTRICTED rows.
    #
    # FORCE, so the table owner is subject to it too: the fact table
    # already proved that `relrowsecurity` without
    # `relforcerowsecurity` leaves the owner exempt.
    # ---------------------------------------------------------------
    op.execute(
        """
        ALTER TABLE sap_config.import_quarantine_event
            ENABLE ROW LEVEL SECURITY;
        ALTER TABLE sap_config.import_quarantine_event
            FORCE ROW LEVEL SECURITY;
        """
    )
    op.execute(
        """
        CREATE POLICY p_quarantine_company_source
            ON sap_config.import_quarantine_event
            FOR SELECT
            USING (
                evidence_scope = 'COMPANY_SCOPED'
                AND company_code = ANY (
                    string_to_array(
                        current_setting('app.company_codes', true), ','
                    )
                )
                AND (
                    source_system IS NULL
                    OR source_system = ANY (
                        string_to_array(
                            current_setting('app.source_systems', true),
                            ','
                        )
                    )
                )
            );
        """
    )
    # A RESTRICTED row needs the administrative evidence scope. A
    # session without it sees nothing, whatever its company grants:
    # a malformed record's company was never established, so no
    # company grant can authorise it.
    op.execute(
        """
        CREATE POLICY p_quarantine_restricted_evidence
            ON sap_config.import_quarantine_event
            FOR SELECT
            USING (
                evidence_scope = 'RESTRICTED'
                AND coalesce(
                    current_setting(
                        'app.restricted_evidence', true
                    ), 'off'
                ) = 'on'
            );
        """
    )
    # The worker inserts its own run's evidence. WITH CHECK repeats the
    # company predicate, so a worker cannot write evidence outside its
    # scope - authorization that holds on read but not on write is not
    # authorization.
    op.execute(
        """
        CREATE POLICY p_quarantine_worker_insert
            ON sap_config.import_quarantine_event
            FOR INSERT
            WITH CHECK (
                evidence_scope = 'RESTRICTED'
                OR company_code = ANY (
                    string_to_array(
                        current_setting('app.company_codes', true), ','
                    )
                )
            );
        """
    )

    # ---------------------------------------------------------------
    # Grants.
    #
    # `sap_reporting` gets NOTHING on the event table: ordinary
    # historical reporting must not reach raw source values (§3). It
    # may read the aggregate counters, which carry no source data.
    #
    # No role gets DELETE or UPDATE on the event table. Evidence is
    # append-only by GRANT, which is how `audit_event` already
    # satisfies the tamper requirement - a role that can erase its own
    # quarantine evidence can make a lossy import look clean.
    # ---------------------------------------------------------------
    op.execute(
        """
        GRANT SELECT, INSERT ON sap_config.import_quarantine_event
            TO sap_worker;
        GRANT SELECT ON sap_config.import_quarantine_event TO sap_app;
        GRANT USAGE ON SEQUENCE
            sap_config.import_quarantine_event_quarantine_event_id_seq
            TO sap_worker;

        GRANT SELECT, INSERT, UPDATE ON sap_config.import_counter
            TO sap_worker;
        GRANT SELECT ON sap_config.import_counter
            TO sap_app, sap_reporting;
        """
    )

    # A documented clarification of the legacy column's meaning (§6),
    # recorded in the database rather than only in prose so the next
    # reader of the schema finds it.
    op.execute(
        """
        COMMENT ON COLUMN sap_config.import_run_claim.records_committed
        IS 'LOGICAL SOURCE RECORDS CONSUMED - not business rows '
           'loaded. Includes row-level rejected records, because the '
           'resume cursor must skip a record already judged. Measured '
           'example: a 21-record source leaves records_committed=21 '
           'and 20 rows in the fact table. The unambiguous English '
           'name is sap_config.import_counter.'
           'source_records_processed; this column is retained '
           'unrenamed because it belongs to an applied migration.';
        """
    )


def downgrade() -> None:
    # Refuse while evidence exists. A downgrade that silently destroyed
    # quarantine evidence would recreate blocker Q-DUR without saying
    # so - and the project forbids silently discarding source findings.
    op.execute(
        """
        DO $$
        DECLARE n bigint;
        BEGIN
            SELECT count(*) INTO n
              FROM sap_config.import_quarantine_event;
            IF n > 0 THEN
                RAISE EXCEPTION
                    'refusing to downgrade: % quarantine event(s) '
                    'would be destroyed. Quarantine evidence is the '
                    'record of what the import did not load; export '
                    'it deliberately before removing the schema.', n;
            END IF;
        END $$;
        """
    )
    op.execute("DROP TABLE IF EXISTS sap_config.import_counter;")
    op.execute(
        "DROP TABLE IF EXISTS sap_config.import_quarantine_event;"
    )
    op.execute("DROP TYPE IF EXISTS sap_config.evidence_scope;")
    op.execute(
        "DROP TYPE IF EXISTS sap_config.quarantine_classification;"
    )
    op.execute(
        "COMMENT ON COLUMN "
        "sap_config.import_run_claim.records_committed IS NULL;"
    )
