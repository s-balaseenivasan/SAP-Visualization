"""Add missing query/cleanup indexes and persist MFA state on auth tables.

Revision ID: 0085
Revises: 0084
Create Date: 2026-12-15

WHY
---
1. `sap_auth.user_session` lacked an index on `expires_at`, forcing a full
   table scan on every login cleanup (`DELETE ... WHERE expires_at <= ...`).
2. `sap_auth.audit_event` carried only `(occurred_at DESC)`, scanning past
   non-matching rows when filtering by `event_type` or `user_id`.
3. `materials_management.me80fn_purchase_order`, `materials_management.me80fn`,
   and `custom_reports.zqm36` lacked `(company_code, <date/version>, fact_id)`
   indexes, forcing sequential scans on `me80fn_report` and `zqm36` date-range
   queries.
4. `sap_auth.user_account` and `sap_auth.user_session` gain `mfa_enabled`,
   `totp_secret`, and `mfa_verified` columns to enforce `local_auth_require_mfa`
   across restarts and worker processes.

Reversibility: FULL. `downgrade()` drops the added indexes and MFA columns.
Large-table impact: LOW to MODERATE. Adds B-tree indexes with `IF NOT EXISTS`; on large live deployments (`me80fn`, `me80fn_purchase_order`, `zqm36`), pre-build those indexes `CONCURRENTLY` during a maintenance window before running `alembic upgrade head`. `sap_auth` DDL sets `DEFAULT false` / nullable metadata-only columns.
"""
from __future__ import annotations

from alembic import op

revision = "0085"
down_revision = "0084"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_user_session_expires "
        "ON sap_auth.user_session (expires_at)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_audit_event_type_time "
        "ON sap_auth.audit_event (event_type, occurred_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_audit_event_user_time "
        "ON sap_auth.audit_event (user_id, occurred_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_me80fn_scope "
        "ON materials_management.me80fn (company_code, dataset_version_id, fact_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_me80fn_po_scope "
        "ON materials_management.me80fn_purchase_order (company_code, document_date, fact_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_zqm36_scope "
        "ON custom_reports.zqm36 (company_code, goods_issue_date, fact_id)"
    )
    op.execute(
        "ALTER TABLE sap_auth.user_account "
        "ADD COLUMN IF NOT EXISTS mfa_enabled boolean NOT NULL DEFAULT false, "
        "ADD COLUMN IF NOT EXISTS totp_secret text"
    )
    op.execute(
        "ALTER TABLE sap_auth.user_session "
        "ADD COLUMN IF NOT EXISTS mfa_verified boolean NOT NULL DEFAULT true"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE sap_auth.user_session DROP COLUMN IF EXISTS mfa_verified")
    op.execute(
        "ALTER TABLE sap_auth.user_account "
        "DROP COLUMN IF EXISTS totp_secret, "
        "DROP COLUMN IF EXISTS mfa_enabled"
    )
    op.execute("DROP INDEX IF EXISTS custom_reports.ix_zqm36_scope")
    op.execute("DROP INDEX IF EXISTS materials_management.ix_me80fn_po_scope")
    op.execute("DROP INDEX IF EXISTS materials_management.ix_me80fn_scope")
    op.execute("DROP INDEX IF EXISTS sap_auth.ix_audit_event_user_time")
    op.execute("DROP INDEX IF EXISTS sap_auth.ix_audit_event_type_time")
    op.execute("DROP INDEX IF EXISTS sap_auth.ix_user_session_expires")
