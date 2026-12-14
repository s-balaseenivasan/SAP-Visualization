"""Rename reconciliation columns to the project's own vocabulary

Revision ID: 0019
Revises: 0018
Created: 2026-12-05

Reversibility: FORWARD-FIX-ONLY - reverting would restore names the
                project's standards tests reject.
Large-table impact: none - metadata table, no rows in any environment.

WHY A THIRD CORRECTION

0018 added `reporting_currency_code` to satisfy the rule that an amount
column must have a currency companion. It did not satisfy it. The
conformance test recognises a currency companion by NAME, from a fixed
vocabulary:

    waers, hwaer, currency, currency_code, curr_lc2, hsl_curr
    or any column ending in `_currency` or `_curr`

`reporting_currency_code` matches none of those - it ends in `_code`.
The column was semantically right and lexically invisible, so the
failure persisted unchanged after 0018. Renaming it to
`reporting_currency` makes it match the `_currency` suffix the rule
already accepts.

The lesson is worth recording: a standard enforced by name matching is
satisfied by the NAME, not by the intent. Adding a correct column and
assuming the check would see it is the same class of error as assuming
a column map describes a delivered layout.

ALSO RENAMED, AND WHY NOT RETYPED

Two columns matched the amount-column rule (`column_name LIKE
'%amount%'`) while holding neither amounts nor currency:

    unparseable_amount_count   - a COUNT of records (bigint)
    amount_column_business_id  - a business_column_id (varchar)

Making a count `numeric(23,2)` to satisfy a name-matching rule would be
fitting the data to the lint. They are renamed so the rule no longer
matches them:

    unparseable_amount_count  -> unparseable_value_count
    amount_column_business_id -> measured_column_business_id

The 0018 names are only one revision old and were never populated in
any environment, so nothing depends on them.
"""
from __future__ import annotations

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels = None
depends_on = None


UPGRADE_SQL = """
ALTER TABLE sap_config.import_reconciliation
    RENAME COLUMN reporting_currency_code TO reporting_currency;

ALTER TABLE sap_config.import_reconciliation
    RENAME COLUMN unparseable_amount_count TO unparseable_value_count;

ALTER TABLE sap_config.import_reconciliation
    RENAME COLUMN amount_column_business_id
               TO measured_column_business_id;

COMMENT ON COLUMN sap_config.import_reconciliation.reporting_currency IS
    'ISO 4217 code the four *_amount_total columns are expressed in. '
    'Required whenever any total is present (constraint added in 0018): '
    'sum(dmshb) and sum(wrshb) over the same 1,392,252 rows are both '
    '"the amount total" and mean different things, so a total without '
    'its basis is not a figure. Named with the _currency suffix the '
    'standards check recognises - _code was semantically right and '
    'lexically invisible to it. Q19: RMB reports as CNY, no conversion.';

COMMENT ON COLUMN
    sap_config.import_reconciliation.measured_column_business_id IS
    'The business_column_id the totals were measured on. Does not carry '
    'the word "amount": it holds a NAME, and matching the amount-column '
    'type rule would have required making a varchar numeric(23,2).';

COMMENT ON COLUMN
    sap_config.import_reconciliation.unparseable_value_count IS
    'Count of records whose amount could not be parsed. NOT counted as '
    'zero anywhere: a zero is a measurement, an unparseable value is '
    'the absence of one.';
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    raise NotImplementedError(
        "Revision 0019 is FORWARD-FIX-ONLY and refuses to downgrade. "
        "Reverting would restore `reporting_currency_code`, which the "
        "currency-companion check cannot see, and two columns whose "
        "names claim to hold amounts while holding a count and a "
        "column name."
    )
