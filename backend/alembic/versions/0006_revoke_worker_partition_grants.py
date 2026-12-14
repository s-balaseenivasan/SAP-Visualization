"""Revoke direct child-partition grants from sap_worker

Revision ID: 0006
Revises: 0005
Created: 2026-12-04

Reversibility: FORWARD-FIX-ONLY
Large-table impact: none - catalogue-only REVOKE

Wave 1.3's revoke_partition_access() covered sap_app and sap_reporting but
not sap_worker, so the worker role retained direct SELECT on child
partitions - an R-52 bypass for that role. Found by the Wave 1.4 baseline
verifier when it refused to adopt the Wave 1.3 database.

sap_worker writes through the partitioned PARENT; tuple routing places the
row in the right child. Direct child access is never needed.
"""
from __future__ import annotations

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        DECLARE c record;
        BEGIN
            FOR c IN
                SELECT n.nspname AS sch, cl.relname AS tbl
                  FROM pg_inherits i
                  JOIN pg_class cl     ON cl.oid = i.inhrelid
                  JOIN pg_namespace n  ON n.oid = cl.relnamespace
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
        "Re-granting direct partition access would reopen R-52. Forward-fix only."
    )
