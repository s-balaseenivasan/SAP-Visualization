"""Give sap_staging the standard sap_migration ownership

Revision ID: 0014
Revises: 0013
Created: 2026-12-05

Reversibility: FORWARD-FIX-ONLY (ownership is restored to the running role on
                downgrade, which is what 0011 does for sap_auth/sap_synthetic)
Large-table impact: none - a single catalogue ownership change

WHY THIS EXISTS, AND WHY IT IS A SEPARATE REVISION

Revision 0013 created `sap_staging` but did not set its owner, so the schema
ended up owned by whichever role ran the migration - measured as `postgres`.
Every other `sap_` schema is owned by `sap_migration` (0001 for the
originals, 0011 for `sap_auth` and `sap_synthetic`), and the provisioning
test `test_schema_owned_by_migration_role` correctly failed.

The fix was first written INTO 0013. That was wrong, and the project's own
guard caught it: `test_every_recorded_checksum_matches_its_file` reported

    revision 0013 was applied with sha256 98f141b5d75d... but the file now
    hashes to 6c46b7bdd13a...

0013 was then restored byte-for-byte - its sha256 matches the recorded value
exactly - and the change moved here, which is precisely what that guard's
error message prescribes: *"An applied migration is immutable: restore the
original and put the change in a NEW revision."*

Recorded deliberately: no checksum row was deleted or altered to make this
pass. Editing an applied migration and re-recording its checksum is how a
migration history stops being evidence.
"""
from __future__ import annotations

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # IF EXISTS is not available for ALTER SCHEMA, and the schema is
    # guaranteed present by 0013, so a plain statement is correct here.
    op.execute("ALTER SCHEMA sap_staging OWNER TO sap_migration")


def downgrade() -> None:
    # Hand ownership back to the role running the downgrade, matching how
    # 0011 reverses the same change for sap_auth and sap_synthetic. Without
    # this, a downgrade would leave a schema the running role may not drop.
    op.execute(
        """
        DO $$
        BEGIN
            EXECUTE format(
                'ALTER SCHEMA sap_staging OWNER TO %I', current_user);
        END $$;
        """
    )
