"""Schema ownership, role grants, and the gl_account_code rename

Revision ID: 0011
Revises: 0010
Created: 2026-12-05

Reversibility: REVERSIBLE - downgrade() renames the column back, revokes
every grant this revision makes, and returns schema ownership to the
migration role, restoring exactly the state revision 0010 alone produces.

Large-table impact: none. `ALTER TABLE ... RENAME COLUMN` is a catalogue-only
operation in PostgreSQL - it rewrites no rows and is O(1) regardless of table
size - and the grants and ownership changes touch catalogue entries only. The
rename does take an ACCESS EXCLUSIVE lock, so it must not run while a long
query holds the table; it is instantaneous once acquired. The only table
involved currently holds generated development rows.

WHY THIS REVISION EXISTS
    Revision 0010 was applied on 2026-12-05 at 08:16:38 IST and its file
    was then EDITED in place three times during development. The recorded
    checksum stopped matching the file, and `verify` reported
    MIGRATION_AMENDED - correctly: an applied migration is immutable, and
    an amended one means the file no longer describes what the database
    actually ran.

    The original 0010 was recovered byte-for-byte from the session
    transcript and restored; its sha256 again matches the recorded
    9f19df79...ce730. This revision carries the three changes that had
    been edited into it, as a NEW migration, which is the only way to
    apply them without rewriting history.

    No checksum record was deleted, replaced, or bypassed.

WHAT WAS EDITED INTO 0010, AND IS THEREFORE HERE
    1. Schema ownership. `CREATE SCHEMA` as the connected superuser leaves
       the schema owned by `postgres`, breaking the invariant that every
       sap_ schema is owned by sap_migration
       (test_schema_owned_by_migration_role).
    2. Role grants. Without them `sap_app` got "permission denied for
       schema sap_synthetic" - the pilot failed closed, which is the right
       direction to fail, but it still failed.
    3. `gl_account` -> `gl_account_code`. The Global Business Column
       Registry is the authority on the canonical name, and the registry
       says `gl_account_code`. The original column name was simply wrong.

REVERSIBILITY
    REVERSIBLE. downgrade() renames the column back, revokes the grants
    and returns ownership to the current user, restoring exactly the state
    0010 alone produces.

IDEMPOTENCE ACROSS BOTH PATHS
    This must work on a database that already ran the AMENDED 0010 (where
    the column is already `gl_account_code` and the grants already exist)
    AND on a fresh database that ran the ORIGINAL 0010 (where neither is
    true). Every statement below is therefore conditional. A plain
    `ALTER TABLE ... RENAME COLUMN` would abort the upgrade on
    sap_provision_test, which is the database this revision exists to
    repair.
"""
from __future__ import annotations

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels = None
depends_on = None


UPGRADE_SQL = """
-- ------------------------------------------------------------ ownership --
ALTER SCHEMA sap_auth      OWNER TO sap_migration;
ALTER SCHEMA sap_synthetic OWNER TO sap_migration;

-- -------------------------------------------------- gl_account_code rename --
-- Conditional: already renamed on a database that ran the amended 0010.
DO $$ BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'sap_synthetic'
          AND table_name   = 'fbl1n_line_item_synthetic'
          AND column_name  = 'gl_account'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'sap_synthetic'
          AND table_name   = 'fbl1n_line_item_synthetic'
          AND column_name  = 'gl_account_code'
    ) THEN
        ALTER TABLE sap_synthetic.fbl1n_line_item_synthetic
            RENAME COLUMN gl_account TO gl_account_code;
    END IF;
END $$;

-- ---------------------------------------------------------------- grants --
-- SELECT only for the reading roles. No INSERT/UPDATE/DELETE to sap_app or
-- sap_reporting: this is a read-only archive, and the synthetic table is
-- loaded by the worker.
GRANT USAGE ON SCHEMA sap_synthetic TO sap_app, sap_reporting, sap_worker;
GRANT SELECT ON sap_synthetic.fbl1n_line_item_synthetic
    TO sap_app, sap_reporting, sap_worker;
GRANT INSERT, UPDATE, DELETE ON sap_synthetic.fbl1n_line_item_synthetic
    TO sap_worker;

-- Auth tables: the application reads accounts and writes sessions, but must
-- NOT be able to grant itself permissions or rewrite the audit trail.
--
-- USAGE for all three application roles, because every sap_ schema is
-- required to be traversable by them (test_app_roles_have_usage). USAGE
-- alone confers NOTHING: without a table grant the role can name the schema
-- and read none of it, which is exactly the posture wanted for sap_worker
-- and sap_reporting here - neither has any business reading credentials or
-- sessions, and no table grant below gives them one.
GRANT USAGE ON SCHEMA sap_auth TO sap_app, sap_worker, sap_reporting;
GRANT SELECT ON sap_auth.user_account          TO sap_app;
GRANT SELECT ON sap_auth.user_role_grant       TO sap_app;
GRANT SELECT ON sap_auth.user_company_grant    TO sap_app;
GRANT SELECT ON sap_auth.user_source_grant     TO sap_app;
GRANT SELECT ON sap_auth.user_tcode_grant      TO sap_app;
-- Lockout bookkeeping is the only account state the application changes.
GRANT UPDATE (failed_attempts, locked_until, updated_at)
    ON sap_auth.user_account TO sap_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON sap_auth.user_session TO sap_app;
-- Append-only: INSERT but deliberately no UPDATE and no DELETE.
GRANT INSERT, SELECT ON sap_auth.audit_event TO sap_app;
GRANT USAGE, SELECT ON SEQUENCE sap_auth.audit_event_event_id_seq TO sap_app;
"""


DOWNGRADE_SQL = """
REVOKE ALL ON SEQUENCE sap_auth.audit_event_event_id_seq FROM sap_app;
REVOKE ALL ON sap_auth.audit_event      FROM sap_app;
REVOKE ALL ON sap_auth.user_session     FROM sap_app;
REVOKE UPDATE (failed_attempts, locked_until, updated_at)
    ON sap_auth.user_account FROM sap_app;
REVOKE ALL ON sap_auth.user_tcode_grant   FROM sap_app;
REVOKE ALL ON sap_auth.user_source_grant  FROM sap_app;
REVOKE ALL ON sap_auth.user_company_grant FROM sap_app;
REVOKE ALL ON sap_auth.user_role_grant    FROM sap_app;
REVOKE ALL ON sap_auth.user_account       FROM sap_app;
REVOKE USAGE ON SCHEMA sap_auth FROM sap_app, sap_worker, sap_reporting;

REVOKE ALL ON sap_synthetic.fbl1n_line_item_synthetic
    FROM sap_app, sap_reporting, sap_worker;
REVOKE USAGE ON SCHEMA sap_synthetic FROM sap_app, sap_reporting, sap_worker;

DO $$ BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'sap_synthetic'
          AND table_name   = 'fbl1n_line_item_synthetic'
          AND column_name  = 'gl_account_code'
    ) THEN
        ALTER TABLE sap_synthetic.fbl1n_line_item_synthetic
            RENAME COLUMN gl_account_code TO gl_account;
    END IF;
END $$;

-- Ownership returns to the role running the migration, which is the state
-- the original 0010 left behind.
DO $$ BEGIN
    EXECUTE format('ALTER SCHEMA sap_auth OWNER TO %I', current_user);
    EXECUTE format('ALTER SCHEMA sap_synthetic OWNER TO %I', current_user);
END $$;
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)
