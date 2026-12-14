"""Make `v_rls_coverage` see every fact table, not one config table.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-07

WHY
---
MEASURED DEFECT, 2026-12-07, found while verifying `0044`'s new
`purchasing.document_item`. `sap_config.v_rls_coverage` selected only
tables carrying a column literally named **`bukrs`**:

    AND EXISTS (SELECT 1 FROM information_schema.columns col
                 WHERE ... AND col.column_name::name = 'bukrs')

Q17 forbids an SAP technical field name application-facing, so every
fact table in this project names that column **`company_code`**.
Measured in production `historical_data`:

    columns named `bukrs`         ->  1 table
    columns named `company_code`  -> 14 tables

and the view therefore returned **exactly one row**:
`sap_config.company_fiscal_variant`. `verify`'s `unprotected_facts`
check (`Q_UNPROTECTED_FACTS`, `app/db/migration_safety.py`) reads this
view, so the security check that exists to catch an unprotected fact
table was inspecting **none of them** - not `financial_accounting.line_item`
with its 1.5 M published rows, not `logistics.stock_transfer`, not the
`purchasing.document_item` this revision follows.

⚠ NO PROTECTION WAS ACTUALLY MISSING. All ten real archive tables
measured `rls_enabled=true`, `rls_forced=true` and >= 2 policies. The
defect is in the **detector**, not the schema - which is why it survived:
the check reported a clean pass, and a clean pass over one row is
indistinguishable from a clean pass over fourteen unless someone counts.
This is the project's own recorded lesson that *a standard enforced by
name matching is satisfied by the NAME, not the intent*, and the
companion one that *a policy nobody can satisfy is not a control*.

WHY IT SURVIVED THE Q17 RENAME
------------------------------
The predicate dates from `0002`. `0038` rebuilt this view when `sap_fi`
became `financial_accounting`, and its own comment states the rule it
followed: *"Each is recreated with its ORIGINAL logic and only the
schema predicate changed."* That restraint was correct for a rename -
changing logic inside a rename migration would have made the rename
unreviewable. The `bukrs` predicate was already wrong before it, and
**no test asserts this view returns any rows at all** (grepped: zero
references to `v_rls_coverage` under `backend/tests/`), so nothing
failed when the column it keys on stopped existing on the facts.

THE NEW PREDICATE, AND WHY NOT SIMPLY `company_code`
----------------------------------------------------
Swapping `bukrs` -> `company_code` would widen the view to 14 tables and
raise **6 false alarms**. Measured, those six are authorization and
catalogue CONFIGURATION, legitimately without RLS:

    sap_auth.group_scope_grant      sap_auth.permission_change_log
    sap_auth.user_company_grant     sap_config.dataset

`group_scope_grant` is the table that DEFINES which company a user may
see. Putting it behind a company-scoped policy would hide the grants
from the code that reads them to build the scope - the control would eat
itself. Their `company_code` is the SUBJECT of a grant, not the company
that owns an archived record.

So the predicate tests what a fact table actually is: a table holding
archived rows that arrived through an import and are scoped by company
AND source system. That is the provenance triple no config table carries:

    company_code  AND  source_system  AND  (dataset_version_id
                                            OR line_item_version_id)

`line_item_version_id` is included because
`financial_accounting.document_attachment_state` names its version
column that way; omitting it would silently drop the attachment
evidence tables, which is the same failure in miniature.

Measured after: **10 tables**, every one `rls=true forced=true` with
>= 2 policies -

    financial_accounting.document_attachment        line_item
    financial_accounting.document_attachment_state  fbl1n/fbl3n/fbl5n
    logistics.stock_transfer                        purchasing.document_item
    sap_config.import_quarantine_event              sap_synthetic.*_synthetic

`import_quarantine_event` is correctly included: it holds raw source
evidence and is genuinely company-scoped with FORCE RLS and 3 policies.

⚠ THIS VIEW IS DUPLICATED ACROSS THE TWO MIGRATION SYSTEMS - CHECKED.
`db/migrations/V002__rls_and_guards.sql` is the legacy copy. It has
ALREADY been neutralised to a comment-only stub (its content preserved
at `db/migrations/superseded/V002__rls_and_guards.sql`), so no
provisioning-test run can overwrite this definition the way V003's
`revoke_partition_access` reopened R-52. Verified by reading both files,
not assumed.

NO BEHAVIOUR OF THE ARCHIVE CHANGES. This revision rewrites one
read-only diagnostic view. It touches no policy, no grant, no table and
no row. What changes is that `verify` can now FAIL for a reason it
previously could not detect.

Reversibility: FULL. `downgrade()` restores the exact `bukrs` predicate
as `0038` left it, byte-for-byte in logic. Restoring it reinstates the
blind spot - deliberately, because a downgrade must return the database
to the state the previous revision really described, not to an improved
one.

Large-table impact: NONE. `CREATE OR REPLACE VIEW` rewrites a catalogue
entry. No table is read or rewritten, no index rebuilt, no lock taken on
any fact table. The view itself is queried by `verify` and by tests,
never in a report's hot path.
"""
from __future__ import annotations

from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


#: The corrected view. Only the final EXISTS block differs from `0038`;
#: the projected columns, the relkind filter and the `managed_schemas()`
#: predicate are unchanged, so `Q_UNPROTECTED_FACTS` needs no edit.
_FIXED_VIEW = """
CREATE OR REPLACE VIEW sap_config.v_rls_coverage AS
 SELECT n.nspname AS schema_name,
        c.relname AS table_name,
        c.relrowsecurity AS rls_enabled,
        c.relforcerowsecurity AS rls_forced,
        (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policy_count
   FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE c.relkind = ANY (ARRAY['r'::"char", 'p'::"char"])
    AND n.nspname IN (SELECT nspname FROM sap_config.managed_schemas())
    AND EXISTS (SELECT 1 FROM information_schema.columns col
                 WHERE col.table_schema::name = n.nspname
                   AND col.table_name::name = c.relname
                   AND col.column_name::name = 'company_code')
    AND EXISTS (SELECT 1 FROM information_schema.columns col
                 WHERE col.table_schema::name = n.nspname
                   AND col.table_name::name = c.relname
                   AND col.column_name::name = 'source_system')
    AND EXISTS (SELECT 1 FROM information_schema.columns col
                 WHERE col.table_schema::name = n.nspname
                   AND col.table_name::name = c.relname
                   AND col.column_name::name IN ('dataset_version_id',
                                                 'line_item_version_id'));

COMMENT ON VIEW sap_config.v_rls_coverage IS
'RLS coverage of every ARCHIVE FACT table in a managed schema. A fact
table is identified by the provenance triple company_code + source_system
+ a version id, NOT by a column name alone: until 2026-12-07 this view
keyed on `bukrs`, which Q17 forbids application-facing, so it returned
ONE row and `verify`''s unprotected_facts check inspected no fact table
at all. Authorization and catalogue tables (sap_auth.group_scope_grant,
sap_config.dataset) also carry company_code but are deliberately absent:
their company_code is the SUBJECT of a grant, and scoping the grant
table would hide the grants from the code that reads them.';
"""


#: `0038`'s definition, restored verbatim in logic by `downgrade()`.
_BUKRS_VIEW = """
CREATE OR REPLACE VIEW sap_config.v_rls_coverage AS
 SELECT n.nspname AS schema_name,
        c.relname AS table_name,
        c.relrowsecurity AS rls_enabled,
        c.relforcerowsecurity AS rls_forced,
        (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policy_count
   FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE c.relkind = ANY (ARRAY['r'::"char", 'p'::"char"])
    AND n.nspname IN (SELECT nspname FROM sap_config.managed_schemas())
    AND EXISTS (SELECT 1 FROM information_schema.columns col
                 WHERE col.table_schema::name = n.nspname
                   AND col.table_name::name = c.relname
                   AND col.column_name::name = 'bukrs');
"""


#: Tables the corrected view MUST list. Named literally rather than
#: derived from the catalogue: a derived expectation adapts to a
#: regression and catches nothing - the project's measured lesson that a
#: self-cleaning fixture undoes your own mutation. If a future migration
#: adds a fact table, this list is updated BY HAND, which is the point.
_MUST_APPEAR = (
    ("financial_accounting", "line_item"),
    ("financial_accounting", "document_attachment"),
    ("financial_accounting", "document_attachment_state"),
    ("logistics", "stock_transfer"),
    ("purchasing", "document_item"),
    ("sap_config", "import_quarantine_event"),
)

#: Tables the corrected view must NOT list. A false alarm on these would
#: make `verify` demand RLS on the grant tables that define the scope.
_MUST_NOT_APPEAR = (
    ("sap_auth", "group_scope_grant"),
    ("sap_auth", "permission_change_log"),
    ("sap_auth", "user_company_grant"),
    ("sap_config", "dataset"),
)


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(_FIXED_VIEW)

    listed = {
        (r[0], r[1])
        for r in bind.exec_driver_sql(
            "SELECT schema_name, table_name FROM sap_config.v_rls_coverage"
        ).fetchall()
    }

    # The defect this revision fixes was a view returning too little while
    # reporting success. Refusing an EMPTY result is the first assertion
    # because that is the state nothing previously detected.
    if not listed:
        raise RuntimeError(
            "v_rls_coverage returned NO rows. An empty coverage view makes "
            "verify's unprotected_facts check pass over nothing, which is "
            "the exact defect 0045 exists to fix. Refusing to install it."
        )

    missing = [f"{s}.{t}" for s, t in _MUST_APPEAR if (s, t) not in listed]
    if missing:
        raise RuntimeError(
            f"v_rls_coverage does not list {', '.join(missing)}. These hold "
            "archived, company-scoped rows and are exactly what the "
            "unprotected_facts check must inspect. Refusing to install a "
            "view with a blind spot."
        )

    wrongly = [f"{s}.{t}" for s, t in _MUST_NOT_APPEAR if (s, t) in listed]
    if wrongly:
        raise RuntimeError(
            f"v_rls_coverage wrongly lists {', '.join(wrongly)}. These are "
            "authorization/catalogue configuration, not archived data; "
            "demanding company-scoped RLS on a grant table would hide the "
            "grants from the code that reads them to build the scope."
        )

    # Every table the view now sees must actually be protected. If this
    # fails the schema is wrong, not the view - and it must be reported
    # here rather than left for `verify` to find later.
    unprotected = bind.exec_driver_sql(
        "SELECT schema_name, table_name, rls_enabled, rls_forced, policy_count "
        "  FROM sap_config.v_rls_coverage "
        " WHERE NOT rls_enabled OR NOT rls_forced OR policy_count = 0"
    ).fetchall()
    if unprotected:
        detail = "; ".join(
            f"{r[0]}.{r[1]} rls={r[2]} forced={r[3]} policies={r[4]}"
            for r in unprotected
        )
        raise RuntimeError(
            f"The corrected view exposes UNPROTECTED fact tables: {detail}. "
            "0045 only widens a diagnostic view; it does not add policies. "
            "Fix the table's RLS in its own revision."
        )


def downgrade() -> None:
    # Restores the blind spot deliberately: a downgrade returns the
    # database to what revision 0044 really described.
    op.get_bind().exec_driver_sql(_BUKRS_VIEW)
