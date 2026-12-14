"""Schemas, grants, default privileges

Revision ID: 0001
Revises: None
Created: 2026-12-04

Reversibility: FORWARD-FIX-ONLY
Large-table impact: none - DDL on empty schemas, no table rewrite

Ported from V001__schemas_and_roles.sql (Wave 1.3). Alembic is now the authoritative
history; the V*.sql files are retained read-only as provenance.
"""
from __future__ import annotations

from alembic import op

revision: str = '0001'
down_revision: str | None = None
branch_labels = None
depends_on = None

UPGRADE_SQL = r"""
-- ============================================================
-- V001 - Schemas, roles, grants, default privileges
-- Idempotent and repeatable. Safe to run against an existing database.
-- NO passwords, NO destructive operations, NO DROP.
-- ============================================================

-- ---------- migration history ----------
CREATE SCHEMA IF NOT EXISTS sap_config;


-- No implicit rights via PUBLIC anywhere.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
DO $$
BEGIN
  EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
  -- CONNECT must then be granted back explicitly. Revoking from PUBLIC
  -- without this leaves every application role unable to connect at all
  -- (observed in Wave 1.3: FATAL "permission denied for database").
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO sap_app, sap_worker, sap_reporting, sap_migration',
                 current_database());
  -- TEMP is not needed by application roles and is a resource-exhaustion
  -- vector; withhold it deliberately.
  EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM sap_app, sap_reporting',
                 current_database());
END $$;

-- ---------- the 14 approved schemas ----------
-- Order follows docs/schema-responsibility-matrix.md section 4.
DO $$
DECLARE
    s text;
    schemas text[] := ARRAY[
        'sap_config','sap_security','sap_audit','sap_master','sap_etl',
        'sap_fi','sap_co','sap_pca','sap_mm','sap_ps','sap_qm','sap_aa',
        'sap_analytics','sap_archive'
    ];
BEGIN
    FOREACH s IN ARRAY schemas LOOP
        EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I AUTHORIZATION sap_migration', s);
        -- USAGE only: no CREATE for application roles anywhere.
        EXECUTE format('GRANT USAGE ON SCHEMA %I TO sap_app, sap_worker, sap_reporting', s);
        EXECUTE format('REVOKE CREATE ON SCHEMA %I FROM sap_app, sap_worker, sap_reporting', s);
        EXECUTE format('REVOKE ALL ON SCHEMA %I FROM PUBLIC', s);
    END LOOP;
END $$;

-- Ensure migration role owns schemas even if they pre-existed.
DO $$
DECLARE
    s text;
    schemas text[] := ARRAY[
        'sap_config','sap_security','sap_audit','sap_master','sap_etl',
        'sap_fi','sap_co','sap_pca','sap_mm','sap_ps','sap_qm','sap_aa',
        'sap_analytics','sap_archive'
    ];
BEGIN
    FOREACH s IN ARRAY schemas LOOP
        EXECUTE format('ALTER SCHEMA %I OWNER TO sap_migration', s);
    END LOOP;
END $$;

-- ============================================================
-- DEFAULT PRIVILEGES
-- Objects created LATER by sap_migration automatically receive the
-- correct grants. Without this, every new table would silently be
-- inaccessible - or worse, be fixed by a blanket GRANT ALL.
-- ============================================================
DO $$
DECLARE
    s text;
    read_only_schemas text[] := ARRAY[
        'sap_config','sap_security','sap_master',
        'sap_fi','sap_co','sap_pca','sap_mm','sap_ps','sap_qm','sap_aa',
        'sap_analytics','sap_archive'
    ];
BEGIN
    FOREACH s IN ARRAY read_only_schemas LOOP
        -- app + reporting: read only. Historical data is read-only (I1).
        EXECUTE format(
          'ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA %I '
          'GRANT SELECT ON TABLES TO sap_app, sap_reporting', s);
        -- worker: may load data
        EXECUTE format(
          'ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA %I '
          'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sap_worker', s);
        EXECUTE format(
          'ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA %I '
          'GRANT USAGE, SELECT ON SEQUENCES TO sap_worker', s);
    END LOOP;

    -- sap_etl: worker writes, app/reporting read
    EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA sap_etl '
            'GRANT SELECT ON TABLES TO sap_app, sap_reporting';
    EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA sap_etl '
            'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sap_worker';
    EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA sap_etl '
            'GRANT USAGE, SELECT ON SEQUENCES TO sap_worker';

    -- sap_audit: APPEND ONLY for app and worker. Audit history must not be
    -- rewritable by the component being audited.
    EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA sap_audit '
            'GRANT INSERT ON TABLES TO sap_app, sap_worker';
    EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA sap_audit '
            'GRANT USAGE, SELECT ON SEQUENCES TO sap_app, sap_worker';
END $$;

-- Functions: execute must be granted explicitly, never by default.
DO $$
DECLARE
    s text;
    schemas text[] := ARRAY[
        'sap_config','sap_security','sap_audit','sap_master','sap_etl',
        'sap_fi','sap_co','sap_pca','sap_mm','sap_ps','sap_qm','sap_aa',
        'sap_analytics','sap_archive'
    ];
BEGIN
    FOREACH s IN ARRAY schemas LOOP
        EXECUTE format(
          'ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA %I '
          'REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC', s);
    END LOOP;
END $$;


"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    raise NotImplementedError(
        "Dropping the 14 schemas would destroy all SAP historical data. Forward-fix only: create a new revision that alters what is wrong."
    )
