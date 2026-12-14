-- ============================================================
-- CLUSTER BOOTSTRAP - roles only
--
-- PostgreSQL roles are CLUSTER objects, not database objects, so they
-- are deliberately NOT in the Alembic history: a per-database migration
-- must not claim ownership of an object shared by every database in the
-- cluster.
--
-- Run ONCE per cluster, as a superuser, before the first Alembic upgrade.
-- Idempotent and CONVERGENT (ADR-030): attributes are re-asserted, not
-- merely skipped when the role already exists.
--
-- NO passwords here. Login roles and their passwords are created at
-- deployment from the secret store - see db/bootstrap/10_login_roles.sql.
-- ============================================================

DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['sap_migration','sap_app','sap_worker','sap_reporting'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN NOINHERIT', r);
    END IF;
    -- Converge: a guarded CREATE leaves a pre-existing role with whatever
    -- attributes it had (R-54). Re-assert them every run.
    EXECUTE format('ALTER ROLE %I NOLOGIN NOINHERIT NOSUPERUSER '
                   'NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION', r);
  END LOOP;
END $$;

-- Group roles must never be members of one another: membership would let
-- a lesser role SET ROLE upward.
--
-- SCOPED TO THE FOUR PERMISSION ROLES BY NAME, not to `sap\_%`.
--
-- Measured 2026-12-05. The pattern `r.rolname LIKE 'sap\_%' AND
-- u.rolname LIKE 'sap\_%'` also matched a LOGIN role's membership of
-- its permission role - which is the required architecture, created by
-- 10_login_roles.sql in this same directory - and this loop does not
-- merely report it, it REVOKES it. Effect: every run of
-- tests/integration/test_migrations.py (which applies this file to its
-- temporary database) silently stripped all four runtime logins of
-- their group membership cluster-wide, because roles are CLUSTER
-- objects. The symptom appeared far away: the application pool then
-- failed with `permission denied for schema sap_synthetic` and
-- `permission denied to set role "sap_app"`, which reads as an
-- application defect rather than a bootstrap one.
--
-- The hazard being guarded against is `sap_app` holding `sap_worker`'s
-- write rights, or `sap_worker` holding `sap_migration`'s DDL. A login
-- that is a member of exactly one permission role chains nothing. The
-- paired check is
-- tests/integration/test_provisioning.py::test_no_group_role_is_member_of_another,
-- which had the identical over-broad pattern and is now scoped the
-- same way.
DO $$
DECLARE
  m record;
  groups text[] := ARRAY['sap_migration','sap_app','sap_worker','sap_reporting'];
BEGIN
  FOR m IN
    SELECT r.rolname AS grp, u.rolname AS mem
      FROM pg_auth_members am
      JOIN pg_roles r ON r.oid = am.roleid
      JOIN pg_roles u ON u.oid = am.member
     WHERE r.rolname = ANY(groups)
       AND u.rolname = ANY(groups)
  LOOP
    EXECUTE format('REVOKE %I FROM %I', m.grp, m.mem);
    RAISE NOTICE 'revoked permission-role chaining: % in %', m.mem, m.grp;
  END LOOP;
END $$;
