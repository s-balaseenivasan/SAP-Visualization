"""Explicitly deny runtime roles access to migration metadata

Revision ID: 0008
Revises: 0007
Created: 2026-12-04

Reversibility: FORWARD-FIX-ONLY
Large-table impact: none - catalogue-only REVOKE

Wave 1.6 §2 requires that migration checksum records cannot be modified
by runtime application roles. They currently cannot - but only because
no grant happens to exist, which is an accident of ownership rather than
a stated rule. A future ALTER DEFAULT PRIVILEGES or a careless
GRANT ... ON ALL TABLES IN SCHEMA sap_config would silently hand write
access to the very records that prove the history was not tampered with.

This makes the denial explicit and therefore verifiable.
"""
from __future__ import annotations

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        REVOKE ALL ON sap_config.migration_checksum
            FROM sap_app, sap_worker, sap_reporting;
        REVOKE ALL ON sap_config.alembic_version
            FROM sap_app, sap_worker, sap_reporting;

        -- sap_migration may READ its own history but must not rewrite it;
        -- Alembic itself runs as the table owner.
        REVOKE INSERT, UPDATE, DELETE, TRUNCATE
            ON sap_config.migration_checksum FROM sap_migration;
    """)


def downgrade() -> None:
    raise NotImplementedError(
        "Re-granting write access to migration metadata would allow the "
        "integrity record to be rewritten. Forward-fix only."
    )
