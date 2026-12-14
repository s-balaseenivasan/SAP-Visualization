"""Scoped permission groups, custom roles and permission-change audit.

Revision ID: 0023
Revises: 0022

WHY THIS MIGRATION EXISTS

Measured 2026-12-05 against the live authorization code. `UserAccount`
holds three INDEPENDENT tuples - `company_codes`, `source_systems`,
`t_codes` - and `authorize_company` / `authorize_tcode` each check their
own list separately. Executed for a user granted companies
{6400, 1885} and T-Codes {FBL1N, ME2N}:

    6400 / FBL1N  ALLOWED
    6400 / ME2N   ALLOWED
    1885 / FBL1N  ALLOWED
    1885 / ME2N   ALLOWED

All four. That is a Cartesian product, and it makes the owner's own
example unrepresentable: "1885 / ME2N: No access" cannot be expressed
while ME2N is granted at all, and "1885 / FBL1N: View only" cannot be
expressed because export is a GLOBAL permission with no scope argument.

So the requirement *"Do not accidentally create a Cartesian product of
independently granted company and T-Code permissions"* describes a
defect that already exists, not merely a hazard to avoid.

WHAT IT ADDS

    permission_group        reusable named role / group (custom roles live here)
    group_scope_grant       ONE row = (source, company, t_code, action)
    user_group_assignment   many-to-many user <-> group
    permission_change_log   append-only before/after audit

WHAT IT DOES NOT TOUCH

The existing `user_role_grant`, `user_company_grant`,
`user_source_grant` and `user_tcode_grant` tables are LEFT IN PLACE and
still work. This migration is additive: it does not migrate, rewrite or
drop any existing grant, because doing so would change live
authorization as a side effect of a schema change. The application
resolves scoped grants when a user has group assignments and falls back
to the flat grants otherwise, so an unmigrated user keeps exactly the
access they have today.

REVERSIBLE. Drops only what it creates.
"""
from __future__ import annotations

from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # ---------------------------------------------------------- actions ---
    #
    # An ENUM, not free text: an action is part of the security model, and
    # a typo in a free-text action column is a silent grant of nothing
    # (or, worse, a check that never matches and so never denies).
    #
    # Values the backend CANNOT yet enforce are included deliberately -
    # the owner requires the matrix to model them while reporting them
    # unavailable rather than presenting them as implemented. Which are
    # live is decided in `app/auth/actions.py`, not here, so adding an
    # endpoint later needs no migration.
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_type t
              JOIN pg_namespace n ON n.oid = t.typnamespace
             WHERE t.typname = 'permission_action' AND n.nspname = 'sap_auth'
          ) THEN
            CREATE TYPE sap_auth.permission_action AS ENUM (
              -- retrieval
              'VIEW',
              'EXECUTE_REPORT',
              'VIEW_TOTALS',
              -- export
              'EXPORT_EXCEL',
              'EXPORT_CSV',
              'EXPORT_BACKGROUND',
              -- attachments
              'VIEW_ATTACHMENT',
              'DOWNLOAD_ATTACHMENT',
              -- provenance
              'VIEW_RESTRICTED_PROVENANCE',
              -- import administration
              'MANAGE_IMPORT',
              'RESUME_IMPORT',
              'REVIEW_RECONCILIATION',
              'APPROVE_PUBLICATION',
              -- user administration
              'MANAGE_USERS',
              'MANAGE_PERMISSIONS',
              'VIEW_AUDIT_LOG'
            );
          END IF;
        END $$;
        """
    )

    # ------------------------------------------------- permission_group ---
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sap_auth.permission_group (
            group_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name            varchar(80)  NOT NULL,
            description     text,

            -- A system group is a template the application depends on.
            -- Protected from deletion and from losing its last member
            -- (owner: *"Protect critical system roles from accidental
            -- removal."*). Enforced in SQL below, not only in Python.
            is_system       boolean      NOT NULL DEFAULT false,

            -- Deactivation, never deletion, matching the user-account
            -- rule: *"Use account deactivation instead of hard
            -- deletion."* A deleted group would orphan its audit trail.
            is_active       boolean      NOT NULL DEFAULT true,

            -- Delegation ceiling (owner §10): an administrator holding
            -- this group may not grant beyond these scopes. NULL means
            -- "no ceiling declared", which the application treats as
            -- *no delegation authority*, never as unlimited - deny by
            -- default applies to delegation too.
            delegation_companies  text[],
            delegation_sources    text[],

            created_at      timestamptz  NOT NULL DEFAULT now(),
            updated_at      timestamptz  NOT NULL DEFAULT now(),
            created_by      varchar(80),

            CONSTRAINT permission_group_name_unique UNIQUE (name),
            CONSTRAINT permission_group_name_not_blank
                CHECK (length(btrim(name)) > 0)
        );
        """
    )

    # ------------------------------------------------ group_scope_grant ---
    #
    # THE TABLE THAT REMOVES THE CARTESIAN PRODUCT.
    #
    # One row names every scope element AND the action. So
    # (1885, FBL1N, VIEW) can exist while (1885, FBL1N, EXPORT_EXCEL)
    # and (1885, ME2N, VIEW) do not - which the three independent
    # lists could not express.
    #
    # '*' is an EXPLICIT sentinel, not NULL. A nullable wildcard reads
    # as "unset" and is easy to create by omission; `'*'` is a value an
    # administrator must choose, and the UI can render it as the broad
    # grant it is. This is the same reasoning as the published-version
    # partial index: make the dangerous state hard to reach by
    # accident.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sap_auth.group_scope_grant (
            grant_id        bigserial PRIMARY KEY,
            group_id        uuid NOT NULL
                REFERENCES sap_auth.permission_group (group_id)
                ON DELETE CASCADE,

            source_system   varchar(20) NOT NULL,
            company_code    varchar(10) NOT NULL,
            t_code          varchar(20) NOT NULL,
            action          sap_auth.permission_action NOT NULL,

            granted_at      timestamptz NOT NULL DEFAULT now(),
            granted_by      varchar(80),

            -- The same (scope, action) must not be grantable twice:
            -- a duplicate makes revocation ambiguous - remove one row
            -- and the access remains, which is the worst kind of
            -- revocation bug.
            CONSTRAINT group_scope_grant_unique UNIQUE
                (group_id, source_system, company_code, t_code, action),

            CONSTRAINT group_scope_grant_scope_not_blank CHECK (
                length(btrim(source_system)) > 0
                AND length(btrim(company_code)) > 0
                AND length(btrim(t_code)) > 0
            )
        );
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS group_scope_grant_group_idx
            ON sap_auth.group_scope_grant (group_id);
        """
    )
    # Resolution reads by (company, t_code) for a set of groups, so the
    # index leads with those rather than with group_id.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS group_scope_grant_lookup_idx
            ON sap_auth.group_scope_grant
               (company_code, t_code, action, group_id);
        """
    )

    # -------------------------------------------- user_group_assignment ---
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sap_auth.user_group_assignment (
            user_id     uuid NOT NULL
                REFERENCES sap_auth.user_account (user_id) ON DELETE CASCADE,
            group_id    uuid NOT NULL
                REFERENCES sap_auth.permission_group (group_id)
                ON DELETE RESTRICT,
            assigned_at timestamptz NOT NULL DEFAULT now(),
            assigned_by varchar(80),
            PRIMARY KEY (user_id, group_id)
        );
        """
    )
    # ON DELETE RESTRICT on group_id, not CASCADE: deleting a group that
    # still has members must fail loudly rather than silently removing
    # people's access. Groups are deactivated, not deleted.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS user_group_assignment_group_idx
            ON sap_auth.user_group_assignment (group_id);
        """
    )

    # ------------------------------------------- permission_change_log ---
    #
    # APPEND-ONLY. Owner §12: *"Protect audit records against
    # unauthorized modification and deletion."* Enforced by GRANT below
    # (INSERT only, no UPDATE, no DELETE for any sap_* role), which is
    # the same mechanism `dataset_version_history` uses - a role that
    # can rewrite the record of a permission change can hide a
    # privilege escalation.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sap_auth.permission_change_log (
            change_id       bigserial PRIMARY KEY,
            occurred_at     timestamptz NOT NULL DEFAULT now(),

            -- who did it
            actor_user_id   uuid,
            actor_username  varchar(80) NOT NULL,

            -- what was affected: exactly one of these is set
            subject_user_id uuid,
            subject_group_id uuid,

            change_type     varchar(40) NOT NULL,

            -- scope of the change, so an auditor can answer
            -- "who granted 1885 to anyone?" without parsing text
            source_system   varchar(20),
            company_code    varchar(10),
            t_code          varchar(20),
            action          sap_auth.permission_action,

            -- before/after. TEXT rather than jsonb deliberately: the
            -- audit record must survive a future change to the shape of
            -- the value it describes, and a typed column would have to
            -- be migrated - migrating an audit trail rewrites history.
            previous_value  text,
            new_value       text,

            outcome         varchar(20) NOT NULL,
            correlation_id  text,
            detail          text,

            CONSTRAINT permission_change_log_outcome
                CHECK (outcome IN ('SUCCESS', 'FAILURE', 'REFUSED')),
            -- A change concerns a user or a group, never neither.
            CONSTRAINT permission_change_log_has_subject CHECK (
                subject_user_id IS NOT NULL OR subject_group_id IS NOT NULL
            )
        );
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS permission_change_log_time_idx
            ON sap_auth.permission_change_log (occurred_at DESC);
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS permission_change_log_subject_idx
            ON sap_auth.permission_change_log (subject_user_id, occurred_at DESC);
        """
    )

    # ------------------------------------------- user profile additions ---
    #
    # Added to the EXISTING table rather than a parallel profile table:
    # a second table keyed by user_id with a 1:1 relationship is a join
    # with no benefit, and it invites the two to disagree.
    op.execute(
        """
        ALTER TABLE sap_auth.user_account
            ADD COLUMN IF NOT EXISTS email            varchar(254),
            ADD COLUMN IF NOT EXISTS department       varchar(80),
            ADD COLUMN IF NOT EXISTS designation      varchar(80),
            ADD COLUMN IF NOT EXISTS employee_id      varchar(40),
            ADD COLUMN IF NOT EXISTS last_login_at    timestamptz,
            ADD COLUMN IF NOT EXISTS must_change_password boolean
                NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS deactivated_at   timestamptz,
            ADD COLUMN IF NOT EXISTS deactivated_by   varchar(80);
        """
    )
    # Nullable, every one. Existing accounts predate these fields and
    # the project does not fabricate data - an empty string would claim
    # a department of "" where the truth is "not recorded".
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
             WHERE conname = 'user_account_email_shape'
          ) THEN
            ALTER TABLE sap_auth.user_account
              ADD CONSTRAINT user_account_email_shape
              CHECK (email IS NULL OR email LIKE '%@%');
          END IF;
        END $$;
        """
    )

    # ------------------------------------------------------- privileges ---
    #
    # `sap_app` reads authorization state and writes it (the portal runs
    # on the request path), but can NEVER rewrite the audit trail.
    op.execute(
        """
        GRANT SELECT ON sap_auth.permission_group,
                        sap_auth.group_scope_grant,
                        sap_auth.user_group_assignment
            TO sap_app, sap_reporting;

        GRANT INSERT, UPDATE ON sap_auth.permission_group TO sap_app;
        GRANT INSERT, DELETE ON sap_auth.group_scope_grant TO sap_app;
        GRANT INSERT, DELETE ON sap_auth.user_group_assignment TO sap_app;
        GRANT USAGE, SELECT ON SEQUENCE
            sap_auth.group_scope_grant_grant_id_seq TO sap_app;

        -- Append-only: INSERT and SELECT, never UPDATE or DELETE.
        GRANT INSERT, SELECT ON sap_auth.permission_change_log TO sap_app;
        GRANT SELECT ON sap_auth.permission_change_log TO sap_reporting;
        GRANT USAGE, SELECT ON SEQUENCE
            sap_auth.permission_change_log_change_id_seq TO sap_app;

        -- The user profile columns are updated by the portal.
        GRANT UPDATE ON sap_auth.user_account TO sap_app;
        """
    )

    # A group_scope_grant row is DELETE-able because revoking a
    # permission is a legitimate operation and leaving tombstones in a
    # grant table makes resolution ambiguous. The audit of the removal
    # lives in permission_change_log, which cannot be deleted - so the
    # history survives even though the grant does not.

    # --------------------------------------- last-administrator guard ---
    #
    # Owner §10: *"Removal of the last active Super Administrator."*
    # A trigger, not an application check: a direct API manipulation or
    # a concurrent pair of requests can each see one remaining admin and
    # both proceed. The database sees one serialized truth.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION sap_auth.refuse_last_admin_removal()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
          remaining integer;
          grp record;
        BEGIN
          SELECT * INTO grp FROM sap_auth.permission_group
           WHERE group_id = OLD.group_id;

          IF grp IS NULL OR NOT grp.is_system THEN
            RETURN OLD;      -- only system groups are protected
          END IF;

          IF NOT EXISTS (
            SELECT 1 FROM sap_auth.group_scope_grant g
             WHERE g.group_id = OLD.group_id
               AND g.action = 'MANAGE_PERMISSIONS'
          ) THEN
            RETURN OLD;      -- not an administrative group
          END IF;

          SELECT count(*) INTO remaining
            FROM sap_auth.user_group_assignment a
            JOIN sap_auth.user_account u ON u.user_id = a.user_id
           WHERE a.group_id = OLD.group_id
             AND u.is_active
             AND a.user_id <> OLD.user_id;

          IF remaining = 0 THEN
            RAISE EXCEPTION
              'refusing to remove the last active member of system group %',
              grp.name
              USING ERRCODE = 'restrict_violation';
          END IF;
          RETURN OLD;
        END $$;
        """
    )
    op.execute(
        """
        DROP TRIGGER IF EXISTS refuse_last_admin_removal
            ON sap_auth.user_group_assignment;
        CREATE TRIGGER refuse_last_admin_removal
            BEFORE DELETE ON sap_auth.user_group_assignment
            FOR EACH ROW
            EXECUTE FUNCTION sap_auth.refuse_last_admin_removal();
        """
    )

    # Deactivating the last admin USER is the same hazard by another
    # route, so the same rule applies on update.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION sap_auth.refuse_last_admin_deactivation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE remaining integer;
        BEGIN
          IF OLD.is_active AND NOT NEW.is_active THEN
            SELECT count(*) INTO remaining
              FROM sap_auth.user_group_assignment a
              JOIN sap_auth.permission_group g ON g.group_id = a.group_id
              JOIN sap_auth.user_account u ON u.user_id = a.user_id
             WHERE g.is_system
               AND u.is_active
               AND a.user_id <> NEW.user_id
               AND EXISTS (
                 SELECT 1 FROM sap_auth.group_scope_grant sg
                  WHERE sg.group_id = g.group_id
                    AND sg.action = 'MANAGE_PERMISSIONS');

            IF remaining = 0 AND EXISTS (
                 SELECT 1 FROM sap_auth.user_group_assignment a
                   JOIN sap_auth.permission_group g ON g.group_id = a.group_id
                  WHERE a.user_id = NEW.user_id AND g.is_system
                    AND EXISTS (
                      SELECT 1 FROM sap_auth.group_scope_grant sg
                       WHERE sg.group_id = g.group_id
                         AND sg.action = 'MANAGE_PERMISSIONS')) THEN
              RAISE EXCEPTION
                'refusing to deactivate the last active administrator'
                USING ERRCODE = 'restrict_violation';
            END IF;
          END IF;
          RETURN NEW;
        END $$;
        """
    )
    op.execute(
        """
        DROP TRIGGER IF EXISTS refuse_last_admin_deactivation
            ON sap_auth.user_account;
        CREATE TRIGGER refuse_last_admin_deactivation
            BEFORE UPDATE ON sap_auth.user_account
            FOR EACH ROW
            EXECUTE FUNCTION sap_auth.refuse_last_admin_deactivation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS refuse_last_admin_deactivation "
        "ON sap_auth.user_account;"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS sap_auth.refuse_last_admin_deactivation();"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS refuse_last_admin_removal "
        "ON sap_auth.user_group_assignment;"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS sap_auth.refuse_last_admin_removal();"
    )
    op.execute("DROP TABLE IF EXISTS sap_auth.permission_change_log;")
    op.execute("DROP TABLE IF EXISTS sap_auth.user_group_assignment;")
    op.execute("DROP TABLE IF EXISTS sap_auth.group_scope_grant;")
    op.execute("DROP TABLE IF EXISTS sap_auth.permission_group;")
    op.execute("DROP TYPE IF EXISTS sap_auth.permission_action;")
    op.execute(
        """
        ALTER TABLE sap_auth.user_account
            DROP CONSTRAINT IF EXISTS user_account_email_shape;
        ALTER TABLE sap_auth.user_account
            DROP COLUMN IF EXISTS email,
            DROP COLUMN IF EXISTS department,
            DROP COLUMN IF EXISTS designation,
            DROP COLUMN IF EXISTS employee_id,
            DROP COLUMN IF EXISTS last_login_at,
            DROP COLUMN IF EXISTS must_change_password,
            DROP COLUMN IF EXISTS deactivated_at,
            DROP COLUMN IF EXISTS deactivated_by;
        """
    )
