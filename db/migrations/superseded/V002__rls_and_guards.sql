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
-- V002 - RLS scope helpers, policy template, role guards
-- Idempotent. No destructive operations.
-- ============================================================

-- ---------- scope helpers (fail-closed) ----------
-- An unset scope resolves to an EMPTY array, so a session that forgets
-- to set its scope sees NOTHING. Measured basis: CJI3_6400 contains
-- 5,218 rows belonging to other company codes (R-03).
CREATE OR REPLACE FUNCTION sap_config.current_company_codes()
RETURNS text[] LANGUAGE sql STABLE AS $$
  SELECT CASE
    WHEN coalesce(current_setting('app.company_codes', true), '') = '' THEN ARRAY[]::text[]
    ELSE string_to_array(current_setting('app.company_codes', true), ',')
  END
$$;

CREATE OR REPLACE FUNCTION sap_config.current_source_systems()
RETURNS text[] LANGUAGE sql STABLE AS $$
  SELECT CASE
    WHEN coalesce(current_setting('app.source_systems', true), '') = '' THEN ARRAY[]::text[]
    ELSE string_to_array(current_setting('app.source_systems', true), ',')
  END
$$;

REVOKE EXECUTE ON FUNCTION sap_config.current_company_codes()  FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION sap_config.current_source_systems() FROM PUBLIC;
GRANT  EXECUTE ON FUNCTION sap_config.current_company_codes()
    TO sap_app, sap_worker, sap_reporting;
GRANT  EXECUTE ON FUNCTION sap_config.current_source_systems()
    TO sap_app, sap_worker, sap_reporting;

-- ---------- per-login-role session guards ----------
-- ALTER ROLE ... SET writes pg_roles.rolconfig, which applies ONLY to the
-- role that logs in. Group membership conveys privileges, NOT session
-- settings (R-49, verified empirically). These are defence in depth -
-- the real boundary is the grant set, not these settings.
CREATE OR REPLACE FUNCTION sap_config.apply_role_guards(
    login_role text,
    role_kind  text
) RETURNS void LANGUAGE plpgsql AS $fn$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = login_role) THEN
        RAISE EXCEPTION 'role % does not exist', login_role;
    END IF;

    IF role_kind = 'reporting' THEN
        EXECUTE format('ALTER ROLE %I SET statement_timeout = %L', login_role, '60s');
        EXECUTE format('ALTER ROLE %I SET idle_in_transaction_session_timeout = %L', login_role, '60s');
        EXECUTE format('ALTER ROLE %I SET default_transaction_read_only = on', login_role);
    ELSIF role_kind = 'app' THEN
        EXECUTE format('ALTER ROLE %I SET statement_timeout = %L', login_role, '30s');
        EXECUTE format('ALTER ROLE %I SET idle_in_transaction_session_timeout = %L', login_role, '60s');
    ELSIF role_kind = 'worker' THEN
        EXECUTE format('ALTER ROLE %I SET statement_timeout = %L', login_role, '0');
        EXECUTE format('ALTER ROLE %I SET idle_in_transaction_session_timeout = %L', login_role, '300s');
    ELSIF role_kind = 'migration' THEN
        EXECUTE format('ALTER ROLE %I SET statement_timeout = %L', login_role, '0');
    ELSE
        RAISE EXCEPTION 'unknown role_kind: %', role_kind;
    END IF;

    EXECUTE format('ALTER ROLE %I SET search_path = %L', login_role, 'pg_catalog');
END
$fn$;

REVOKE EXECUTE ON FUNCTION sap_config.apply_role_guards(text,text) FROM PUBLIC;

-- ---------- apply RLS to a fact table ----------
-- Applies the standard company/source policy. FORCE is essential: without
-- it a table owner bypasses RLS entirely.
CREATE OR REPLACE FUNCTION sap_config.apply_fact_rls(
    target_schema text,
    target_table  text
) RETURNS void LANGUAGE plpgsql AS $fn$
DECLARE
    has_bukrs  boolean;
    has_srcsys boolean;
BEGIN
    SELECT  bool_or(column_name = 'bukrs'),
            bool_or(column_name = 'source_system')
      INTO  has_bukrs, has_srcsys
      FROM  information_schema.columns
     WHERE  table_schema = target_schema AND table_name = target_table;

    IF has_bukrs IS NULL THEN
        RAISE EXCEPTION 'table %.% not found', target_schema, target_table;
    END IF;
    IF NOT has_bukrs OR NOT has_srcsys THEN
        RAISE EXCEPTION
          'table %.% must have bukrs and source_system columns to be RLS-protected',
          target_schema, target_table;
    END IF;

    EXECUTE format('ALTER TABLE %I.%I ENABLE ROW LEVEL SECURITY', target_schema, target_table);
    EXECUTE format('ALTER TABLE %I.%I FORCE  ROW LEVEL SECURITY', target_schema, target_table);
    EXECUTE format('DROP POLICY IF EXISTS p_company_source ON %I.%I', target_schema, target_table);
    EXECUTE format($p$
        CREATE POLICY p_company_source ON %I.%I
        FOR SELECT TO sap_app, sap_reporting, sap_worker
        USING (bukrs = ANY (sap_config.current_company_codes())
           AND source_system = ANY (sap_config.current_source_systems()))
    $p$, target_schema, target_table);
END
$fn$;

REVOKE EXECUTE ON FUNCTION sap_config.apply_fact_rls(text,text) FROM PUBLIC;

-- ---------- verification helper ----------
-- Reports fact tables that carry bukrs/source_system but lack RLS.
-- Used by tests and by the Phase 11 security audit.
CREATE OR REPLACE VIEW sap_config.v_rls_coverage AS
SELECT n.nspname  AS schema_name,
       c.relname  AS table_name,
       c.relrowsecurity  AS rls_enabled,
       c.relforcerowsecurity AS rls_forced,
       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policy_count
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r','p')
   AND n.nspname LIKE 'sap_%'
   AND EXISTS (SELECT 1 FROM information_schema.columns col
                WHERE col.table_schema = n.nspname
                  AND col.table_name   = c.relname
                  AND col.column_name  = 'bukrs');

GRANT SELECT ON sap_config.v_rls_coverage TO sap_migration;

INSERT INTO sap_config.schema_migration (version, description)
VALUES ('V002', 'RLS scope helpers, policy template, role guards')
ON CONFLICT (version) DO NOTHING;
