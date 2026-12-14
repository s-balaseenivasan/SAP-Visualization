"""Read-only views named after the T-Code: controlling.ksb1, logistics.mb51, ...

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-08

OWNER DECISION, 2026-12-08 (holds item T-1, approved with "all a prove"):
keep one table per kind of data, and ADD read-only views named after the
T-Code for easy reading. So `SELECT * FROM controlling.ksb1` works as the
owner expects, while the protected table stays the single source.

WHICH VIEWS, AND WHY NOT FBL1N/FBL3N/FBL5N/ME2N
-----------------------------------------------
`financial_accounting.fbl1n`, `fbl3n`, `fbl5n` (revision `0036`, owner
instruction 2026-12-06) and `purchasing.me2n` (`0048`) already ARE
tables named after their T-Code. Nothing is needed there, and a view of
the same name cannot coexist with them. This revision adds the five
T-Codes whose table carries a business name:

    controlling.ksb1    -> controlling.cost_center_line_item   t_code KSB1
    logistics.mb51      -> logistics.material_document_item    t_code MB51
    logistics.zfi114    -> logistics.stock_transfer            t_code ZFI114
    purchasing.me2k     -> purchasing.document_item            t_code ME2K
    purchasing.me2j     -> purchasing.document_item            t_code ME2J

⚠ THREE SAFEGUARDS, EACH FOR A MEASURED FAILURE
-----------------------------------------------
1. `security_invoker = true`. A view without it runs as its OWNER
   (`postgres`, a superuser), so RLS would not apply at all. That is the
   leak that once served a company-1885 record and its 777.00 INR to a
   6400-only user. `verify`'s VIEW_WITHOUT_SECURITY_INVOKER check refuses
   such a view, and this revision asserts the option itself.
2. PUBLISHED VERSIONS ONLY. RLS filters company and source system; it
   does NOT filter version. The fact tables hold LOADED, superseded and
   trial versions too (measured in production 2026-12-08: KSB1, MB51 and
   ME2J are LOADED and unpublished, and ME2K has two superseded LOADED
   versions beside its published one). A plain `WHERE t_code = ...`
   would hand unpublished rows to every reader and double ME2K's counts.
   So each view reads only rows whose `dataset_version_id` is in state
   PUBLISHED. A dataset becomes visible here when the owner publishes it,
   and not before.
3. `t_code` is a predicate in every view. `purchasing.document_item`
   holds ME2K and ME2J together, and document numbers collide across
   T-Codes.

`SELECT t.*` fixes the column list at creation time (PostgreSQL expands
`*` once). A column added to a base table later will NOT appear in the
view until the view is recreated. That is deliberate: a view must not
change shape silently.

Reversibility: REVERSIBLE. `downgrade` drops the five views. They hold
no data.

Large-table impact: NONE. Creating a view writes catalogue entries only;
no table is read, rewritten or locked beyond a brief catalogue lock.
"""
from __future__ import annotations

from alembic import op

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None

#: (view schema, view name, base table, t_code). Literal on purpose.
_VIEWS: tuple[tuple[str, str, str, str], ...] = (
    ("controlling", "ksb1", "controlling.cost_center_line_item", "KSB1"),
    ("logistics", "mb51", "logistics.material_document_item", "MB51"),
    ("logistics", "zfi114", "logistics.stock_transfer", "ZFI114"),
    ("purchasing", "me2k", "purchasing.document_item", "ME2K"),
    ("purchasing", "me2j", "purchasing.document_item", "ME2J"),
)


def upgrade() -> None:
    bind = op.get_bind()
    for schema, view, base, tcode in _VIEWS:
        bind.exec_driver_sql(
            f"CREATE VIEW {schema}.{view} WITH (security_invoker = true) AS "  # noqa: S608
            f"SELECT t.* FROM {base} t "
            f"WHERE t.t_code = '{tcode}' "
            f"  AND t.dataset_version_id IN ("
            f"      SELECT v.dataset_version_id FROM sap_config.dataset_version v "
            f"       WHERE v.state = 'PUBLISHED')"
        )
        bind.exec_driver_sql(
            f"COMMENT ON VIEW {schema}.{view} IS "  # noqa: S608
            f"'{tcode} rows of {base}, PUBLISHED versions only. Read-only, "
            f"security_invoker: row-level security of the base table applies "
            f"to the reader. Named after the T-Code for easy reading (owner, "
            f"2026-12-08).'"
        )
        bind.exec_driver_sql(
            f"GRANT SELECT ON {schema}.{view} TO sap_app, sap_reporting"  # noqa: S608
        )

    # Assert the safeguard rather than assume it.
    unsafe = bind.exec_driver_sql(
        "SELECT n.nspname || '.' || c.relname FROM pg_class c "
        "  JOIN pg_namespace n ON n.oid = c.relnamespace "
        " WHERE c.relkind = 'v' "
        "   AND (n.nspname, c.relname) IN (('controlling','ksb1'), "
        "        ('logistics','mb51'), ('logistics','zfi114'), "
        "        ('purchasing','me2k'), ('purchasing','me2j')) "
        "   AND NOT coalesce((SELECT option_value::boolean "
        "          FROM pg_options_to_table(c.reloptions) "
        "         WHERE option_name = 'security_invoker'), false)"
    ).scalars().all()
    if unsafe:
        raise RuntimeError(
            f"view(s) {unsafe} lack security_invoker: they would run as their "
            f"owner and bypass row-level security."
        )
    made = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        " WHERE c.relkind = 'v' AND (n.nspname, c.relname) IN (('controlling','ksb1'), "
        "       ('logistics','mb51'), ('logistics','zfi114'), "
        "       ('purchasing','me2k'), ('purchasing','me2j'))"
    ).scalar_one()
    if made != len(_VIEWS):
        raise RuntimeError(f"created {made} of {len(_VIEWS)} T-Code views")


def downgrade() -> None:
    bind = op.get_bind()
    for schema, view, _base, _tcode in _VIEWS:
        bind.exec_driver_sql(f"DROP VIEW IF EXISTS {schema}.{view}")  # noqa: S608
