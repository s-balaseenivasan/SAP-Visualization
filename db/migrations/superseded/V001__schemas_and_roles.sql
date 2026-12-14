-- ==========================================================
-- WAVE A1 GUARD - do not remove.
--
-- This file belongs to the LEGACY SQL migration set, which is no longer
-- the authority for anything but cluster-level prerequisites. Alembic
-- (backend/alembic/versions/) owns the schema.
--
-- Running this file against an Alembic-managed database would redefine
-- Alembic-owned functions, views and policies with whatever this file
-- says, silently, because CREATE OR REPLACE has no conflict detection.
-- That is how R-52 reopened for sap_worker on 2026-12-05.
--
-- So: refuse, loudly, if this database is Alembic-managed.
-- ==========================================================
DO $wave_a1$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
         WHERE table_schema = 'sap_config'
           AND table_name   = 'alembic_version'
    ) THEN
        RAISE EXCEPTION
            'WAVE_A1_LEGACY_MIGRATION_REFUSED: this database is managed by '
            'Alembic (sap_config.alembic_version exists). Legacy SQL in '
            'db/migrations/ must not redefine Alembic-owned objects. Use '
            '"python -m alembic upgrade head" instead. To provision a NEW '
            'empty cluster, run this file before any Alembic migration.';
    END IF;
END
$wave_a1$;

-- ============================================================
-- V001 - Schemas, roles, grants, default privileges
-- Idempotent and repeatable. Safe to run against an existing database.
-- NO passwords, NO destructive operations, NO DROP.
-- ============================================================

-- ---------- migration history ----------
CREATE SCHEMA IF NOT EXISTS sap_config;

CREATE TABLE IF NOT EXISTS sap_config.schema_migration (
    version      text        PRIMARY KEY,
    description  text        NOT NULL,
    applied_at   timestamptz NOT NULL DEFAULT now(),
    applied_by   text        NOT NULL DEFAULT current_user,
    checksum     text
);

-- ---------- group roles ----------
DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['sap_migration','sap_app','sap_worker','sap_reporting'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN NOINHERIT', r);
    END IF;
    -- Converge attributes even when the role pre-existed. A CREATE guarded
    -- by IF NOT EXISTS silently leaves a role created earlier with the wrong
    -- attributes - observed in Wave 1.3, where sap_app still had INHERIT
    -- from its Wave 1.2 creation. Idempotent must mean convergent, not
    -- merely "does not error".
    EXECUTE format('ALTER ROLE %I NOLOGIN NOINHERIT NOSUPERUSER '
                   'NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION', r);
  END LOOP;
END $$;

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

INSERT INTO sap_config.schema_migration (version, description)
VALUES ('V001', 'Schemas, roles, grants, default privileges')
ON CONFLICT (version) DO NOTHING;
