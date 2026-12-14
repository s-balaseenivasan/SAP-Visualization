"""An INFERRED document date, kept separate from the source value.

WHY A SECOND COLUMN AND NOT A REPAIR
------------------------------------
Measured over all 1,392,252 FBL1N@6400 rows: **76** carry a Document
Date whose year is impossible while its month and day are valid -
`1010-04-19` in a row posted 08/20/2010, `0216-12-30` in a row posted
01/20/2017. These are SAP data-entry typing slips, not extraction
defects.

Repairing them in place was considered and refused. The arithmetic is
why:

* substituting the POSTING year yields a valid date for all 76, but for
  **13** of them that date falls AFTER its own posting date, which is
  impossible in FI;
* those 13 need the **PRIOR** year instead (`0216-12-30` posted
  January 2017 is almost certainly 2016-12-30);
* so **two** rules are required, and **nothing in the row says which
  one applies**. Selecting per row by "whichever lands on or before the
  posting date" is a guess.

Writing a guessed date into `document_date` would make a fabricated
business fact indistinguishable from a real SAP value. CLAUDE.md is
explicit: *"repairing them from a sibling column is a one-line change
and would be fabricating a business fact."* The `LIFNR`/`U_LIFNR` and
Q22 precedents say the same thing about sibling columns - complete
agreement is evidence, never equivalence.

So the source position is preserved exactly as it stands:
`document_date IS NULL` with `document_date_quarantined = true`,
enforced by the existing CHECK constraint. This revision adds a
SEPARATE, clearly labelled inference beside it:

* `document_date_inferred`      - the derived date, NULL when none
* `document_date_inference_rule` - which rule produced it

A report may use the inferred value; a reader can always see that it was
inferred, and by which rule. Neither column participates in the
reconciliation, which still sums `amount_company_currency` over every
row including these 76 (their -26,576,677.50 is retained).

WHY A CHECK CONSTRAINT ON THE PAIR
----------------------------------
A value with no rule, or a rule with no value, is a half-written
inference that a later reader would mistake for a measurement. The pair
is constrained together for the same reason
`document_date_quarantine_consistent` constrains its pair.

An inferred date is also only meaningful where the source value was
rejected: populating it on a row whose `document_date` loaded cleanly
would assert that a sound value needed correcting. That is constrained
too.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: The two rules, named so a reader need not infer the inference.
_RULES: tuple[str, ...] = ("POSTING_YEAR", "PRIOR_YEAR")


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE sap_fi.line_item
          ADD COLUMN IF NOT EXISTS document_date_inferred date,
          ADD COLUMN IF NOT EXISTS document_date_inference_rule
              varchar(16)
        """
    )
    op.execute(
        """
        COMMENT ON COLUMN sap_fi.line_item.document_date_inferred IS
          'DERIVED, NOT SOURCED. A document date inferred for a row '
          'whose source value carried an impossible year with a valid '
          'month and day. The source value is NOT stored here and is '
          'NOT repaired: document_date stays NULL with '
          'document_date_quarantined = true. Never present this as a '
          'SAP-sourced value.'
        """
    )
    op.execute(
        """
        COMMENT ON COLUMN
          sap_fi.line_item.document_date_inference_rule IS
          'Which rule produced document_date_inferred. POSTING_YEAR: '
          'the posting year substituted for the impossible year. '
          'PRIOR_YEAR: the year before the posting year, used where '
          'POSTING_YEAR would place the document date AFTER its own '
          'posting date, which FI does not permit.'
        """
    )

    # A value without its rule, or a rule without its value, is a
    # half-written inference. Constrain the pair.
    op.execute(
        """
        ALTER TABLE sap_fi.line_item
          ADD CONSTRAINT line_item_inferred_date_pair CHECK (
            (document_date_inferred IS NULL
               AND document_date_inference_rule IS NULL)
            OR
            (document_date_inferred IS NOT NULL
               AND document_date_inference_rule IS NOT NULL)
          )
        """
    )
    op.execute(
        f"""
        ALTER TABLE sap_fi.line_item
          ADD CONSTRAINT line_item_inference_rule_known CHECK (
            document_date_inference_rule IS NULL
            OR document_date_inference_rule IN
               ({", ".join("'" + r + "'" for r in _RULES)})
          )
        """
    )
    # An inference is only meaningful where the source value was
    # rejected. Populating it on a cleanly loaded row would assert that
    # a sound SAP value needed correcting.
    op.execute(
        """
        ALTER TABLE sap_fi.line_item
          ADD CONSTRAINT line_item_inference_only_when_quarantined
          CHECK (
            document_date_inferred IS NULL
            OR document_date_quarantined
          )
        """
    )
    # An inferred document date after its own posting date is the very
    # condition that made the single-rule repair wrong. Refuse it in the
    # database so no future writer can reintroduce it.
    op.execute(
        """
        ALTER TABLE sap_fi.line_item
          ADD CONSTRAINT line_item_inferred_date_not_after_posting
          CHECK (
            document_date_inferred IS NULL
            OR document_date_inferred <= posting_date
          )
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE sap_fi.line_item
          DROP CONSTRAINT IF EXISTS
            line_item_inferred_date_not_after_posting,
          DROP CONSTRAINT IF EXISTS
            line_item_inference_only_when_quarantined,
          DROP CONSTRAINT IF EXISTS line_item_inference_rule_known,
          DROP CONSTRAINT IF EXISTS line_item_inferred_date_pair,
          DROP COLUMN IF EXISTS document_date_inference_rule,
          DROP COLUMN IF EXISTS document_date_inferred
        """
    )
