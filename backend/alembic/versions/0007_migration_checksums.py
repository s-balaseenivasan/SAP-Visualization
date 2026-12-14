"""Migration checksum registry for immutability enforcement

Revision ID: 0007
Revises: 0006
Created: 2026-12-04

Reversibility: REVERSIBLE
Large-table impact: none - one small catalogue table

Records a SHA-256 per revision file when it is applied, so a later edit to
an already-applied revision is DETECTABLE rather than silent. Alembic
tracks only which version_num is current; it does not notice that the file
behind it changed.
"""
from __future__ import annotations

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS sap_config.migration_checksum (
            revision     varchar(32)  PRIMARY KEY,
            filename     text         NOT NULL,
            sha256       char(64)     NOT NULL,
            applied_at   timestamptz  NOT NULL DEFAULT now(),
            applied_by   text         NOT NULL DEFAULT current_user
        );

        COMMENT ON TABLE sap_config.migration_checksum IS
          'SHA-256 of each revision file at apply time. A mismatch means an '
          'already-applied revision has been edited - see '
          'docs/migration-immutability-policy.md';
    """)
    op.execute("""
        GRANT SELECT ON sap_config.migration_checksum TO sap_migration;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sap_config.migration_checksum;")
