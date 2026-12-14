-- ============================================================
-- CLUSTER BOOTSTRAP - per-environment LOGIN roles
--
-- Run once per environment, as a superuser, AFTER 00_roles.sql.
-- Passwords are injected by the deployment tooling from the secret
-- store and are NEVER written here.
--
-- Usage:
--   psql -v env=dev -v app_pw="$APP_PW" -v worker_pw="$WORKER_PW" \
--        -v reporting_pw="$RPT_PW" -v migration_pw="$MIG_PW" \
--        -f 10_login_roles.sql
--
-- Login roles are created WITH INHERIT so they pick up their group's
-- grants; the GROUPS stay NOINHERIT so membership cannot chain upward.
-- ============================================================

\if :{?env}
\else
  \echo 'ERROR: -v env=<environment> is required'
  \quit 1
\endif

SELECT format('sap_app_%s',       :'env') AS app_role       \gset
SELECT format('sap_worker_%s',    :'env') AS worker_role    \gset
SELECT format('sap_reporting_%s', :'env') AS reporting_role \gset
SELECT format('sap_migration_%s', :'env') AS migration_role \gset

-- Each login role is created, given its group, and passed through the
-- guard helper. apply_role_guards lives in the database (Alembic 0002),
-- so this script runs after the first upgrade for a fresh database.
SELECT format(
  'DO $x$ BEGIN
     IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %L) THEN
       EXECUTE format(''CREATE ROLE %%I LOGIN INHERIT IN ROLE %%I'', %L, %L);
     END IF;
     EXECUTE format(''ALTER ROLE %%I LOGIN INHERIT NOSUPERUSER NOCREATEDB
                      NOCREATEROLE NOBYPASSRLS NOREPLICATION'', %L);
   END $x$;', r.login, r.login, r.grp, r.login)
FROM (VALUES
  (:'app_role',       'sap_app'),
  (:'worker_role',    'sap_worker'),
  (:'reporting_role', 'sap_reporting'),
  (:'migration_role', 'sap_migration')
) AS r(login, grp) \gexec

-- Passwords, only if supplied. ALTER ROLE ... PASSWORD is not logged
-- when log_statement does not include DDL; deployment should also set
-- PGOPTIONS='-c log_statement=none' for this step.
\if :{?app_pw}
  SELECT format('ALTER ROLE %I PASSWORD %L', :'app_role', :'app_pw') \gexec
\endif
\if :{?worker_pw}
  SELECT format('ALTER ROLE %I PASSWORD %L', :'worker_role', :'worker_pw') \gexec
\endif
\if :{?reporting_pw}
  SELECT format('ALTER ROLE %I PASSWORD %L', :'reporting_role', :'reporting_pw') \gexec
\endif
\if :{?migration_pw}
  SELECT format('ALTER ROLE %I PASSWORD %L', :'migration_role', :'migration_pw') \gexec
\endif
