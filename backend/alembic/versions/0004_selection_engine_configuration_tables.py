"""Selection engine configuration tables

Revision ID: 0004
Revises: 0003
Created: 2026-12-04

Reversibility: REVERSIBLE
Large-table impact: none - small configuration tables

Ported from db/sql/001_selection_engine.sql (Wave 1.3). Alembic is now the authoritative
history; the V*.sql files are retained read-only as provenance.
"""
from __future__ import annotations

from alembic import op

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels = None
depends_on = None

UPGRADE_SQL = r"""
-- ============================================================
-- Phase 1 Wave 1 - Selection engine support objects
-- Extends the approved Option A architecture; no redesign.
-- ============================================================

CREATE SCHEMA IF NOT EXISTS sap_config;

-- ---------- Fiscal year variants, valid over a date range ----------
-- A company code may use MORE THAN ONE variant across history.
-- Company 6400 changed variant on 2017-10-01 (docs/fiscal-calendar.md),
-- verified against all 1,392,252 FBL1N rows with zero violations.
CREATE TABLE IF NOT EXISTS sap_config.fiscal_year_variant (
    variant_code    varchar(4)  PRIMARY KEY,
    description     text        NOT NULL,
    start_month     smallint    NOT NULL CHECK (start_month BETWEEN 1 AND 12),
    year_shift      smallint    NOT NULL DEFAULT 0 CHECK (year_shift IN (0,1)),
    special_periods smallint    NOT NULL DEFAULT 0 CHECK (special_periods BETWEEN 0 AND 4)
);

CREATE TABLE IF NOT EXISTS sap_config.company_fiscal_variant (
    source_system   varchar(10) NOT NULL,
    bukrs           varchar(4)  NOT NULL,
    variant_code    varchar(4)  NOT NULL REFERENCES sap_config.fiscal_year_variant,
    valid_from      date        NOT NULL,
    valid_to        date,                      -- exclusive; NULL = open ended
    evidence        text,
    PRIMARY KEY (source_system, bukrs, valid_from),
    CHECK (valid_to IS NULL OR valid_to > valid_from)
);

INSERT INTO sap_config.fiscal_year_variant
    (variant_code, description, start_month, year_shift, special_periods)
VALUES
    ('K4', 'Calendar year, Jan-Dec, 12 periods',      1, 0, 4),
    ('V3', 'Oct-Sep, 12 periods, FY named for end',  10, 1, 4)
ON CONFLICT (variant_code) DO NOTHING;

INSERT INTO sap_config.company_fiscal_variant
    (source_system, bukrs, variant_code, valid_from, valid_to, evidence)
VALUES
    ('ECC-PRD','6400','K4','2009-07-01','2017-10-01',
     'Measured: 626,095 FBL1N rows, MONAT = calendar month, GJAHR = calendar year'),
    ('ECC-PRD','6400','V3','2017-10-01',NULL,
     'Measured: 766,157 FBL1N rows, MONAT = month+3, GJAHR = year+1 for Oct-Dec')
ON CONFLICT DO NOTHING;

-- ---------- Per-(T-Code, dataset) selection configuration ----------
CREATE TABLE IF NOT EXISTS sap_config.tcode_selection_config (
    t_code                        varchar(32) NOT NULL,
    dataset_id                    varchar(64) NOT NULL,
    supported_modes               char(1)[]   NOT NULL
        CHECK (supported_modes <@ ARRAY['A','B','C']::char(1)[]
               AND array_length(supported_modes,1) >= 1),
    default_mode                  char(1)     NOT NULL CHECK (default_mode IN ('A','B','C')),
    user_selectable_mode          boolean     NOT NULL DEFAULT true,

    business_date_field           varchar(63),
    fiscal_year_field             varchar(63),
    posting_period_field          varchar(63),

    supports_special_periods      boolean     NOT NULL DEFAULT false,
    sap_period_filtering_enabled  boolean     NOT NULL DEFAULT false,

    coverage_from                 date,
    coverage_to                   date,
    fiscal_coverage_from          integer,
    fiscal_coverage_to            integer,

    date_field_state              varchar(10) NOT NULL DEFAULT 'optional'
        CHECK (date_field_state IN ('mandatory','optional','hidden','disabled')),
    fiscal_field_state            varchar(10) NOT NULL DEFAULT 'optional'
        CHECK (fiscal_field_state IN ('mandatory','optional','hidden','disabled')),

    updated_at                    timestamptz NOT NULL DEFAULT now(),
    updated_by                    text,
    PRIMARY KEY (t_code, dataset_id),

    -- identifiers must be plain SQL names; defence in depth with the
    -- application-side whitelist in query_builder.py
    CHECK (business_date_field  IS NULL OR business_date_field  ~ '^[a-z_][a-z0-9_]*$'),
    CHECK (fiscal_year_field    IS NULL OR fiscal_year_field    ~ '^[a-z_][a-z0-9_]*$'),
    CHECK (posting_period_field IS NULL OR posting_period_field ~ '^[a-z_][a-z0-9_]*$'),
    CHECK (default_mode = ANY (supported_modes)),
    -- modes A/C need a date field; B/C need both fiscal fields
    CHECK (NOT ('A' = ANY(supported_modes) OR 'C' = ANY(supported_modes))
           OR business_date_field IS NOT NULL),
    CHECK (NOT ('B' = ANY(supported_modes) OR 'C' = ANY(supported_modes))
           OR (fiscal_year_field IS NOT NULL AND posting_period_field IS NOT NULL))
);

COMMENT ON COLUMN sap_config.tcode_selection_config.sap_period_filtering_enabled IS
 'Gate for datasets whose posting-period semantics are not yet validated. '
 'When false the UI shows the fiscal fields DISABLED (visible, explained) '
 'rather than hidden, and offers explicitly labelled calendar-period filtering.';

-- ---------- Derived period keys (fact tables) ----------
-- Added as GENERATED columns so the original SAP values are never overwritten.
--   fiscal_period_key  = GJAHR*100 + MONAT  -> single ordered BETWEEN for
--                        cross-year fiscal ranges (see selection-engine.md 4.2)
--   cal_period_key     = year(BUDAT)*100 + month(BUDAT) -> calendar reporting
-- Template applied per fact table:
--
--   ALTER TABLE <fact> ADD COLUMN fiscal_period_key int
--     GENERATED ALWAYS AS ((gjahr::int*100) + monat::int) STORED;
--   ALTER TABLE <fact> ADD COLUMN cal_period_key int
--     GENERATED ALWAYS AS ((EXTRACT(year FROM budat)::int*100)
--                        +  EXTRACT(month FROM budat)::int) STORED;
--
--   CREATE INDEX ix_<fact>_fpk    ON <fact> (fiscal_period_key, belnr, buzei);
--   CREATE INDEX ix_<fact>_keyset ON <fact> (budat, belnr, buzei);
--
-- Measured on fi_line_item_flat / fi_line_item_part (1,392,252 rows):
--   Mode A keyset index : 1,787 -> 51 buffers, 0.282 ms (was a top-N sort)
--   Mode B fpk index    : 61 buffers, 0.282 ms, 54 MB index

"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute("""
        DROP TABLE IF EXISTS sap_config.tcode_selection_config;
        DROP TABLE IF EXISTS sap_config.company_fiscal_variant;
        DROP TABLE IF EXISTS sap_config.fiscal_year_variant;
    """)
