"""Two roles: ADMINISTRATOR and user. Permission groups retire from the application.

Owner, 2026-12-09: *"no permission group need ... only i want admin user ->
create user, reset password, log / normal user -> use application and see
all data"*, with deactivation kept and the Imports screen dropped.

What changes
------------
1. **The administrator is a role row.** `sap_auth.user_role_grant` (which has
   existed since 0010 and held 0 rows) now decides who is an administrator:
   one row `(user_id, 'ADMINISTRATOR')`. A user with no row is a normal user.
   Every ACTIVE member of a group that grants `MANAGE_USERS` or
   `MANAGE_PERMISSIONS` is given that row here, so nobody who administers
   today loses it. Measured before writing this: that is exactly one account.

2. **Last-administrator protection moves to the role.** The two 0023
   triggers counted members of system groups holding `MANAGE_PERMISSIONS`;
   they are replaced by:
     * `refuse_last_admin_deactivation` (BEFORE UPDATE on `user_account`):
       deactivating the last ACTIVE administrator is refused;
     * `refuse_last_admin_role_removal` (BEFORE DELETE on `user_role_grant`):
       removing the last active administrator's role is refused.
   Both take one transaction-scoped advisory lock first, so two concurrent
   requests cannot each see "one other administrator" and both proceed.
   Both raise `restrict_violation`, as before.

3. **`sap_app` may grant and remove the role** (INSERT, DELETE on
   `user_role_grant`), which is what creating an administrator needs.

4. **The group and per-user grant tables are RETIRED, NOT DROPPED.**
   `sap_app` loses every privilege on `permission_group`,
   `group_scope_grant`, `user_group_assignment`, `user_company_grant`,
   `user_source_grant` and `user_tcode_grant`, so the application cannot
   read or write them. Their rows (93 grant rows today) are kept: they are
   the record of who could do what before 2026-12-09, and
   `permission_change_log.subject_group_id` still names those groups.
   `sap_reporting`'s SELECT is left as it was.

Reversibility: full. The downgrade restores 0023's two trigger functions
byte-for-byte as dumped from production, their triggers, and `sap_app`'s
exact previous privileges. Role rows written by the upgrade are KEPT on
downgrade: the pre-0064 store already reads `user_role_grant`, so a row
there means the same thing to the old code.

Large-table impact: none. Every statement touches `sap_auth` only (one
account, 93 grant rows); no business table is read or written.
"""
from __future__ import annotations

from alembic import op

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None

#: (table, privileges sap_app held before 0064) - measured from production.
RETIRED: tuple[tuple[str, str], ...] = (
    ("permission_group", "SELECT, INSERT, UPDATE"),
    ("group_scope_grant", "SELECT, INSERT, DELETE"),
    ("user_group_assignment", "SELECT, INSERT, DELETE"),
    ("user_company_grant", "SELECT"),
    ("user_source_grant", "SELECT"),
    ("user_tcode_grant", "SELECT"),
)

_LOCK = "PERFORM pg_advisory_xact_lock(hashtext('sap_auth.last_administrator'));"


def upgrade() -> None:
    op.execute("""
        INSERT INTO sap_auth.user_role_grant (user_id, role)
        SELECT DISTINCT a.user_id, 'ADMINISTRATOR'::sap_auth.user_role
          FROM sap_auth.user_group_assignment a
          JOIN sap_auth.permission_group g
            ON g.group_id = a.group_id AND g.is_active
          JOIN sap_auth.user_account u
            ON u.user_id = a.user_id AND u.is_active
         WHERE EXISTS (
               SELECT 1 FROM sap_auth.group_scope_grant s
                WHERE s.group_id = g.group_id
                  AND s.action IN ('MANAGE_USERS', 'MANAGE_PERMISSIONS'))
        ON CONFLICT DO NOTHING
    """)

    op.execute("DROP TRIGGER refuse_last_admin_removal ON sap_auth.user_group_assignment")
    op.execute("DROP FUNCTION sap_auth.refuse_last_admin_removal()")
    op.execute("DROP TRIGGER refuse_last_admin_deactivation ON sap_auth.user_account")
    op.execute("DROP FUNCTION sap_auth.refuse_last_admin_deactivation()")

    op.execute(f"""
        CREATE FUNCTION sap_auth.refuse_last_admin_deactivation()
         RETURNS trigger LANGUAGE plpgsql AS $function$
        BEGIN
          IF OLD.is_active AND NOT NEW.is_active
             AND EXISTS (SELECT 1 FROM sap_auth.user_role_grant r
                          WHERE r.user_id = NEW.user_id
                            AND r.role = 'ADMINISTRATOR') THEN
            {_LOCK}
            IF NOT EXISTS (
                SELECT 1 FROM sap_auth.user_role_grant r
                  JOIN sap_auth.user_account u ON u.user_id = r.user_id
                 WHERE r.role = 'ADMINISTRATOR' AND u.is_active
                   AND r.user_id <> NEW.user_id) THEN
              RAISE EXCEPTION
                'refusing to deactivate the last active administrator'
                USING ERRCODE = 'restrict_violation';
            END IF;
          END IF;
          RETURN NEW;
        END $function$
    """)
    op.execute("""
        CREATE TRIGGER refuse_last_admin_deactivation
          BEFORE UPDATE ON sap_auth.user_account
          FOR EACH ROW EXECUTE FUNCTION sap_auth.refuse_last_admin_deactivation()
    """)

    op.execute(f"""
        CREATE FUNCTION sap_auth.refuse_last_admin_role_removal()
         RETURNS trigger LANGUAGE plpgsql AS $function$
        BEGIN
          IF OLD.role = 'ADMINISTRATOR'
             AND EXISTS (SELECT 1 FROM sap_auth.user_account u
                          WHERE u.user_id = OLD.user_id AND u.is_active) THEN
            {_LOCK}
            IF NOT EXISTS (
                SELECT 1 FROM sap_auth.user_role_grant r
                  JOIN sap_auth.user_account u ON u.user_id = r.user_id
                 WHERE r.role = 'ADMINISTRATOR' AND u.is_active
                   AND r.user_id <> OLD.user_id) THEN
              RAISE EXCEPTION
                'refusing to remove the last active administrator'
                USING ERRCODE = 'restrict_violation';
            END IF;
          END IF;
          RETURN OLD;
        END $function$
    """)
    op.execute("""
        CREATE TRIGGER refuse_last_admin_role_removal
          BEFORE DELETE ON sap_auth.user_role_grant
          FOR EACH ROW EXECUTE FUNCTION sap_auth.refuse_last_admin_role_removal()
    """)

    op.execute("GRANT INSERT, DELETE ON sap_auth.user_role_grant TO sap_app")
    for table, _ in RETIRED:
        op.execute(f"REVOKE ALL ON sap_auth.{table} FROM sap_app")
        op.execute(
            f"COMMENT ON TABLE sap_auth.{table} IS "
            "'RETIRED 2026-12-09 (revision 0064): the application no longer reads or "
            "writes this table. Kept as the record of pre-0064 access.'"
        )


_OLD_DEACTIVATION = """
CREATE OR REPLACE FUNCTION sap_auth.refuse_last_admin_deactivation()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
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
        END $function$
"""

_OLD_REMOVAL = """
CREATE OR REPLACE FUNCTION sap_auth.refuse_last_admin_removal()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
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
        END $function$
"""


def downgrade() -> None:
    for table, privileges in RETIRED:
        op.execute(f"COMMENT ON TABLE sap_auth.{table} IS NULL")
        op.execute(f"GRANT {privileges} ON sap_auth.{table} TO sap_app")
    op.execute("REVOKE INSERT, DELETE ON sap_auth.user_role_grant FROM sap_app")

    op.execute("DROP TRIGGER refuse_last_admin_role_removal ON sap_auth.user_role_grant")
    op.execute("DROP FUNCTION sap_auth.refuse_last_admin_role_removal()")
    op.execute("DROP TRIGGER refuse_last_admin_deactivation ON sap_auth.user_account")
    op.execute("DROP FUNCTION sap_auth.refuse_last_admin_deactivation()")

    op.execute(_OLD_DEACTIVATION)
    op.execute("""
        CREATE TRIGGER refuse_last_admin_deactivation
          BEFORE UPDATE ON sap_auth.user_account
          FOR EACH ROW EXECUTE FUNCTION sap_auth.refuse_last_admin_deactivation()
    """)
    op.execute(_OLD_REMOVAL)
    op.execute("""
        CREATE TRIGGER refuse_last_admin_removal
          BEFORE DELETE ON sap_auth.user_group_assignment
          FOR EACH ROW EXECUTE FUNCTION sap_auth.refuse_last_admin_removal()
    """)
