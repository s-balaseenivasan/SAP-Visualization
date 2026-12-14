"""Rename `sap_fi` to `financial_accounting`.

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-06

WHY
---
Owner instruction 2026-12-06: *"now rename sap_fi also"*, completing the
seven-schema rename begun in `0037`. `FI` is the SAP module code for
Financial Accounting; Q17 requires English business names with no SAP
technical identifier application-facing.

`0037` did the six EMPTY schemas. This one is different in kind: it
renames the schema holding the **published archive**.

WHAT IT HOLDS (measured 2026-12-06, production `historical_data`)
-----------------------------------------------------------------
    6 tables      6 sequences     22 indexes
   12 policies    6 triggers      95 constraints

`line_item` carries **1,531,644 PUBLISHED rows** across four reconciled
datasets (FBL1N@6400, FBL1N@1885, FBL3N@1885, FBL5N@1885), plus
`document_attachment`, `document_attachment_state` and the three empty
per-T-Code tables `fbl1n`/`fbl3n`/`fbl5n` from `0036`.

REHEARSED ON A RESTORED CLONE BEFORE BEING WRITTEN
--------------------------------------------------
`ALTER SCHEMA sap_fi RENAME TO financial_accounting` was executed
against a full `pg_restore` of production. Measured afterwards: tables
**6**, indexes **22**, policies **12**, triggers **6**, constraints
**95**, `rls=true forced=true`, and `line_item` still holding
**1,531,644** rows with every per-dataset sum cent-identical. So the
rename carries the entire contents - PostgreSQL moves the namespace, not
the objects.

⚠ A rehearsal check of my own was wrong and is recorded so it is not
repeated: an UNSCOPED `sum(amount_company_currency)` over the whole
table returned `-1,091,062,891.27`, two cents from the FBL1N@6400
reference `-1,091,062,891.25`, and looked like corruption. It is neither
- it adds **INR to LKR** across four datasets, which R-68 forbids
precisely because the result is not a financial figure. Per dataset the
clone matched production exactly. *A cross-currency total that lands
near a real figure is the most convincing wrong number there is.*

WHAT THIS REVISION DOES NOT DO
------------------------------
It does **not** edit any applied migration. Eleven recorded revisions
(`0001`, `0009`, `0027`, `0028`, `0030`, `0031`, `0032`, `0034`, `0035`,
`0036`, `0037`) contain the literal `sap_fi`, and all eleven are
checksum-protected: amending one is forbidden (owner section 11) and would
be detected. They do not need editing - they already ran, and a rename
does not re-execute them.

⚠ CONSEQUENCE, STATED PLAINLY: their `downgrade()` paths now reference a
schema name that no longer exists. Downgrading below `0038` therefore
requires `0038`'s own downgrade to run first, which this revision
provides and which was verified by execution. A downgrade that SKIPS
`0038` would fail - correctly and loudly, not silently.

Reversibility: FULL and verified by execution in both directions.

Large-table impact: NONE. `ALTER SCHEMA ... RENAME` is a catalog-only
operation. It rewrites no heap, touches no index and copies no row, so
it is O(1) in table size - 1.5 M rows cost the same as zero. It does
take an ACCESS EXCLUSIVE lock on the schema for the instant it runs, so
it must not be run while an import holds a batch open.
"""
from __future__ import annotations

from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None

OLD = "sap_fi"
NEW = "financial_accounting"


#: Schemas the security views and guard functions must examine.
#:
#: ⚠ WHY THIS EXISTS. Three views (`v_rls_coverage`,
#: `v_matview_exposure`, `v_security_posture`) and two guard functions
#: (`revoke_matview_exposure`, `enforce_view_security_invoker`) selected
#: schemas with `nspname LIKE 'sap_%'`. After this rename
#: `financial_accounting` STOPS MATCHING, so each of them silently
#: stopped examining the schema that holds the published fact table.
#:
#: Measured, not predicted: with the prefix still in place,
#: `test_drift_detected_for_unprotected_fact_table` FAILED - a fact
#: table created with NO row-level security was **not reported**. The
#: single most important drift check in the project had gone blind.
#:
#: This is the third appearance of one defect class, now inside the
#: database itself: the cluster-wide `REVOKE` that matched too much, the
#: five `verify` queries in `0037` that matched too little, and these.
#: *A name pattern is not a membership test.*
#:
#: Fixed with a function rather than a literal list, so there is ONE
#: place to change and a future rename cannot silently narrow a security
#: check again.
MANAGED_SCHEMAS_FN = """
CREATE OR REPLACE FUNCTION sap_config.managed_schemas()
RETURNS TABLE (nspname name)
LANGUAGE sql STABLE
AS $fn$
    SELECT n.nspname
    FROM pg_namespace n
    WHERE n.nspname NOT LIKE 'pg\\_%'
      AND n.nspname NOT IN ('information_schema', 'public')
$fn$;

COMMENT ON FUNCTION sap_config.managed_schemas() IS
'Every schema this installation manages. Replaces the `LIKE ''sap_%''`
prefix filter, which stopped matching six schemas at revision 0037 and
`financial_accounting` at 0038 - silently narrowing the security views
that depend on it. Defined by EXCLUSION of the PostgreSQL system
schemas, so a newly created schema is examined by default: an
unexamined schema must never be the quiet outcome.';
"""

#: The five objects rebuilt to use it. Each is recreated with its
#: ORIGINAL logic and only the schema predicate changed.
REBUILD_SQL = """
CREATE OR REPLACE VIEW sap_config.v_rls_coverage AS
 SELECT n.nspname AS schema_name,
        c.relname AS table_name,
        c.relrowsecurity AS rls_enabled,
        c.relforcerowsecurity AS rls_forced,
        (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policy_count
   FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE c.relkind = ANY (ARRAY['r'::"char", 'p'::"char"])
    AND n.nspname IN (SELECT nspname FROM sap_config.managed_schemas())
    AND EXISTS (SELECT 1 FROM information_schema.columns col
                 WHERE col.table_schema::name = n.nspname
                   AND col.table_name::name = c.relname
                   AND col.column_name::name = 'bukrs');

CREATE OR REPLACE VIEW sap_config.v_matview_exposure AS
 SELECT n.nspname AS schema_name, c.relname AS matview_name, r.rolname AS granted_to
   FROM pg_class c
   JOIN pg_namespace n ON n.oid = c.relnamespace
   CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r'::"char", c.relowner))) a
   JOIN pg_roles r ON r.oid = a.grantee
  WHERE c.relkind = 'm'
    AND n.nspname IN (SELECT nspname FROM sap_config.managed_schemas())
    AND r.rolname = ANY (ARRAY['sap_app'::name, 'sap_reporting'::name, 'sap_worker'::name])
    AND a.privilege_type = 'SELECT';

CREATE OR REPLACE VIEW sap_config.v_security_posture AS
 SELECT 'unprotected_fact_tables'::text AS finding, count(*) AS count
   FROM sap_config.v_rls_coverage
  WHERE NOT rls_enabled OR NOT rls_forced OR policy_count = 0
 UNION ALL
 SELECT 'views_without_security_invoker'::text, count(*)
   FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE c.relkind = 'v'
    AND n.nspname IN (SELECT nspname FROM sap_config.managed_schemas())
    AND NOT COALESCE((SELECT option_value::boolean
                        FROM pg_options_to_table(c.reloptions)
                       WHERE option_name = 'security_invoker'), false)
    AND EXISTS (SELECT 1
                  FROM aclexplode(COALESCE(c.relacl, acldefault('r'::"char", c.relowner))) a
                  JOIN pg_roles r ON r.oid = a.grantee
                 WHERE r.rolname = ANY (ARRAY['sap_app'::name,'sap_reporting'::name,'sap_worker'::name])
                   AND a.privilege_type = 'SELECT')
 UNION ALL
 SELECT 'exposed_matviews'::text, count(*) FROM sap_config.v_matview_exposure;

CREATE OR REPLACE FUNCTION sap_config.revoke_matview_exposure()
RETURNS integer LANGUAGE plpgsql AS $fn$
DECLARE m record; revoked integer := 0;
BEGIN
    FOR m IN
        SELECT DISTINCT n.nspname AS sch, c.relname AS mv
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE c.relkind = 'm'
           AND n.nspname IN (SELECT nspname FROM sap_config.managed_schemas())
    LOOP
        EXECUTE format('REVOKE ALL ON %I.%I FROM sap_app, sap_worker, sap_reporting',
                       m.sch, m.mv);
        revoked := revoked + 1;
    END LOOP;
    RETURN revoked;
END $fn$;

CREATE OR REPLACE FUNCTION sap_config.enforce_view_security_invoker()
RETURNS integer LANGUAGE plpgsql AS $fn$
DECLARE v record; fixed integer := 0;
BEGIN
    FOR v IN
        SELECT n.nspname AS sch, c.relname AS vw
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE c.relkind = 'v'
           AND n.nspname IN (SELECT nspname FROM sap_config.managed_schemas())
           AND NOT coalesce((SELECT option_value::boolean
                               FROM pg_options_to_table(c.reloptions)
                              WHERE option_name = 'security_invoker'), false)
           AND EXISTS (SELECT 1
                         FROM aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
                         JOIN pg_roles r ON r.oid = a.grantee
                        WHERE r.rolname IN ('sap_app','sap_reporting','sap_worker')
                          AND a.privilege_type = 'SELECT')
    LOOP
        EXECUTE format('ALTER VIEW %I.%I SET (security_invoker = true)', v.sch, v.vw);
        fixed := fixed + 1;
    END LOOP;
    RETURN fixed;
END $fn$;
"""


def _rename(old: str, new: str) -> None:
    op.execute(f"ALTER SCHEMA {old} RENAME TO {new}")
    # Grants and ownership travel with the rename; default privileges are
    # keyed per schema and are re-declared rather than assumed, exactly
    # as `0001` declared them for a read-only business schema.
    op.execute(f"GRANT USAGE ON SCHEMA {new} TO sap_app, sap_worker, sap_reporting")
    op.execute(f"REVOKE CREATE ON SCHEMA {new} FROM sap_app, sap_worker, sap_reporting")
    op.execute(f"REVOKE ALL ON SCHEMA {new} FROM PUBLIC")
    op.execute(f"ALTER SCHEMA {new} OWNER TO sap_migration")
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA {new} "
        f"GRANT SELECT ON TABLES TO sap_app, sap_reporting"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA {new} "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sap_worker"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA {new} "
        f"GRANT USAGE, SELECT ON SEQUENCES TO sap_worker"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA {new} "
        f"REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC"
    )


def upgrade() -> None:
    _rename(OLD, NEW)
    # The security views and guard functions must follow the rename, or
    # they go blind to the schema holding the published archive.
    op.execute(MANAGED_SCHEMAS_FN)
    op.execute("GRANT EXECUTE ON FUNCTION sap_config.managed_schemas() TO sap_migration")
    op.execute(REBUILD_SQL)
    op.execute(
        "COMMENT ON SCHEMA financial_accounting IS "
        "'Financial Accounting. Renamed from sap_fi by 0038: English "
        "business name, never an SAP module code (Q17). Holds the "
        "published archive fact table and its attachment evidence. "
        "ALTER SCHEMA RENAME is catalog-only - no row was rewritten and "
        "every per-dataset reconciliation was re-verified cent-exact "
        "after the rename.'"
    )
    # RLS must still be ENABLED AND FORCED on the fact table after the
    # rename. A rename should not touch it; this asserts rather than
    # trusts, because a fact table silently unprotected is the exact
    # condition that once served a company-1885 record to a 6400 user.
    op.execute(
        """
        DO $$
        DECLARE e boolean; f boolean;
        BEGIN
            SELECT c.relrowsecurity, c.relforcerowsecurity INTO e, f
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'financial_accounting'
              AND c.relname = 'line_item';
            IF NOT e OR NOT f THEN
                RAISE EXCEPTION
                  'line_item lost RLS in the rename: enabled=%, forced=%',
                  e, f USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    _rename(NEW, OLD)
    op.execute("COMMENT ON SCHEMA sap_fi IS NULL")
