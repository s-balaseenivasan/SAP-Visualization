"""Local authentication tables and the FBL1N synthetic pilot fact table

Revision ID: 0010
Revises: 0009
Created: 2026-12-05

Reversibility: REVERSIBLE - new schema and new tables only. No existing
object is altered and no data is migrated. downgrade() drops exactly what
upgrade() created.
Large-table impact: none. The auth tables hold tens of rows; the synthetic
pilot table holds generated development rows only.

WHY A SECOND RLS HELPER
    `sap_config.apply_fact_rls` (revision 0002) requires the scope columns
    to be named `bukrs` and `source_system`. That was right for the
    configuration tables it was written for, but it cannot be used on a
    business fact table any more, because owner instruction 2026-12-05
    section 9 is explicit:

        "Do not merely rename frontend headers while retaining SAP
         technical names in newly created business fact tables."

    `bukrs` is in `SAP_TECHNICAL_FIELD_NAMES`, so a new fact table must
    carry `company_code`. Rather than weaken Q17 or hand-write a policy
    per table (which is how one table ends up without one), this revision
    adds `sap_config.apply_business_fact_rls`, the same template keyed on
    the English column names. The original helper is left untouched so the
    existing configuration tables keep working.

    Both helpers emit FORCE ROW LEVEL SECURITY, so the table owner is not
    exempt either - that is the property R-03/R-52 depend on.

WHY THE PILOT TABLE IS NAMED `_synthetic`
    Owner instruction section 9: "Clearly distinguish synthetic
    development records from real historical data." The suffix is in the
    table name itself, so a query against it is self-identifying in a log,
    an EXPLAIN plan and a stack trace - not only in the UI that renders it.

NO REAL MAPPINGS ARE ACTIVATED HERE
    Every column below is an approved English business name bound to a
    SYNTHETIC fixture. No real SAP source mapping is created, and the
    unresolved vendor pair (Q20) is deliberately ABSENT: FBL1N@6400 may
    not expose a vendor column.
"""
from __future__ import annotations

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels = None
depends_on = None


UPGRADE_SQL = """
CREATE SCHEMA IF NOT EXISTS sap_auth;

-- ---------------------------------------------------------------- roles --
DO $$ BEGIN
    CREATE TYPE sap_auth.user_role AS ENUM
        ('VIEWER','ANALYST','ADMINISTRATOR');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- ------------------------------------------------------------- accounts --
CREATE TABLE IF NOT EXISTS sap_auth.user_account (
    user_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    username        varchar(64)  NOT NULL UNIQUE,
    -- Argon2id encoded hash. Length is generous: the encoded form carries
    -- the parameters, so a future cost increase must not need a migration.
    password_hash   text         NOT NULL,
    display_name    varchar(128) NOT NULL,
    is_active       boolean      NOT NULL DEFAULT true,
    failed_attempts integer      NOT NULL DEFAULT 0,
    locked_until    timestamptz,
    created_at      timestamptz  NOT NULL DEFAULT now(),
    updated_at      timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT username_not_blank CHECK (btrim(username) <> ''),
    CONSTRAINT failed_attempts_non_negative CHECK (failed_attempts >= 0)
);

COMMENT ON COLUMN sap_auth.user_account.password_hash IS
    'Argon2id encoded hash. Never logged, never returned by any API.';

-- Grants are explicit per table. A single role grant on the schema would
-- let the application UPDATE its own permission rows.
CREATE TABLE IF NOT EXISTS sap_auth.user_role_grant (
    user_id   uuid NOT NULL REFERENCES sap_auth.user_account(user_id)
                   ON DELETE CASCADE,
    role      sap_auth.user_role NOT NULL,
    PRIMARY KEY (user_id, role)
);

-- Authorisation grants. Three separate tables rather than one with a
-- `kind` column: they are checked independently, and a typo in a `kind`
-- value would silently grant nothing instead of failing.
CREATE TABLE IF NOT EXISTS sap_auth.user_company_grant (
    user_id      uuid NOT NULL REFERENCES sap_auth.user_account(user_id)
                      ON DELETE CASCADE,
    company_code varchar(10) NOT NULL,
    PRIMARY KEY (user_id, company_code)
);

CREATE TABLE IF NOT EXISTS sap_auth.user_source_grant (
    user_id       uuid NOT NULL REFERENCES sap_auth.user_account(user_id)
                       ON DELETE CASCADE,
    source_system varchar(20) NOT NULL,
    PRIMARY KEY (user_id, source_system)
);

CREATE TABLE IF NOT EXISTS sap_auth.user_tcode_grant (
    user_id uuid NOT NULL REFERENCES sap_auth.user_account(user_id)
                 ON DELETE CASCADE,
    t_code  varchar(20) NOT NULL,
    PRIMARY KEY (user_id, t_code)
);

-- ------------------------------------------------------------- sessions --
CREATE TABLE IF NOT EXISTS sap_auth.user_session (
    session_id    text PRIMARY KEY,
    user_id       uuid NOT NULL REFERENCES sap_auth.user_account(user_id)
                       ON DELETE CASCADE,
    created_at    timestamptz NOT NULL,
    last_seen_at  timestamptz NOT NULL,
    -- Absolute expiry. Separate from idle expiry on purpose: activity
    -- slides `last_seen_at`, and must never slide this.
    expires_at    timestamptz NOT NULL,
    revoked_at    timestamptz,
    ip_hash       text,
    user_agent_hash text,
    CONSTRAINT expiry_after_creation CHECK (expires_at > created_at)
);

CREATE INDEX IF NOT EXISTS ix_user_session_user
    ON sap_auth.user_session (user_id) WHERE revoked_at IS NULL;

-- ---------------------------------------------------------- audit trail --
-- Append-only. No UPDATE or DELETE grant is issued to any application
-- role, so the trail cannot be rewritten by the service that writes it.
CREATE TABLE IF NOT EXISTS sap_auth.audit_event (
    event_id     bigserial PRIMARY KEY,
    occurred_at  timestamptz NOT NULL DEFAULT now(),
    event_type   varchar(64) NOT NULL,
    username     varchar(64),
    user_id      uuid,
    t_code       varchar(20),
    dataset_id   varchar(64),
    outcome      varchar(16) NOT NULL,
    detail       text,
    correlation_id text,
    CONSTRAINT outcome_known CHECK (outcome IN ('SUCCESS','FAILURE','DENIED'))
);

CREATE INDEX IF NOT EXISTS ix_audit_event_time
    ON sap_auth.audit_event (occurred_at DESC);

COMMENT ON TABLE sap_auth.audit_event IS
    'Append-only security audit trail. No UPDATE/DELETE grants are issued.';

-- -------------------------------- RLS template for business fact tables --
-- Same policy shape as sap_config.apply_fact_rls, keyed on the English
-- business column names a fact table is required to use (Q17).
CREATE OR REPLACE FUNCTION sap_config.apply_business_fact_rls(
    target_schema text,
    target_table  text
) RETURNS void LANGUAGE plpgsql AS $fn$
DECLARE
    has_company boolean;
    has_source  boolean;
BEGIN
    SELECT  bool_or(column_name = 'company_code'),
            bool_or(column_name = 'source_system')
      INTO  has_company, has_source
      FROM  information_schema.columns
     WHERE  table_schema = target_schema AND table_name = target_table;

    IF has_company IS NULL THEN
        RAISE EXCEPTION 'table %.% not found', target_schema, target_table;
    END IF;
    IF NOT has_company OR NOT has_source THEN
        RAISE EXCEPTION
          'table %.% must have company_code and source_system columns to be RLS-protected',
          target_schema, target_table;
    END IF;

    EXECUTE format('ALTER TABLE %I.%I ENABLE ROW LEVEL SECURITY',
                   target_schema, target_table);
    EXECUTE format('ALTER TABLE %I.%I FORCE  ROW LEVEL SECURITY',
                   target_schema, target_table);
    EXECUTE format('DROP POLICY IF EXISTS p_company_source ON %I.%I',
                   target_schema, target_table);
    EXECUTE format($p$
        CREATE POLICY p_company_source ON %I.%I
        FOR SELECT TO sap_app, sap_reporting, sap_worker
        USING (company_code = ANY (sap_config.current_company_codes())
           AND source_system = ANY (sap_config.current_source_systems()))
    $p$, target_schema, target_table);
END
$fn$;

REVOKE EXECUTE ON FUNCTION
    sap_config.apply_business_fact_rls(text,text) FROM PUBLIC;

-- ------------------------------------------- synthetic FBL1N pilot table --
-- English business column names ONLY. Every name here resolves through
-- app/columns/registry_seed.py; none is a SAP technical field name.
CREATE SCHEMA IF NOT EXISTS sap_synthetic;

CREATE TABLE IF NOT EXISTS sap_synthetic.fbl1n_line_item_synthetic (
    company_code                 varchar(10)   NOT NULL,
    source_system                varchar(20)   NOT NULL,
    accounting_document_number   varchar(20)   NOT NULL,
    line_item_number             integer       NOT NULL,
    fiscal_year                  integer       NOT NULL,
    fiscal_period                integer       NOT NULL,
    posting_date                 date          NOT NULL,
    document_date                date          NOT NULL,
    document_type                varchar(4),
    gl_account                   varchar(20),
    assignment_reference         varchar(40),
    line_item_text               varchar(120),
    -- numeric(23,2): the application-wide amount standard. Never float.
    amount_company_currency      numeric(23,2) NOT NULL,
    company_currency_code        varchar(3)    NOT NULL,
    amount_transaction_currency  numeric(23,2) NOT NULL,
    transaction_currency_code    varchar(3)    NOT NULL,
    clearing_status              varchar(1),
    clearing_document_number     varchar(20),
    clearing_date                date,
    PRIMARY KEY (company_code, accounting_document_number,
                 fiscal_year, line_item_number),
    CONSTRAINT fiscal_period_range CHECK (fiscal_period BETWEEN 1 AND 16),
    -- ISO 4217 is three upper-case letters. `RMB` would pass this check
    -- and is NOT ISO 4217; it is normalised to CNY on import (Q19), not
    -- rejected here, because the source value must be preserved.
    CONSTRAINT company_currency_iso
        CHECK (company_currency_code ~ '^[A-Z]{3}$'),
    CONSTRAINT transaction_currency_iso
        CHECK (transaction_currency_code ~ '^[A-Z]{3}$'),
    -- Measured in FBL1N_1885 across 11,688 rows with zero exceptions:
    -- status 'E' always has a clearing document, 'U' never does.
    CONSTRAINT clearing_status_known
        CHECK (clearing_status IS NULL OR clearing_status IN ('E','U'))
);

COMMENT ON TABLE sap_synthetic.fbl1n_line_item_synthetic IS
    'SYNTHETIC development data. Not historical SAP records. '
    'No vendor column: Q20 leaves LIFNR/U_LIFNR unresolved.';

CREATE INDEX IF NOT EXISTS ix_fbl1n_syn_posting_date
    ON sap_synthetic.fbl1n_line_item_synthetic (posting_date);

SELECT sap_config.apply_business_fact_rls(
    'sap_synthetic', 'fbl1n_line_item_synthetic');
"""


DOWNGRADE_SQL = """
DROP TABLE IF EXISTS sap_synthetic.fbl1n_line_item_synthetic;
DROP SCHEMA IF EXISTS sap_synthetic CASCADE;
DROP FUNCTION IF EXISTS sap_config.apply_business_fact_rls(text, text);
DROP TABLE IF EXISTS sap_auth.audit_event;
DROP TABLE IF EXISTS sap_auth.user_session;
DROP TABLE IF EXISTS sap_auth.user_tcode_grant;
DROP TABLE IF EXISTS sap_auth.user_source_grant;
DROP TABLE IF EXISTS sap_auth.user_company_grant;
DROP TABLE IF EXISTS sap_auth.user_role_grant;
DROP TABLE IF EXISTS sap_auth.user_account;
DROP TYPE  IF EXISTS sap_auth.user_role;
DROP SCHEMA IF EXISTS sap_auth CASCADE;
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)
