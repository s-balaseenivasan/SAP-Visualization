"""Every authenticated user sees every PUBLISHED record: per-user scope removed from RLS.

Revision ID: 0063
Revises: 0062

Reversibility: REVERSIBLE. Policies only; no table, column or row is touched.
The downgrade re-creates every `<t>_company_scope` and `<t>_insert_scope`
policy with the exact expression 0036/0060/0061 used.

Large-table impact: NONE. `DROP POLICY` / `CREATE POLICY` are catalog
changes; nothing is rewritten.

WHY (owner brief 2026-12-09, restated by the owner 2026-12-09: "no
permission management need this app, all user seen all data")
------------------------------------------------------------------
The SELECT policies filtered on the user's company and source system
(`app.company_codes` / `app.source_systems`). The owner has replaced
per-user data permissions with one rule: every authenticated user sees
every PUBLISHED record. This is plan item 2.7, decision D6 option (b),
the plan's recommendation: the database, not only the application, refuses
unpublished rows.

    <t>_company_scope (company + source)  ->  <t>_published
        USING (<version column> IN (SELECT dataset_version_id
                                      FROM sap_config.dataset_version
                                     WHERE state = 'PUBLISHED'))
    <t>_insert_scope (company + source)   ->  <t>_insert  WITH CHECK (true)

The INSERT predicate was a copy of the per-user scope. Writes stay
controlled by privilege (only `sap_worker` holds INSERT) and by the fencing
trigger, both untouched. RLS stays ENABLED and FORCED on every table, so
`verify` (RLS on, forced, at least one policy) still holds, and a
superuser-free session still cannot read an IMPORTING, LOADED or SUPERSEDED
version through raw SQL.

The attachment tables key on `line_item_version_id`: the version of the
line items they belong to. `sap_config.import_quarantine_event` is
CONFIGURATION evidence with its own restricted-evidence gate; it is not
changed here.
"""

from __future__ import annotations

from typing import Final

from alembic import op

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None

#: (schema, table, policy prefix, version column). Measured from the live
#: catalog on 2026-12-09: every table carrying a `*_company_scope` policy.
TABLES: Final[tuple[tuple[str, str, str, str], ...]] = (
    ("controlling", "ksb1", "ksb1", "dataset_version_id"),
    ("custom_reports", "zfi114", "zfi114", "dataset_version_id"),
    ("financial_accounting", "document_attachment", "document_attachment", "line_item_version_id"),
    ("financial_accounting", "document_attachment_state", "document_attachment_state",
     "line_item_version_id"),
    ("financial_accounting", "fbl1n", "fbl1n", "dataset_version_id"),
    ("financial_accounting", "fbl3n", "fbl3n", "dataset_version_id"),
    ("financial_accounting", "fbl5n", "fbl5n", "dataset_version_id"),
    ("financial_accounting", "line_item", "line_item", "dataset_version_id"),
    ("materials_management", "mb51", "mb51", "dataset_version_id"),
    ("materials_management", "me2n", "me2n", "dataset_version_id"),
    ("production", "coois", "coois", "dataset_version_id"),
    ("purchasing", "document_item", "document_item", "dataset_version_id"),
)

_PUBLISHED: Final = (
    "{col} IN (SELECT dataset_version_id FROM sap_config.dataset_version "
    "WHERE state = 'PUBLISHED')"
)

_SCOPE: Final = """
    {company} = ANY (
        string_to_array(current_setting('app.company_codes', true), ',')
    )
    AND source_system = ANY (
        string_to_array(current_setting('app.source_systems', true), ',')
    )
"""

#: Measured from production at 0062: KSB1's policies scope on the selection
#: company where one exists. Every other table scopes on `company_code`.
_COMPANY_EXPR: Final[dict[str, str]] = {
    "ksb1": "COALESCE(selection_company_code, company_code)",
}


def upgrade() -> None:
    for schema, table, prefix, col in TABLES:
        q = f"{schema}.{table}"
        op.execute(f"DROP POLICY {prefix}_company_scope ON {q}")
        op.execute(f"DROP POLICY {prefix}_insert_scope ON {q}")
        op.execute(
            f"CREATE POLICY {prefix}_published ON {q} FOR SELECT "
            f"USING ({_PUBLISHED.format(col=col)})"
        )
        op.execute(f"CREATE POLICY {prefix}_insert ON {q} FOR INSERT WITH CHECK (true)")


def downgrade() -> None:
    for schema, table, prefix, _col in TABLES:
        q = f"{schema}.{table}"
        op.execute(f"DROP POLICY {prefix}_published ON {q}")
        op.execute(f"DROP POLICY {prefix}_insert ON {q}")
        scope = _SCOPE.format(company=_COMPANY_EXPR.get(table, "company_code"))
        op.execute(f"CREATE POLICY {prefix}_company_scope ON {q} FOR SELECT USING ({scope})")
        op.execute(f"CREATE POLICY {prefix}_insert_scope ON {q} FOR INSERT WITH CHECK ({scope})")
