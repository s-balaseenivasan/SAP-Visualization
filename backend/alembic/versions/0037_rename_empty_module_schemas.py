"""Rename the six EMPTY SAP-module-abbreviation schemas to English names.

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-06

WHY
---
`0001` created fourteen schemas, seven of which are named after SAP
module codes rather than the business area they hold:

    sap_co  sap_mm  sap_aa  sap_pca  sap_ps  sap_qm   (+ sap_fi)

Owner instruction 2026-12-06: *"Database Schema name proper meaningful
name"*, and the standard is Q17 - English business names, no SAP
technical identifier application-facing.

SCOPE: THE SIX EMPTY ONES ONLY. `sap_fi` IS NOT TOUCHED HERE.
----------------------------------------------------------------
Measured 2026-12-06 in BOTH `historical_data` and `sap_provision_test`,
counting every relkind (table, view, matview, sequence, foreign and
partitioned table):

    sap_co  0 objects     sap_pca  0 objects
    sap_mm  0 objects     sap_ps   0 objects
    sap_aa  0 objects     sap_qm   0 objects

So this revision moves NO data and can break no query that runs today.

`sap_fi` is deliberately excluded. It holds `line_item` (1,531,644
PUBLISHED rows across four reconciled datasets), `document_attachment`
and `document_attachment_state`, and carries **267** references across
`app/`, `alembic/`, `tests/`, `e2e/` and `scripts/` - the importer, the
query builder, both API route modules, the reconciliation path and the
RLS policies. Renaming it is a separate, larger change that must be made
with the application updated in the same step and the full gate re-run.
Doing it here, mixed with a zero-risk rename, would make a failure
impossible to attribute.

WHAT A RENAME DOES AND DOES NOT CARRY
-------------------------------------
`ALTER SCHEMA ... RENAME TO` preserves the schema's OWNER and its
schema-level ACL (so `0001`'s `GRANT USAGE` / `REVOKE CREATE` /
`REVOKE ALL FROM PUBLIC` all survive).

It does NOT carry the **default privileges**: `pg_default_acl` rows are
keyed by `(role, schema oid)` ... but `ALTER DEFAULT PRIVILEGES` was
recorded against the schema by name at the time `0001` ran, and the
catalog entry follows the oid. Verified by execution rather than
assumed - see the companion test. To be safe in both directions this
revision RE-DECLARES the default privileges on the new names, exactly as
`0001` declared them, which is idempotent if they did carry over.

Reversibility: FULL. `downgrade()` renames the six back and restores the
default privileges under the old names. No data exists to lose.

Large-table impact: NONE. Zero objects are moved; `ALTER SCHEMA RENAME`
is a catalog-only operation on an empty schema.
"""
from __future__ import annotations

from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None

#: old -> new. SAP module code -> the English business area it holds.
#: `sap_fi` is deliberately ABSENT; see the module docstring.
RENAMES: list[tuple[str, str]] = [
    ("sap_co", "controlling"),
    ("sap_mm", "materials_management"),
    ("sap_aa", "asset_accounting"),
    ("sap_pca", "profit_center_accounting"),
    ("sap_ps", "project_system"),
    ("sap_qm", "quality_management"),
]


def _refuse_if_not_empty(schema: str) -> None:
    """Abort the migration if the schema holds ANY object.

    The justification for this revision is that these six schemas are
    empty. If that stops being true, the justification is gone and the
    rename must be re-reviewed - so this checks rather than trusts.
    """
    op.execute(
        f"""
        DO $$
        DECLARE n integer;
        BEGIN
            SELECT count(*) INTO n
            FROM pg_class c
            JOIN pg_namespace ns ON ns.oid = c.relnamespace
            WHERE ns.nspname = '{schema}'
              AND c.relkind IN ('r','v','m','S','f','p');
            IF n > 0 THEN
                RAISE EXCEPTION
                  'refusing to rename schema {schema}: it holds % object(s). '
                  'This revision is justified ONLY for empty schemas; a '
                  'populated one needs its dependants updated in the same '
                  'change.', n
                  USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """
    )


def _declare_default_privileges(schema: str) -> None:
    """Re-declare `0001`'s read-only default privileges for `schema`.

    Copied from `0001`'s `read_only_schemas` branch verbatim in intent:
    app and reporting READ ONLY (historical data is read-only, I1), the
    worker may load, and PUBLIC never gets EXECUTE by default.
    """
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA {schema} "
        f"GRANT SELECT ON TABLES TO sap_app, sap_reporting"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA {schema} "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sap_worker"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA {schema} "
        f"GRANT USAGE, SELECT ON SEQUENCES TO sap_worker"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA {schema} "
        f"REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC"
    )


def _rename(old: str, new: str) -> None:
    _refuse_if_not_empty(old)
    op.execute(f"ALTER SCHEMA {old} RENAME TO {new}")
    # Grants and ownership travel with the rename; default privileges are
    # re-declared explicitly rather than assumed.
    op.execute(f"GRANT USAGE ON SCHEMA {new} TO sap_app, sap_worker, sap_reporting")
    op.execute(f"REVOKE CREATE ON SCHEMA {new} FROM sap_app, sap_worker, sap_reporting")
    op.execute(f"REVOKE ALL ON SCHEMA {new} FROM PUBLIC")
    op.execute(f"ALTER SCHEMA {new} OWNER TO sap_migration")
    _declare_default_privileges(new)
    op.execute(
        f"COMMENT ON SCHEMA {new} IS "
        f"'{new.replace('_', ' ').title()}. Renamed from {old} by 0037: "
        f"English business name, never an SAP module code (Q17). Empty at "
        f"rename time - 0 objects measured in every database.'"
    )


def upgrade() -> None:
    for old, new in RENAMES:
        _rename(old, new)


def downgrade() -> None:
    for old, new in RENAMES:
        _refuse_if_not_empty(new)
        op.execute(f"ALTER SCHEMA {new} RENAME TO {old}")
        op.execute(f"GRANT USAGE ON SCHEMA {old} TO sap_app, sap_worker, sap_reporting")
        op.execute(
            f"REVOKE CREATE ON SCHEMA {old} FROM sap_app, sap_worker, sap_reporting"
        )
        op.execute(f"REVOKE ALL ON SCHEMA {old} FROM PUBLIC")
        op.execute(f"ALTER SCHEMA {old} OWNER TO sap_migration")
        _declare_default_privileges(old)
        op.execute(f"COMMENT ON SCHEMA {old} IS NULL")
