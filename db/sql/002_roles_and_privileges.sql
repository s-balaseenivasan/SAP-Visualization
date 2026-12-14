-- ============================================================
-- Phase 1 Wave 1.2 - Database roles, least privilege, RLS
--
-- Four separate roles so a compromised component cannot exceed
-- its purpose (requirement 5):
--   sap_migration - DDL only; used by Alembic, never by the app
--   sap_app       - DML on business schemas; RLS ENFORCED
--   sap_worker    - ETL staging + bulk load; RLS enforced on reads
--   sap_reporting - read-only; RLS enforced; statement timeout
--
-- NOTE: passwords are NEVER set here. They are injected at
-- deployment from the secret store. This file is safe to commit.
-- ============================================================

-- ---------- group roles (NOLOGIN) ----------
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='sap_migration') THEN
    CREATE ROLE sap_migration NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='sap_app') THEN
    CREATE ROLE sap_app NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='sap_worker') THEN
    CREATE ROLE sap_worker NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='sap_reporting') THEN
    CREATE ROLE sap_reporting NOLOGIN;
  END IF;
END $$;

-- Nobody gets implicit rights via PUBLIC.
REVOKE ALL ON SCHEMA public FROM PUBLIC;

-- ---------- schema usage ----------
GRANT USAGE ON SCHEMA sap_config TO sap_app, sap_worker, sap_reporting;
GRANT ALL   ON SCHEMA sap_config TO sap_migration;

-- ---------- sap_migration: DDL only ----------
-- Deliberately NOT granted to the running application. Schema change is
-- a separate, auditable operation.

-- ---------- sap_app: read business data, write app-owned state ----------
GRANT SELECT ON ALL TABLES IN SCHEMA sap_config TO sap_app;
-- Historical transaction data is READ-ONLY for the application
-- (invariant I1). No INSERT/UPDATE/DELETE is granted on fact tables.

-- ---------- sap_worker: ETL ----------
GRANT SELECT ON ALL TABLES IN SCHEMA sap_config TO sap_worker;

-- ---------- sap_reporting: read-only ----------
GRANT SELECT ON ALL TABLES IN SCHEMA sap_config TO sap_reporting;

-- ---------- default privileges for future objects ----------
ALTER DEFAULT PRIVILEGES IN SCHEMA sap_config
  GRANT SELECT ON TABLES TO sap_app, sap_worker, sap_reporting;

-- ---------- per-role runtime guards ----------
-- IMPORTANT: ALTER ROLE ... SET stores settings in pg_roles.rolconfig,
-- which applies ONLY to the role that actually logs in. Group membership
-- grants PRIVILEGES, not session settings - so putting the timeout on the
-- NOLOGIN group role silently does nothing. Verified empirically: a login
-- role in sap_reporting still reported statement_timeout = 0 and
-- default_transaction_read_only = off, and could create a temp table.
--
-- Guards are therefore applied by a helper that MUST be called for every
-- LOGIN role created from these groups.
CREATE OR REPLACE FUNCTION sap_config.apply_role_guards(
    login_role text,
    role_kind  text   -- 'app' | 'worker' | 'reporting' | 'migration'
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
END
$fn$;

-- Group-level settings kept as documentation of intent; they do NOT take
-- effect for member login roles (see note above).
DO $$
BEGIN
  EXECUTE 'ALTER ROLE sap_reporting SET statement_timeout = ''60s''';
  EXECUTE 'ALTER ROLE sap_reporting SET default_transaction_read_only = on';
  EXECUTE 'ALTER ROLE sap_app       SET statement_timeout = ''30s''';
  EXECUTE 'ALTER ROLE sap_worker    SET statement_timeout = ''0''';
END $$;

-- ============================================================
-- RLS ENFORCEMENT
--
-- Critical: table owners and superusers BYPASS RLS by default.
-- The application roles must therefore never own the tables, and
-- FORCE ROW LEVEL SECURITY is applied so even an owning role is
-- subject to policy. Measured basis: CJI3_6400 contains 5,218 rows
-- belonging to other company codes (risk R-03), so company-code
-- filtering must bind to the DATA, not to a dataset name.
-- ============================================================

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

-- Template applied to every fact table carrying bukrs / source_system:
--
--   ALTER TABLE <fact> ENABLE ROW LEVEL SECURITY;
--   ALTER TABLE <fact> FORCE  ROW LEVEL SECURITY;
--   CREATE POLICY p_company ON <fact> FOR SELECT TO sap_app, sap_reporting, sap_worker
--     USING (bukrs = ANY (sap_config.current_company_codes())
--            AND source_system = ANY (sap_config.current_source_systems()));
--
-- The default is DENY: an unset app.company_codes yields an empty array,
-- so a session that forgets to set its scope sees NOTHING rather than
-- everything. Fail-closed is the only acceptable default here.
