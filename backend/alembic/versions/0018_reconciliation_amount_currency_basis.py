"""Give import_reconciliation's amount totals a currency basis

Revision ID: 0018
Revises: 0017
Created: 2026-12-05

Reversibility: FORWARD-FIX-ONLY - the dropped/renamed columns existed
                only in 0016/0017 and were never populated; restoring
                the uncompanioned amount columns would reintroduce the
                standards violation.
Large-table impact: none - metadata table, no rows in any environment.

THE DEFECT, FOUND BY THE PROJECT'S OWN STANDARDS TESTS

0016 added four amount columns to `sap_config.import_reconciliation`:

    source_amount_total, accepted_amount_total,
    rejected_amount_total, loaded_amount_total

with no currency column in the same table. Two conformance tests failed:

    amount columns with no currency column in the same table:
      ['sap_config.import_reconciliation.source_amount_total', ...]

    amount columns not numeric(_,2):
      [('...', 'unparseable_amounts', 'bigint', '0'),
       ('...', 'amount_business_column', 'character varying', '-')]

The first is the serious one, and it is the project's own
`dmshb`/`wrshb` rule applied to a new table. A stored total with no
currency basis can be read, quoted and reconciled against without
anyone knowing what it measures. Measured precedent:
`sum(dmshb) = -1,091,062,891.25` (one local currency, INR) and
`sum(wrshb) = 19,346,592,115.61` (fifteen document currencies) are both
"the amount total" of the same 1,392,252 rows and mean different things.

WHAT CHANGES

A `reporting_currency_code` column is added, holding the ISO 4217 code
the four totals are expressed in, and it is NOT NULL whenever any total
is present. So a total cannot be stored without its basis.

The per-currency breakdown in `sap_config.import_currency_total` is
unchanged and remains the authority when a dataset spans currencies.
These four columns are the single-currency summary - valid only when
the dataset has one reporting currency, which the application enforces
via `AmountTotals.aggregate_or_refuse()`.

The two cosmetic findings are resolved by RENAMING rather than
retyping, because neither column is an amount:

    unparseable_amounts    -> unparseable_amount_count   (a count)
    amount_business_column -> amount_column_business_id  (a name)

Renaming is correct here: making a count `numeric(23,2)` to satisfy a
name-matching rule would be fitting the data to the lint.

WHY A NEW REVISION

0016 and 0017 are applied and their checksums recorded. This project has
already had the checksum guard catch in-place amendments twice (0013,
0014). Fix forward.
"""
from __future__ import annotations

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels = None
depends_on = None


UPGRADE_SQL = """
ALTER TABLE sap_config.import_reconciliation
    RENAME COLUMN unparseable_amounts TO unparseable_amount_count;

ALTER TABLE sap_config.import_reconciliation
    RENAME COLUMN amount_business_column TO amount_column_business_id;

ALTER TABLE sap_config.import_reconciliation
    ADD COLUMN IF NOT EXISTS reporting_currency_code varchar(3);

-- A total without its currency basis is unstorable. The constraint is
-- stated over all four totals: if ANY is present the basis is required.
ALTER TABLE sap_config.import_reconciliation
    ADD CONSTRAINT import_reconciliation_amount_needs_currency
    CHECK (
        (source_amount_total   IS NULL
         AND accepted_amount_total IS NULL
         AND rejected_amount_total IS NULL
         AND loaded_amount_total   IS NULL)
        OR reporting_currency_code IS NOT NULL
    );

COMMENT ON COLUMN sap_config.import_reconciliation.reporting_currency_code IS
    'ISO 4217 code the four *_amount_total columns are expressed in. '
    'Required whenever any total is present: sum(dmshb) and sum(wrshb) '
    'over the same 1,392,252 rows are both "the amount total" and mean '
    'different things, so a total without its basis is not a figure. '
    'Q19: RMB is reported as CNY, no conversion.';

COMMENT ON COLUMN sap_config.import_reconciliation.amount_column_business_id IS
    'The business_column_id the totals were measured on. Renamed from '
    'amount_business_column, which matched the amount-column naming '
    'rule while holding a NAME rather than an amount.';

COMMENT ON COLUMN
    sap_config.import_reconciliation.unparseable_amount_count IS
    'Count of records whose amount could not be parsed. These are NOT '
    'counted as zero: a zero is a measurement, an unparseable value is '
    'the absence of one.';
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    raise NotImplementedError(
        "Revision 0018 is FORWARD-FIX-ONLY and refuses to downgrade. "
        "Reversing it would drop reporting_currency_code and restore "
        "four amount columns with no currency basis, which the "
        "project's own standards tests reject - the same rule that "
        "keeps sum(dmshb) and sum(wrshb) from being interchanged."
    )
