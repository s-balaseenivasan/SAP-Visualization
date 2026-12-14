"""Re-assert revoke_partition_access so a long-lived database gets sap_worker

Revision ID: 0012
Revises: 0011
Created: 2026-12-05

Reversibility: FORWARD-FIX-ONLY
Large-table impact: none - a function definition plus catalogue-only REVOKEs

WHY THIS EXISTS

`sap_config.revoke_partition_access` is the R-52 control: application roles
must reach fact data through the partitioned PARENT, never a child partition
directly. Migration 0003 defines it and its current source revokes from
`sap_app, sap_reporting, sap_worker`.

Measured 2026-12-05: `sap_provision_test` held a body that revoked from
`sap_app, sap_reporting` ONLY - `sap_worker` was absent - so the function
looped over the partition, returned 1, and changed nothing. A security
control that reports success without effect is worse than an absent one.

Diagnosis, by measurement rather than inference:

* Both 0003 and 0006 checksums MATCH their files, so neither was amended.
* A database built fresh from the current files installs the CORRECT body,
  and the control works there: 4 worker grants on a child partition went to
  0.

So the code was never wrong. `sap_provision_test` simply predates 0003's
current content: `CREATE OR REPLACE` runs once, at the revision that
installs it, and a database already past 0003 never re-executes it. 0006
revoked the grants that existed at that moment but left the function stale,
so every partition created afterwards was unprotected by it.

This migration re-asserts the definition idempotently, which repairs any
database in that state while being a no-op for a correct one. It then
re-runs the revoke across existing partitions, because a stale function may
have left grants behind.
"""
from __future__ import annotations

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels = None
depends_on = None

FUNCTION_SQL = """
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
"""


def upgrade() -> None:
    # 1. Re-assert the definition. Idempotent: identical to 0003's current
    #    source, so a correct database is unchanged.
    op.execute(FUNCTION_SQL)

    # 2. Re-run the revoke over every existing child partition. A stale
    #    function may have returned success while leaving grants in place,
    #    so correcting the definition alone would not close the hole.
    op.execute(r"""
        DO $$
        DECLARE c record;
        BEGIN
            FOR c IN
                SELECT n.nspname AS sch, cl.relname AS tbl
                  FROM pg_inherits i
                  JOIN pg_class cl    ON cl.oid = i.inhrelid
                  JOIN pg_namespace n ON n.oid = cl.relnamespace
                 WHERE n.nspname LIKE 'sap\_%'
            LOOP
                EXECUTE format(
                    'REVOKE ALL ON %I.%I FROM sap_app, sap_reporting, sap_worker',
                    c.sch, c.tbl);
            END LOOP;
        END $$;
    """)


def downgrade() -> None:
    raise NotImplementedError(
        "Restoring a function that omits sap_worker would reopen R-52 for "
        "the worker role. Forward-fix only."
    )
