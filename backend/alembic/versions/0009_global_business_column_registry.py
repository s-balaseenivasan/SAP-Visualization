"""Global Business Column Registry - normalised four-table model

Revision ID: 0009
Revises: 0008
Created: 2026-12-04

Reversibility: REVERSIBLE - new tables only, no data migration, no existing
object altered. downgrade() drops exactly what upgrade() created.
Large-table impact: none - metadata tables, one row per source column
(2,312 column instances measured across 15 datasets).

Implements docs/architecture/global-business-column-registry.md (Phase 1).

WHY FOUR TABLES AND NOT ONE
    A single table keyed (dataset_id, column_position) was designed first
    and rejected: it stores the business definition redundantly on every
    mapping row, so `Material` - measured in 11 datasets - would carry 11
    copies of one definition and diverge invisibly. It also had no stable
    identity independent of the name, no version history, and no concept of
    a source layout version, so a re-extraction with reordered columns would
    silently reuse positional mappings.

SECURITY NOTE - the inherited default privilege
    Migration 0001 runs, for every sap_config table:
        ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA sap_config
          GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sap_worker;
    The matching service runs as sap_worker. Without the explicit REVOKE
    below it would inherit UPDATE on source_column_mapping and could set
    mapping_status='APPROVED' itself - the exact bypass the approval
    requirements forbid. The grants here are column-level and deliberately
    exclude mapping_status, approval_reference and business_column_id.
    This mirrors the reasoning already recorded in revision 0008.
"""
from __future__ import annotations

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---------------------------------------------------------------- enums
    op.execute("""
    DO $$ BEGIN
        CREATE TYPE sap_config.semantic_domain AS ENUM (
            'identifier','code','text','business_date','timestamp',
            'amount','quantity','currency_code','unit_of_measure',
            'fiscal_year','fiscal_period','indicator','dq_flag','unknown');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$;

    DO $$ BEGIN
        CREATE TYPE sap_config.identifier_semantics AS ENUM (
            'not_an_identifier','leading_zeros_significant',
            'leading_zeros_stripped_at_source','opaque');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$;

    DO $$ BEGIN
        CREATE TYPE sap_config.currency_basis AS ENUM (
            'not_monetary','transaction_currency','company_currency',
            'second_local_currency','profit_centre_currency','controlling_area_currency');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$;

    DO $$ BEGIN
        CREATE TYPE sap_config.aggregation_policy AS ENUM (
            'summable','averageable','non_additive','count_only','never_aggregate');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$;

    DO $$ BEGIN
        CREATE TYPE sap_config.sensitivity_class AS ENUM (
            'public','internal','confidential','restricted');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$;

    DO $$ BEGIN
        CREATE TYPE sap_config.approval_status AS ENUM (
            'DRAFT','PROVISIONAL','PENDING','APPROVED','REJECTED','SUPERSEDED');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$;

    DO $$ BEGIN
        CREATE TYPE sap_config.mapping_confidence AS ENUM (
            'verified','high','medium','low','unknown');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$;

    DO $$ BEGIN
        CREATE TYPE sap_config.header_convention AS ENUM (
            'LABEL_ONLY','BARE_TECH','LABEL_AND_TECH','MIXED');
    EXCEPTION WHEN duplicate_object THEN NULL; END $$;
    """)

    # ------------------------------------------------- 1. business_column
    # The GLOBAL concept. Defined once; referenced by every verified mapping.
    op.execute("""
    CREATE TABLE IF NOT EXISTS sap_config.business_column (
        business_column_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),

        canonical_name        text NOT NULL,
        display_label         text NOT NULL,
        business_definition   text NOT NULL,

        semantic_domain       sap_config.semantic_domain        NOT NULL,
        native_data_type      text                              NOT NULL,
        identifier_semantics  sap_config.identifier_semantics   NOT NULL
                                  DEFAULT 'not_an_identifier',
        currency_basis        sap_config.currency_basis         NOT NULL
                                  DEFAULT 'not_monetary',
        -- the companion business column holding this amount's currency code,
        -- or this quantity's unit. An amount without one cannot be APPROVED.
        currency_column_id    uuid REFERENCES sap_config.business_column(business_column_id),
        unit_column_id        uuid REFERENCES sap_config.business_column(business_column_id),

        is_filterable         boolean NOT NULL DEFAULT true,
        is_sortable           boolean NOT NULL DEFAULT true,
        aggregation_policy    sap_config.aggregation_policy NOT NULL DEFAULT 'never_aggregate',
        sensitivity_class     sap_config.sensitivity_class  NOT NULL DEFAULT 'internal',

        approval_status       sap_config.approval_status NOT NULL DEFAULT 'DRAFT',
        approval_reference    text,
        definition_version    integer NOT NULL DEFAULT 1,
        superseded_by         uuid REFERENCES sap_config.business_column(business_column_id),

        created_at            timestamptz NOT NULL DEFAULT now(),
        updated_at            timestamptz NOT NULL DEFAULT now(),
        updated_by            text,

        -- snake_case, starts with a letter, within PostgreSQL's 63-byte limit
        CONSTRAINT business_column_name_snake
            CHECK (canonical_name ~ '^[a-z][a-z0-9_]*$'),
        CONSTRAINT business_column_name_length
            CHECK (length(canonical_name) <= 63),
        -- no positional source names (R-11) may ever become a business name
        CONSTRAINT business_column_name_not_positional
            CHECK (canonical_name !~ '_p[0-9]+$'),
        -- US spelling, per the owner's prescribed examples (cost_center)
        CONSTRAINT business_column_name_us_spelling
            CHECK (canonical_name !~ 'centre'),
        CONSTRAINT business_column_version_positive
            CHECK (definition_version >= 1),
        -- APPROVED requires an approval reference
        CONSTRAINT business_column_approved_needs_reference
            CHECK (approval_status <> 'APPROVED' OR approval_reference IS NOT NULL),
        -- an amount must declare where its currency lives; a quantity its unit
        CONSTRAINT business_column_amount_needs_currency
            CHECK (approval_status <> 'APPROVED'
                   OR semantic_domain <> 'amount'
                   OR currency_column_id IS NOT NULL),
        CONSTRAINT business_column_quantity_needs_unit
            CHECK (approval_status <> 'APPROVED'
                   OR semantic_domain <> 'quantity'
                   OR unit_column_id IS NOT NULL),
        -- a bare `amount` name is forbidden: it must state its basis
        CONSTRAINT business_column_amount_names_basis
            CHECK (semantic_domain <> 'amount' OR canonical_name <> 'amount'),
        CONSTRAINT business_column_no_self_supersede
            CHECK (superseded_by IS NULL OR superseded_by <> business_column_id)
    );

    -- Case-normalised uniqueness: Posting_Date cannot coexist with posting_date.
    CREATE UNIQUE INDEX IF NOT EXISTS business_column_canonical_name_lower_uk
        ON sap_config.business_column (lower(canonical_name));
    """)

    # ------------------------------------------ 2. source_schema_version
    # A dataset LAYOUT. A changed header creates a new version rather than
    # silently reusing positional mappings.
    op.execute("""
    CREATE TABLE IF NOT EXISTS sap_config.source_schema_version (
        source_schema_version_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),

        t_code              text    NOT NULL,
        dataset_id          text    NOT NULL,
        version_no          integer NOT NULL,

        header_convention   sap_config.header_convention NOT NULL,
        column_count        integer NOT NULL,
        -- sha256 of the normalised header row: the layout's identity
        header_fingerprint  text    NOT NULL,

        source_file_path    text    NOT NULL,
        extraction_run_id   text,
        first_seen_at       timestamptz NOT NULL DEFAULT now(),
        created_at          timestamptz NOT NULL DEFAULT now(),

        CONSTRAINT source_schema_version_no_positive CHECK (version_no >= 1),
        CONSTRAINT source_schema_version_cols_positive CHECK (column_count >= 1),
        CONSTRAINT source_schema_version_fingerprint_sha256
            CHECK (header_fingerprint ~ '^[0-9a-f]{64}$'),
        CONSTRAINT source_schema_version_uk UNIQUE (t_code, dataset_id, version_no),
        -- one layout, one row: re-reading the same header is idempotent
        CONSTRAINT source_schema_version_fingerprint_uk UNIQUE (header_fingerprint)
    );
    """)

    # ----------------------------------------- 3. source_column_mapping
    # Source identity is (schema version, column position) - NEVER the header
    # name, which is duplicated within datasets (the Q20 defect).
    op.execute("""
    CREATE TABLE IF NOT EXISTS sap_config.source_column_mapping (
        mapping_id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),

        source_schema_version_id uuid NOT NULL
            REFERENCES sap_config.source_schema_version(source_schema_version_id)
            ON DELETE RESTRICT,
        column_position          integer NOT NULL,

        original_header          text    NOT NULL,
        sap_field_name           text,            -- NULL when label-only (81.4% measured)
        source_format            text,

        -- the APPROVED concept; NULL until approved
        business_column_id       uuid
            REFERENCES sap_config.business_column(business_column_id) ON DELETE RESTRICT,
        -- what the matcher PROPOSED; writable by the matching service
        candidate_business_column_id uuid
            REFERENCES sap_config.business_column(business_column_id) ON DELETE RESTRICT,

        matched_by_rule          char(1),
        matching_evidence        jsonb   NOT NULL DEFAULT '{}'::jsonb,
        mapping_confidence       sap_config.mapping_confidence NOT NULL DEFAULT 'unknown',
        mapping_status           sap_config.approval_status    NOT NULL DEFAULT 'DRAFT',
        approval_reference       text,
        mapping_version          integer NOT NULL DEFAULT 1,

        created_at               timestamptz NOT NULL DEFAULT now(),
        updated_at               timestamptz NOT NULL DEFAULT now(),
        updated_by               text,

        CONSTRAINT source_column_mapping_position_positive CHECK (column_position >= 1),
        CONSTRAINT source_column_mapping_version_positive CHECK (mapping_version >= 1),
        CONSTRAINT source_column_mapping_rule CHECK (matched_by_rule IN ('A','B','C','D')),
        -- source identity: one row per physical column of a layout
        CONSTRAINT source_column_mapping_identity_uk
            UNIQUE (source_schema_version_id, column_position),

        -- APPROVED requires a concept, a reference, and real confidence
        CONSTRAINT source_column_mapping_approved_needs_concept
            CHECK (mapping_status <> 'APPROVED' OR business_column_id IS NOT NULL),
        CONSTRAINT source_column_mapping_approved_needs_reference
            CHECK (mapping_status <> 'APPROVED' OR approval_reference IS NOT NULL),
        CONSTRAINT source_column_mapping_approved_needs_confidence
            CHECK (mapping_status <> 'APPROVED'
                   OR mapping_confidence IN ('verified','high')),
        -- PENDING/REJECTED must NOT carry an approved concept
        CONSTRAINT source_column_mapping_unapproved_has_no_concept
            CHECK (mapping_status NOT IN ('PENDING','REJECTED','DRAFT')
                   OR business_column_id IS NULL)
    );

    CREATE INDEX IF NOT EXISTS source_column_mapping_schema_idx
        ON sap_config.source_column_mapping (source_schema_version_id);
    CREATE INDEX IF NOT EXISTS source_column_mapping_concept_idx
        ON sap_config.source_column_mapping (business_column_id)
        WHERE business_column_id IS NOT NULL;
    CREATE INDEX IF NOT EXISTS source_column_mapping_sap_field_idx
        ON sap_config.source_column_mapping (sap_field_name)
        WHERE sap_field_name IS NOT NULL;

    -- One business concept may map from MANY source fields (GJAHR and RYEAR
    -- are both fiscal_year) - so NO global unique on business_column_id.
    -- But within ONE layout a concept must not be claimed twice.
    CREATE UNIQUE INDEX IF NOT EXISTS source_column_mapping_one_concept_per_layout_uk
        ON sap_config.source_column_mapping (source_schema_version_id, business_column_id)
        WHERE business_column_id IS NOT NULL;
    """)

    # ------------------------------------------------- 4. mapping_history
    # Append-only audit. Written ONLY by trigger; no UPDATE, no DELETE.
    op.execute("""
    CREATE TABLE IF NOT EXISTS sap_config.mapping_history (
        history_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        mapping_id      uuid NOT NULL,

        from_status     sap_config.approval_status,
        to_status       sap_config.approval_status NOT NULL,
        business_column_id_before uuid,
        business_column_id_after  uuid,
        mapping_version_before    integer,
        mapping_version_after     integer,

        approval_reference text,
        changed_by      text NOT NULL DEFAULT current_user,
        changed_at      timestamptz NOT NULL DEFAULT now(),
        change_reason   text
    );

    CREATE INDEX IF NOT EXISTS mapping_history_mapping_idx
        ON sap_config.mapping_history (mapping_id, changed_at DESC);
    """)

    # ------------------------------- lifecycle + audit enforcement trigger
    op.execute("""
    -- SECURITY DEFINER JUSTIFICATION (migrate_cli verify warns and asks for
    -- one, correctly - an unjustified SECURITY DEFINER is a privilege
    -- escalation route).
    --
    -- Necessary: this trigger must INSERT into mapping_history, and every
    -- runtime role has had INSERT on that table REVOKED above so the audit
    -- trail cannot be forged. Without SECURITY DEFINER, a legitimate
    -- proposal by sap_worker would fail on the audit write, and the
    -- append-only guarantee would have to be abandoned. VERIFIED by
    -- execution: `SET ROLE sap_worker` then INSERT a mapping writes exactly
    -- one history row.
    --
    -- Contained by:
    --   * `SET search_path = pg_catalog, sap_config` - fixed, so a caller
    --     cannot shadow a referenced object with a same-named one.
    --   * it writes ONLY to mapping_history and only values derived from the
    --     row being changed; it takes no caller-supplied SQL.
    --   * it grants no new read access: it cannot be used to see a row the
    --     caller could not already see.
    CREATE OR REPLACE FUNCTION sap_config.enforce_mapping_lifecycle()
    RETURNS trigger
    LANGUAGE plpgsql
    SECURITY DEFINER
    SET search_path = pg_catalog, sap_config
    AS $$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            -- a mapping may not be born APPROVED: approval is an explicit act
            IF NEW.mapping_status = 'APPROVED' THEN
                RAISE EXCEPTION
                  'a mapping cannot be INSERTed as APPROVED; insert it as '
                  'PROVISIONAL or PENDING and approve it explicitly'
                  USING ERRCODE = 'check_violation';
            END IF;
            INSERT INTO sap_config.mapping_history
                (mapping_id, from_status, to_status,
                 business_column_id_after, mapping_version_after, approval_reference)
            VALUES (NEW.mapping_id, NULL, NEW.mapping_status,
                    NEW.business_column_id, NEW.mapping_version, NEW.approval_reference);
            RETURN NEW;
        END IF;

        -- An APPROVED mapping is immutable except via an explicit transition
        -- that bumps mapping_version. This is what stops a silent overwrite.
        IF OLD.mapping_status = 'APPROVED' THEN
            IF NEW.mapping_status = 'APPROVED'
               AND NEW.mapping_version = OLD.mapping_version
               AND (NEW.business_column_id IS DISTINCT FROM OLD.business_column_id
                    OR NEW.sap_field_name IS DISTINCT FROM OLD.sap_field_name
                    OR NEW.original_header IS DISTINCT FROM OLD.original_header
                    OR NEW.column_position IS DISTINCT FROM OLD.column_position) THEN
                RAISE EXCEPTION
                  'an APPROVED mapping cannot be silently overwritten; '
                  'supersede it with an incremented mapping_version'
                  USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.mapping_status <> 'APPROVED'
               AND NEW.mapping_version = OLD.mapping_version THEN
                RAISE EXCEPTION
                  'leaving APPROVED requires an incremented mapping_version '
                  '(was %, still %)', OLD.mapping_version, NEW.mapping_version
                  USING ERRCODE = 'check_violation';
            END IF;
        END IF;

        -- REJECTED is terminal: it must not quietly become usable again
        IF OLD.mapping_status = 'REJECTED' AND NEW.mapping_status = 'APPROVED' THEN
            RAISE EXCEPTION
              'a REJECTED mapping cannot be APPROVED directly; re-propose it'
              USING ERRCODE = 'check_violation';
        END IF;

        IF NEW.mapping_status IS DISTINCT FROM OLD.mapping_status
           OR NEW.business_column_id IS DISTINCT FROM OLD.business_column_id THEN
            INSERT INTO sap_config.mapping_history
                (mapping_id, from_status, to_status,
                 business_column_id_before, business_column_id_after,
                 mapping_version_before, mapping_version_after, approval_reference)
            VALUES (NEW.mapping_id, OLD.mapping_status, NEW.mapping_status,
                    OLD.business_column_id, NEW.business_column_id,
                    OLD.mapping_version, NEW.mapping_version, NEW.approval_reference);
        END IF;
        NEW.updated_at := now();
        RETURN NEW;
    END $$;

    DROP TRIGGER IF EXISTS trg_mapping_lifecycle ON sap_config.source_column_mapping;
    CREATE TRIGGER trg_mapping_lifecycle
        BEFORE INSERT OR UPDATE ON sap_config.source_column_mapping
        FOR EACH ROW EXECUTE FUNCTION sap_config.enforce_mapping_lifecycle();

    -- mapping_history is append-only, including for its owner.
    CREATE OR REPLACE FUNCTION sap_config.deny_history_mutation()
    RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'mapping_history is append-only; % is not permitted', TG_OP
            USING ERRCODE = 'insufficient_privilege';
    END $$;

    DROP TRIGGER IF EXISTS trg_history_append_only ON sap_config.mapping_history;
    CREATE TRIGGER trg_history_append_only
        BEFORE UPDATE OR DELETE ON sap_config.mapping_history
        FOR EACH ROW EXECUTE FUNCTION sap_config.deny_history_mutation();
    """)

    # --------------------------------- production-eligibility view (single source)
    op.execute("""
    CREATE OR REPLACE VIEW sap_config.v_production_column_mapping AS
    SELECT m.mapping_id,
           v.t_code,
           v.dataset_id,
           v.source_schema_version_id,
           m.column_position,
           m.original_header,
           m.sap_field_name,
           b.business_column_id,
           b.canonical_name,
           b.display_label,
           b.semantic_domain,
           b.native_data_type,
           b.is_filterable,
           b.is_sortable,
           b.aggregation_policy,
           b.sensitivity_class,
           m.mapping_version,
           b.definition_version
    FROM   sap_config.source_column_mapping m
    JOIN   sap_config.business_column b
              ON b.business_column_id = m.business_column_id
    JOIN   sap_config.source_schema_version v
              ON v.source_schema_version_id = m.source_schema_version_id
    WHERE  m.mapping_status  = 'APPROVED'
      AND  b.approval_status = 'APPROVED'
      AND  b.superseded_by IS NULL;

    -- MANDATORY (revision 0003): a view WITHOUT security_invoker executes as
    -- its OWNER (sap_migration), which bypasses row-level security on every
    -- table it reads. The security-posture view counts any such view as a
    -- violation. Omitting this was caught by
    -- test_provisioning.py::test_security_posture_is_clean.
    ALTER VIEW sap_config.v_production_column_mapping SET (security_invoker = true);

    COMMENT ON VIEW sap_config.v_production_column_mapping IS
      'The ONLY production-eligible mapping source. PENDING, PROVISIONAL, '
      'DRAFT and REJECTED mappings are structurally absent, so Q20/Q22/Q23 '
      'columns cannot reach a fact table, report or export.';
    """)

    # ------------------------------------------------------------- privileges
    # Migration 0001 grants sap_worker INSERT/UPDATE/DELETE on every new
    # sap_config table by default. The matching service runs as sap_worker,
    # so without this block it could approve its own proposals.
    op.execute("""
    -- approver role: the only identity that may activate a mapping
    DO $$ BEGIN
        CREATE ROLE sap_registry_approver NOLOGIN;
    EXCEPTION WHEN duplicate_object THEN NULL; END $$;

    -- strip the inherited blanket write grants
    REVOKE INSERT, UPDATE, DELETE ON sap_config.source_column_mapping
        FROM sap_worker, sap_app, sap_reporting;
    REVOKE INSERT, UPDATE, DELETE ON sap_config.business_column
        FROM sap_worker, sap_app, sap_reporting;
    REVOKE INSERT, UPDATE, DELETE ON sap_config.source_schema_version
        FROM sap_worker, sap_app, sap_reporting;
    REVOKE INSERT, UPDATE, DELETE ON sap_config.mapping_history
        FROM sap_worker, sap_app, sap_reporting;

    -- discovery (sap_worker) may record layouts and propose mappings...
    GRANT INSERT ON sap_config.source_schema_version TO sap_worker;
    GRANT INSERT ON sap_config.source_column_mapping TO sap_worker;
    -- ...and may revise ONLY its own proposal fields. mapping_status,
    -- approval_reference and business_column_id are deliberately excluded,
    -- so the matching service cannot approve anything.
    GRANT UPDATE (candidate_business_column_id, matching_evidence,
                  mapping_confidence, matched_by_rule, source_format,
                  updated_by)
        ON sap_config.source_column_mapping TO sap_worker;

    -- the approver may activate mappings and definitions
    GRANT SELECT, UPDATE ON sap_config.source_column_mapping TO sap_registry_approver;
    GRANT SELECT, INSERT, UPDATE ON sap_config.business_column TO sap_registry_approver;

    -- everyone reads; the view is what the application should use
    GRANT SELECT ON sap_config.business_column,
                    sap_config.source_schema_version,
                    sap_config.source_column_mapping,
                    sap_config.mapping_history,
                    sap_config.v_production_column_mapping
        TO sap_app, sap_reporting, sap_worker;
    """)


def downgrade() -> None:
    op.execute("""
    DROP VIEW IF EXISTS sap_config.v_production_column_mapping;
    DROP TRIGGER IF EXISTS trg_history_append_only ON sap_config.mapping_history;
    DROP TRIGGER IF EXISTS trg_mapping_lifecycle ON sap_config.source_column_mapping;
    DROP FUNCTION IF EXISTS sap_config.deny_history_mutation();
    DROP FUNCTION IF EXISTS sap_config.enforce_mapping_lifecycle();
    DROP TABLE IF EXISTS sap_config.mapping_history;
    DROP TABLE IF EXISTS sap_config.source_column_mapping;
    DROP TABLE IF EXISTS sap_config.source_schema_version;
    DROP TABLE IF EXISTS sap_config.business_column;
    DROP TYPE IF EXISTS sap_config.header_convention;
    DROP TYPE IF EXISTS sap_config.mapping_confidence;
    DROP TYPE IF EXISTS sap_config.approval_status;
    DROP TYPE IF EXISTS sap_config.sensitivity_class;
    DROP TYPE IF EXISTS sap_config.aggregation_policy;
    DROP TYPE IF EXISTS sap_config.currency_basis;
    DROP TYPE IF EXISTS sap_config.identifier_semantics;
    DROP TYPE IF EXISTS sap_config.semantic_domain;
    """)
