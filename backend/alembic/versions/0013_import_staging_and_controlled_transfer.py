"""Import staging schema and the controlled staging->target transfer

Revision ID: 0013
Revises: 0012
Created: 2026-12-05

Reversibility: REVERSIBLE - creates a schema and one policy; downgrade drops
                both. No business data is touched.
Large-table impact: none - DDL and catalogue grants only

WHY THIS EXISTS

Wave C5 loads data with `COPY ... FROM STDIN`. It cannot COPY into the fact
table. Measured 2026-12-05 against `sap_provision_test`:

    BEGIN;
    SET LOCAL ROLE sap_worker;
    INSERT INTO sap_synthetic.fbl1n_line_item_synthetic (...) VALUES (...);
    -- ERROR:  new row violates row-level security policy
    --         for table "fbl1n_line_item_synthetic"
    ROLLBACK;

Why, measured rather than assumed:

* `pg_class.relrowsecurity = t` AND `relforcerowsecurity = t`.
* Exactly ONE policy exists on the table, and it is `FOR SELECT`.
* No role has `rolbypassrls` - checked across all five `sap_*` roles.

Under FORCE row-level security a write needs a permissive policy for that
command. There is none for INSERT, so every insert is refused. That is the
database working correctly, not a defect.

THE THREE WRONG FIXES, AND WHY EACH IS REFUSED

1. `ALTER ROLE sap_worker BYPASSRLS` - gives the ETL role blanket authority
   to read and write every company's data, which is precisely R-52.
2. `ALTER TABLE ... NO FORCE ROW LEVEL SECURITY` - the table owner would then
   bypass its own policies.
3. A permissive `FOR INSERT ... WITH CHECK (true)` policy - lets the worker
   write a row for any company, so company authorization would hold on read
   but not on write.

THE FIX APPLIED HERE

A per-run UNLOGGED staging table in a dedicated `sap_staging` schema that
only `sap_worker` may use, plus a narrow INSERT policy on the target whose
`WITH CHECK` applies the SAME company and source scope the SELECT policy
applies. So the transfer is still policy-checked row by row: a row whose
`company_code` is outside the session's granted scope is refused on write,
exactly as it would be hidden on read.

`sap_app` and `sap_reporting` get NOTHING on `sap_staging`: unpublished,
mid-validation rows must not be reachable by a retrieval role (owner §13,
"Do not expose partially imported data").
"""
from __future__ import annotations

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels = None
depends_on = None


UPGRADE_SQL = r"""
-- ------------------------------------------------- staging schema --------
CREATE SCHEMA IF NOT EXISTS sap_staging;

COMMENT ON SCHEMA sap_staging IS
    'Import staging only. Per-run UNLOGGED tables holding rows mid-'
    'validation. Never a retrieval source: sap_app and sap_reporting hold '
    'no privileges here, so partially imported data cannot be read through '
    'the application.';

-- Least privilege: the ETL worker may create and use its own staging
-- tables. Retrieval roles are deliberately absent.
GRANT USAGE, CREATE ON SCHEMA sap_staging TO sap_worker;
REVOKE ALL ON SCHEMA sap_staging FROM PUBLIC;

-- Belt and braces: if a future migration creates a table here, retrieval
-- roles still get nothing by default.
ALTER DEFAULT PRIVILEGES IN SCHEMA sap_staging
    REVOKE ALL ON TABLES FROM PUBLIC;

-- --------------------------------- controlled transfer INSERT policy -----
-- Applies the SAME scope predicate the SELECT policy applies, so the
-- staging -> target transfer is policy-checked per row. This does NOT
-- bypass RLS; it defines the only authorized way in.
CREATE OR REPLACE FUNCTION sap_config.apply_business_fact_insert_policy(
    target_schema text,
    target_table  text
) RETURNS void LANGUAGE plpgsql AS $fn$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema = target_schema
           AND table_name   = target_table
           AND column_name  = 'company_code'
    ) OR NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema = target_schema
           AND table_name   = target_table
           AND column_name  = 'source_system'
    ) THEN
        RAISE EXCEPTION
          'table %.% must have company_code and source_system to be '
          'RLS-protected on INSERT', target_schema, target_table;
    END IF;

    EXECUTE format('DROP POLICY IF EXISTS p_company_source_insert ON %I.%I',
                   target_schema, target_table);
    -- sap_worker ONLY. sap_app and sap_reporting must never write a fact
    -- row: this is a read-only archive platform.
    EXECUTE format($p$
        CREATE POLICY p_company_source_insert ON %I.%I
        FOR INSERT TO sap_worker
        WITH CHECK (company_code = ANY (sap_config.current_company_codes())
                AND source_system = ANY (sap_config.current_source_systems()))
    $p$, target_schema, target_table);
END
$fn$;

REVOKE EXECUTE ON FUNCTION
    sap_config.apply_business_fact_insert_policy(text,text) FROM PUBLIC;

-- Apply it to the synthetic pilot table.
SELECT sap_config.apply_business_fact_insert_policy(
    'sap_synthetic', 'fbl1n_line_item_synthetic');

-- The worker needs INSERT on the target for the transfer; it already has
-- it, but state it explicitly so a fresh database matches.
GRANT INSERT ON sap_synthetic.fbl1n_line_item_synthetic TO sap_worker;
"""


DOWNGRADE_SQL = r"""
DROP POLICY IF EXISTS p_company_source_insert
    ON sap_synthetic.fbl1n_line_item_synthetic;
DROP FUNCTION IF EXISTS
    sap_config.apply_business_fact_insert_policy(text,text);
DROP SCHEMA IF EXISTS sap_staging CASCADE;
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    # CASCADE is scoped to sap_staging, which holds only transient per-run
    # staging tables. No business data lives here.
    op.execute(DOWNGRADE_SQL)
