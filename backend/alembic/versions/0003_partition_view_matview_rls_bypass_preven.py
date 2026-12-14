"""Partition/view/matview RLS bypass prevention

Revision ID: 0003
Revises: 0002
Created: 2026-12-04

Reversibility: FORWARD-FIX-ONLY
Large-table impact: none - functions and views only

Ported from V003__partition_and_view_security.sql (Wave 1.3). Alembic is now the authoritative
history; the V*.sql files are retained read-only as provenance.
"""
from __future__ import annotations

from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels = None
depends_on = None

UPGRADE_SQL = r"""
-- ============================================================
-- V003 - Close the partition / view / matview RLS bypass routes
--
-- MEASURED LEAKS this migration fixes (sap_provision_test, Wave 1.3):
--   * Direct child-partition query returned 3 rows across BOTH companies
--     while the parent correctly returned 2 rows for one company.
--     RLS on a partitioned parent does NOT propagate to child tables.
--   * A materialised view returned both companies: matviews store rows
--     physically and do NOT apply RLS at read time.
--   * A view without security_invoker executes as its OWNER.
-- ============================================================

-- ---------- 1. apply RLS to every partition, not just the parent ----------
CREATE OR REPLACE FUNCTION sap_config.apply_fact_rls_recursive(
    target_schema text,
    target_table  text
) RETURNS integer LANGUAGE plpgsql AS $fn$
DECLARE
    child     record;
    applied   integer := 0;
BEGIN
    PERFORM sap_config.apply_fact_rls(target_schema, target_table);
    applied := 1;

    -- every descendant partition, at any depth
    FOR child IN
        SELECT n.nspname AS sch, c.relname AS tbl
          FROM pg_inherits i
          JOIN pg_class     c ON c.oid = i.inhrelid
          JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE i.inhparent = format('%I.%I', target_schema, target_table)::regclass
    LOOP
        IF EXISTS (SELECT 1 FROM pg_class pc JOIN pg_namespace pn ON pn.oid = pc.relnamespace
                    WHERE pn.nspname = child.sch AND pc.relname = child.tbl
                      AND pc.relkind = 'p') THEN
            applied := applied + sap_config.apply_fact_rls_recursive(child.sch, child.tbl);
        ELSE
            PERFORM sap_config.apply_fact_rls(child.sch, child.tbl);
            applied := applied + 1;
        END IF;
    END LOOP;

    RETURN applied;
END
$fn$;

REVOKE EXECUTE ON FUNCTION sap_config.apply_fact_rls_recursive(text,text) FROM PUBLIC;

-- ---------- 2. revoke direct access to child partitions ----------
-- Defence in depth: even with RLS applied, application roles have no
-- business querying a partition directly. Access goes through the parent.
CREATE OR REPLACE FUNCTION sap_config.revoke_partition_access(
    target_schema text,
    target_table  text
) RETURNS integer LANGUAGE plpgsql AS $fn$
DECLARE
    child   record;
    revoked integer := 0;
BEGIN
    FOR child IN
        SELECT n.nspname AS sch, c.relname AS tbl
          FROM pg_inherits i
          JOIN pg_class     c ON c.oid = i.inhrelid
          JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE i.inhparent = format('%I.%I', target_schema, target_table)::regclass
    LOOP
        -- sap_worker included: ETL writes through the PARTITIONED PARENT,
        -- where row routing places the row. Direct child access is never
        -- required and would reopen R-52 for the worker role.
        EXECUTE format(
          'REVOKE ALL ON %I.%I FROM sap_app, sap_reporting, sap_worker',
          child.sch, child.tbl);
        revoked := revoked + 1;
    END LOOP;
    RETURN revoked;
END
$fn$;

REVOKE EXECUTE ON FUNCTION sap_config.revoke_partition_access(text,text) FROM PUBLIC;

-- ---------- 3. force security_invoker on every view over sap_ schemas ----------
CREATE OR REPLACE FUNCTION sap_config.enforce_view_security_invoker()
RETURNS integer LANGUAGE plpgsql AS $fn$
DECLARE
    v       record;
    fixed   integer := 0;
BEGIN
    FOR v IN
        SELECT n.nspname AS sch, c.relname AS vw
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE c.relkind = 'v' AND n.nspname LIKE 'sap_%'
           AND NOT coalesce((
                 SELECT option_value::boolean FROM pg_options_to_table(c.reloptions)
                  WHERE option_name = 'security_invoker'), false)
           AND EXISTS (
               SELECT 1 FROM aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
                 JOIN pg_roles r ON r.oid = a.grantee
                WHERE r.rolname IN ('sap_app','sap_reporting','sap_worker')
                  AND a.privilege_type = 'SELECT')
    LOOP
        EXECUTE format('ALTER VIEW %I.%I SET (security_invoker = true)', v.sch, v.vw);
        fixed := fixed + 1;
    END LOOP;
    RETURN fixed;
END
$fn$;

REVOKE EXECUTE ON FUNCTION sap_config.enforce_view_security_invoker() FROM PUBLIC;

-- ---------- 4. detect matviews exposed to application roles ----------
-- A materialised view CANNOT enforce RLS. Any matview granted to an
-- application role is a standing bypass unless it is aggregated to a
-- grain that is itself RLS-protected as a table.
CREATE OR REPLACE VIEW sap_config.v_matview_exposure AS
SELECT n.nspname AS schema_name,
       c.relname AS matview_name,
       r.rolname AS granted_to
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  CROSS JOIN LATERAL aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
  JOIN pg_roles r ON r.oid = a.grantee
 WHERE c.relkind = 'm'
   AND n.nspname LIKE 'sap_%'
   AND r.rolname IN ('sap_app','sap_reporting','sap_worker')
   AND a.privilege_type = 'SELECT';

GRANT SELECT ON sap_config.v_matview_exposure TO sap_migration;

-- ---------- 5. security posture summary ----------
CREATE OR REPLACE VIEW sap_config.v_security_posture AS
SELECT 'unprotected_fact_tables' AS finding,
       count(*) AS count
  FROM sap_config.v_rls_coverage
 WHERE NOT rls_enabled OR NOT rls_forced OR policy_count = 0
UNION ALL
-- Only views reachable by an APPLICATION role can be a bypass route.
-- Admin views granted solely to sap_migration are excluded.
SELECT 'views_without_security_invoker',
       count(*)
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind = 'v' AND n.nspname LIKE 'sap_%'
   AND NOT coalesce((SELECT option_value::boolean
                       FROM pg_options_to_table(c.reloptions)
                      WHERE option_name = 'security_invoker'), false)
   AND EXISTS (
       SELECT 1 FROM aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
         JOIN pg_roles r ON r.oid = a.grantee
        WHERE r.rolname IN ('sap_app','sap_reporting','sap_worker')
          AND a.privilege_type = 'SELECT')
UNION ALL
SELECT 'matviews_exposed_to_app_roles',
       count(*) FROM sap_config.v_matview_exposure
UNION ALL
SELECT 'sap_roles_bypassing_rls',
       count(*) FROM pg_roles
 WHERE rolname LIKE 'sap_%' AND rolbypassrls;

GRANT SELECT ON sap_config.v_security_posture TO sap_migration;


-- ---------- 6. matview exposure is revoked by default ----------
-- Default privileges in PostgreSQL apply to matviews as well as tables,
-- so sap_worker / sap_reporting silently acquire SELECT on every new
-- materialised view. Because a matview CANNOT enforce RLS, that is a
-- standing cross-company bypass. Revoke centrally; re-grant only after
-- an explicit, documented review that the matview's grain is safe.
CREATE OR REPLACE FUNCTION sap_config.revoke_matview_exposure()
RETURNS integer LANGUAGE plpgsql AS $fn$
DECLARE
    m       record;
    revoked integer := 0;
BEGIN
    FOR m IN
        SELECT DISTINCT n.nspname AS sch, c.relname AS mv
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE c.relkind = 'm' AND n.nspname LIKE 'sap_%'
    LOOP
        EXECUTE format('REVOKE ALL ON %I.%I FROM sap_app, sap_worker, sap_reporting',
                       m.sch, m.mv);
        revoked := revoked + 1;
    END LOOP;
    RETURN revoked;
END
$fn$;

REVOKE EXECUTE ON FUNCTION sap_config.revoke_matview_exposure() FROM PUBLIC;

"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    raise NotImplementedError(
        "Removing these helpers would silently reopen the R-52 partition leak and the R-53 matview leak. Forward-fix only."
    )
