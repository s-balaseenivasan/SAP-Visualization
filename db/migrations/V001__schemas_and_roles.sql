-- ==========================================================================
-- V001 - CLUSTER BOOTSTRAP ONLY (Wave A1, 2026-12-05)
--
-- Alembic is the authoritative schema migration mechanism. This file is
-- retained for the ONE thing Alembic cannot do: create the group roles.
--
-- WHY ROLES ARE THE EXCEPTION
--
-- PostgreSQL roles are CLUSTER-WIDE, not per-database. A migration that
-- runs inside a database cannot create the roles it must grant to, so a
-- role must exist before the first Alembic migration runs. Measured
-- 2026-12-05: a database built by Alembic alone reached head 0012 with
-- all four roles present - because they already existed cluster-wide from
-- an earlier run of this file.
--
-- WHAT WAS REMOVED, AND WHY
--
-- This file also used to create 14 schemas, the sap_config.schema_migration
-- history table, and the schema/table/sequence/function grants and default
-- privileges. All of that is owned by
--
--     backend/alembic/versions/0001_schemas_grants_default_privileges.py
--
-- Keeping both copies meant `CREATE OR REPLACE` last-writer-wins with no
-- conflict detection. Measured across both systems: 16 duplicate object
-- definitions and 17 shared privilege targets. R-52 reopened for
-- sap_worker through that exact mechanism (see the V003 header).
--
-- The original content is PRESERVED, not deleted, at
-- db/migrations/superseded/V001__schemas_and_roles.sql.
--
-- NOTE ON THE GUARD
--
-- Unlike V002 and V003 this file does NOT refuse on an Alembic-managed
-- database. It must stay runnable, because re-asserting role attributes
-- is convergent and safe: a role created earlier with the wrong
-- attributes (observed in Wave 1.3, where sap_app still had INHERIT from
-- its Wave 1.2 creation) is corrected here. Idempotent must mean
-- convergent, not merely non-failing.
--
-- It creates NOTHING that Alembic owns, so it cannot overwrite Alembic's
-- objects - which is the property the Wave A1 guard exists to enforce.
--
-- TO PROVISION A DATABASE
--
--     1. psql -f db/migrations/V001__schemas_and_roles.sql   (once per cluster)
--     2. python -m alembic upgrade head                      (per database)
-- ==========================================================================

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
