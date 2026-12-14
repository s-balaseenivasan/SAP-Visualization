"""Repoint `sap_config.dataset.business_table` after the `0038` rename.

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-06

WHY
---
`0038` renamed the schema `sap_fi` to `financial_accounting`. That is a
catalog operation: PostgreSQL rewrote every object reference it owns.
It did **not** rewrite a schema name stored as **DATA** inside a table,
and `sap_config.dataset.business_table` holds exactly that - a
schema-qualified table name as `text`.

Measured 2026-12-06 after `0038` was applied:

    historical_data      4 of 4 rows  = 'sap_fi.line_item'   (stale)
    sap_provision_test   6 of 6 rows  = 'sap_fi.line_item'   (stale)
    schema sap_fi                     DOES NOT EXIST in either database

So every row named a schema that is gone.

THE LIVE CONSEQUENCE - A SECURITY GUARD THAT SILENTLY STOPPED GUARDING
----------------------------------------------------------------------
`app/api/v1/archive_routes.py::_VERSION_VISIBLE` excludes rows belonging
to a SUPERSEDED dataset version:

    AND NOT EXISTS (SELECT 1 FROM sap_config.dataset d
                      JOIN sap_config.dataset_version v ...
                     WHERE d.business_table = 'financial_accounting.line_item'
                       AND ... v.state = 'PUBLISHED'
                       AND v.dataset_version_id <> li.dataset_version_id)

The literal was updated with the rename; the stored data was not.
Measured against production: the predicate matched **0** rows where it
should match 4. A `NOT EXISTS` whose inner query returns nothing is
always TRUE, so the guard **passed every row** - it did not fail, it
stopped filtering.

⚠ **No data is exposed TODAY**, and that is not the same as "no defect".
Measured: each of the four datasets has exactly **1** version, and the
fact table carries exactly **1** `dataset_version_id` per dataset, so
there is currently no superseded version for the dead guard to admit.
This project has a name for that - *protection by absence of data is not
protection*. The first re-import would create the second version and the
guard would not be there.

HOW IT SURFACED
---------------
Not from reading the rename, and not from a failing test. The full suite
reported **30 new SKIPS** - "FBL3N_1885 has no published version here" -
while both datasets were demonstrably PUBLISHED. The skip condition
joined on `business_table`, so the tests were not wrong: they correctly
observed that nothing matched. **A skip is a measurement; this one was
reporting a real defect in the shape of absence.**

WHY A MIGRATION AND NOT A SCRIPT
--------------------------------
The value is a consequence of a schema rename performed by a migration,
and `sap_provision_test` needs the identical correction. A one-off UPDATE
run by hand against two databases is exactly the drift `0038` created.

Reversibility: FULL, and verified by execution in both directions as
part of the `0039 -> 0037 -> 0039` chain. ⚠ `0039` and `0038` must be
reversed TOGETHER: downgrading to `0038` alone leaves `business_table`
naming `sap_fi` while the schema is still `financial_accounting`. That
is why `downgrade()` does not assert its target schema exists - see the
note on its own docstring, which records the measured failure.

Large-table impact: NONE. `sap_config.dataset` holds single-digit rows
(4 in production, 6 in the test database); no fact row is touched and no
index is rebuilt.
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

OLD = "sap_fi.line_item"
NEW = "financial_accounting.line_item"


def _repoint(frm: str, to: str, *, require_schema: str | None) -> None:
    """Rewrite the stored table name, refusing if the target schema is
    absent.

    The guard matters in both directions: applying this against a
    database where `0038` never ran would point every dataset at a
    schema that does not exist - the same defect with the names swapped.
    A migration that can create the condition it exists to fix is not a
    fix.

    ⚠ Written as plain statements rather than one `DO $$` block, and
    measured why: inside `DO`, the body is a STRING LITERAL to
    PostgreSQL, so a bound parameter cannot be typed and psycopg raises
    `IndeterminateDatatype: could not determine data type of parameter
    $1`. Same family as the project's recorded
    `CREATE ROLE ... PASSWORD` finding. Binding works here because these
    are real statements; nothing is interpolated.
    """
    bind = op.get_bind()

    if require_schema is not None:
        exists = bind.scalar(
            sa.text("SELECT count(*) FROM pg_namespace WHERE nspname = :s"),
            {"s": require_schema},
        )
        if not exists:
            raise RuntimeError(
                f"refusing to repoint business_table: schema "
                f"{require_schema!r} does not exist, so the new value would "
                "dangle exactly as the old one does"
            )

    result = bind.execute(
        sa.text(
            "UPDATE sap_config.dataset SET business_table = :to "
            " WHERE business_table = :frm"
        ),
        {"to": to, "frm": frm},
    )
    print(f"0039: repointed {result.rowcount} dataset row(s) {frm} -> {to}")

    left = bind.scalar(
        sa.text(
            "SELECT count(*) FROM sap_config.dataset "
            " WHERE business_table = :frm"
        ),
        {"frm": frm},
    )
    if left:
        raise RuntimeError(
            f"repoint incomplete: {left} row(s) still name {frm!r}"
        )


def upgrade() -> None:
    _repoint(OLD, NEW, require_schema="financial_accounting")


def downgrade() -> None:
    """Restore `sap_fi.line_item`.

    ⚠ `require_schema` is deliberately **not** asserted here, and the
    reason was found by executing the downgrade rather than reasoning
    about it: Alembic runs `0039.downgrade()` BEFORE `0038.downgrade()`,
    so at this moment `financial_accounting` still exists and `sap_fi`
    does not. Asserting the target schema would make the chain
    **non-reversible** - measured: `downgrade 0037` failed at this exact
    line with `RuntimeError: schema 'sap_fi' does not exist`, leaving
    head pinned at `0039`.

    The forward guard is kept, because `upgrade()` has no such ordering
    constraint - `0038` has already run by then, so the schema it needs
    genuinely must be there. The two directions are not symmetric, and
    pretending they are would either weaken the useful guard or break
    the reverse path.
    """
    _repoint(NEW, OLD, require_schema=None)
