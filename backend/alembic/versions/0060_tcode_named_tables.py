"""Name the single-T-Code fact tables after their T-Code, in their SAP module schema.

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-09

OWNER DECISION, 2026-12-09 (database redesign brief §2-§4)
---------------------------------------------------------
"Create a separate logical table for each T-Code. Use actual SAP T-Code names as table names, in
lowercase." Generic names (`cost_center_line_item`, `material_document_item`, `stock_transfer`,
`production_order`) are forbidden. Supersedes the 2026-12-06 "one fact table" decision; see
docs/database/FINAL_DATABASE_ARCHITECTURE.md and IMPLEMENTATION_PLAN.md (decisions D4, D9).

WHAT MOVES (each table holds exactly one T-Code, measured over the full population 2026-12-09,
before the databases were rebuilt empty on the owner's instruction the same day)

    controlling.cost_center_line_item   -> controlling.ksb1
    logistics.material_document_item    -> materials_management.mb51
    logistics.stock_transfer            -> custom_reports.zfi114
    production.production_order         -> production.coois
    purchasing.me2n                     -> materials_management.me2n

`purchasing.document_item` (ME2K + ME2J) and `financial_accounting.line_item` (a second copy of
FBL1N/3N/5N) are NOT moved here: the first needs a split, the second a retirement, each in its
own revision with the application changed in the same step.

The three views created by 0054 that hold the target names (`controlling.ksb1`,
`logistics.mb51`, `logistics.zfi114`) are dropped first (decision D4). They only filtered to
published versions, which the application's version predicate already does.

`ALTER TABLE ... RENAME` and `SET SCHEMA` are catalog operations: indexes, constraints, RLS
policies, FORCE, triggers (including the 0030 fencing trigger) and the owned sequence move with
the table. Every dependent object whose NAME carried the old generic name is renamed too, so no
generic name survives in the catalog.

Reversibility: REVERSIBLE, catalog-only. `downgrade` renames everything back and recreates the
three 0054 views with 0054's exact definition.

Large-table impact: none. Catalog DDL only (brief ACCESS EXCLUSIVE per table, no scan, no
rewrite) - applied to an EMPTY database on 2026-12-09.
"""
from __future__ import annotations

from alembic import op

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None

#: (old schema, old table, new schema, new table)
MOVES: tuple[tuple[str, str, str, str], ...] = (
    ("controlling", "cost_center_line_item", "controlling", "ksb1"),
    ("logistics", "material_document_item", "materials_management", "mb51"),
    ("logistics", "stock_transfer", "custom_reports", "zfi114"),
    ("production", "production_order", "production", "coois"),
    ("purchasing", "me2n", "materials_management", "me2n"),
)

_VIEWS_0054 = ("controlling.ksb1", "logistics.mb51", "logistics.zfi114")

_SCHEMA = (
    "CREATE SCHEMA IF NOT EXISTS custom_reports AUTHORIZATION sap_migration",
    "COMMENT ON SCHEMA custom_reports IS 'Custom (Z) SAP reports, one table per T-Code'",
    "GRANT USAGE ON SCHEMA custom_reports TO sap_app, sap_reporting, sap_worker",
    "REVOKE CREATE ON SCHEMA custom_reports FROM sap_app, sap_worker, sap_reporting",
    "REVOKE ALL ON SCHEMA custom_reports FROM PUBLIC",
    "ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA custom_reports "
    "GRANT SELECT ON TABLES TO sap_app, sap_reporting",
    "ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA custom_reports "
    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sap_worker",
    "ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA custom_reports "
    "GRANT USAGE, SELECT ON SEQUENCES TO sap_worker",
)


def _q(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def _rename_dependents(bind, schema: str, table: str, old: str, new: str) -> None:
    """Rename constraints, indexes, policies, triggers and the owned sequence whose name
    starts with `old` so that it starts with `new` instead."""
    if old == new:
        return
    rel = f"{_q(schema)}.{_q(table)}"
    oid = bind.exec_driver_sql(f"SELECT '{schema}.{table}'::regclass::oid").scalar()

    for (name,) in bind.exec_driver_sql(
        f"SELECT conname FROM pg_constraint WHERE conrelid = {oid} AND conname LIKE '{old}%%'"
    ).all():
        bind.exec_driver_sql(
            f"ALTER TABLE {rel} RENAME CONSTRAINT {_q(name)} TO {_q(new + name[len(old):])}")

    for (name,) in bind.exec_driver_sql(
        f"SELECT ic.relname FROM pg_index i JOIN pg_class ic ON ic.oid = i.indexrelid "
        f"WHERE i.indrelid = {oid} AND ic.relname LIKE '{old}%%'"
    ).all():
        bind.exec_driver_sql(
            f"ALTER INDEX {_q(schema)}.{_q(name)} RENAME TO {_q(new + name[len(old):])}")

    for (name,) in bind.exec_driver_sql(
        f"SELECT polname FROM pg_policy WHERE polrelid = {oid} AND polname LIKE '{old}%%'"
    ).all():
        bind.exec_driver_sql(
            f"ALTER POLICY {_q(name)} ON {rel} RENAME TO {_q(new + name[len(old):])}")

    for (name,) in bind.exec_driver_sql(
        f"SELECT tgname FROM pg_trigger WHERE tgrelid = {oid} AND NOT tgisinternal "
        f"AND tgname LIKE '%%{old}%%'"
    ).all():
        bind.exec_driver_sql(
            f"ALTER TRIGGER {_q(name)} ON {rel} RENAME TO {_q(name.replace(old, new, 1))}")

    for (name,) in bind.exec_driver_sql(
        f"SELECT s.relname FROM pg_depend d JOIN pg_class s ON s.oid = d.objid "
        f"WHERE d.refobjid = {oid} AND s.relkind = 'S' AND d.deptype IN ('a','i') "
        f"AND s.relname LIKE '{old}%%'"
    ).all():
        bind.exec_driver_sql(
            f"ALTER SEQUENCE {_q(schema)}.{_q(name)} RENAME TO {_q(new + name[len(old):])}")


def _move(bind, old_schema, old_table, new_schema, new_table) -> None:
    if old_schema != new_schema:
        bind.exec_driver_sql(f"ALTER TABLE {_q(old_schema)}.{_q(old_table)} SET SCHEMA {_q(new_schema)}")
    if old_table != new_table:
        bind.exec_driver_sql(f"ALTER TABLE {_q(new_schema)}.{_q(old_table)} RENAME TO {_q(new_table)}")
    _rename_dependents(bind, new_schema, new_table, old_table, new_table)


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in _SCHEMA:
        bind.exec_driver_sql(stmt)
    for view in _VIEWS_0054:
        bind.exec_driver_sql(f"DROP VIEW IF EXISTS {view}")
    for old_schema, old_table, new_schema, new_table in MOVES:
        _move(bind, old_schema, old_table, new_schema, new_table)
        bind.exec_driver_sql(
            f"COMMENT ON TABLE {_q(new_schema)}.{_q(new_table)} IS "
            f"'SAP T-Code {new_table.upper()} - one table per T-Code; companies are rows. "
            f"Renamed from {old_schema}.{old_table} by revision 0060.'")


def downgrade() -> None:
    bind = op.get_bind()
    for old_schema, old_table, new_schema, new_table in reversed(MOVES):
        _rename_dependents(bind, new_schema, new_table, new_table, old_table)
        if old_table != new_table:
            bind.exec_driver_sql(f"ALTER TABLE {_q(new_schema)}.{_q(new_table)} RENAME TO {_q(old_table)}")
        if old_schema != new_schema:
            bind.exec_driver_sql(f"ALTER TABLE {_q(new_schema)}.{_q(old_table)} SET SCHEMA {_q(old_schema)}")
    bind.exec_driver_sql("DROP SCHEMA IF EXISTS custom_reports")
    # Recreate the three 0054 views exactly as 0054 defines them (security_invoker, published
    # versions only, SELECT for app and reporting).
    for schema, view, base, tcode in _VIEWS_0054_DEFINITION:
        bind.exec_driver_sql(
            f"CREATE VIEW {schema}.{view} WITH (security_invoker = true) AS "  # noqa: S608
            f"SELECT t.* FROM {base} t WHERE t.t_code = '{tcode}' "
            f"AND t.dataset_version_id IN (SELECT v.dataset_version_id "
            f"FROM sap_config.dataset_version v WHERE v.state = 'PUBLISHED')")
        bind.exec_driver_sql(f"GRANT SELECT ON {schema}.{view} TO sap_app, sap_reporting")


#: The three 0054 views this revision drops, as 0054 defines them. Literal on purpose.
_VIEWS_0054_DEFINITION: tuple[tuple[str, str, str, str], ...] = (
    ("controlling", "ksb1", "controlling.cost_center_line_item", "KSB1"),
    ("logistics", "mb51", "logistics.material_document_item", "MB51"),
    ("logistics", "zfi114", "logistics.stock_transfer", "ZFI114"),
)
