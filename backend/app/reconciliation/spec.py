"""The financial reconciliation specification, and what makes one valid.

The defect this module exists to prevent (2026-12-04): a verification of
the protected benchmark summed `wrshb` and compared it against the recorded
reference figure, which is a `dmshb` total. The two columns hold different
financial meanings - `wrshb` is the document-currency amount, `dmshb` the
local-currency amount - so the comparison was meaningless:

    sum(wrshb)   =  19,346,592,115.61
    sum(dmshb)   =  -1,091,062,891.25   <- the protected reference
    sum(amt_lc2) =       5,328,475.62

The sums differ by orders of magnitude AND by sign, so the mistake was
loud. A quieter version of it - two columns in the same currency basis -
would not be, which is why the reference is expressed as a named field
rather than "the amount".

A reconciliation reference is therefore only meaningful when it names the
exact source amount field, its currency field, and the record scope. This
module makes an unnamed amount impossible to express.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final


class ReconciliationError(ValueError):
    """A reconciliation was specified or executed incorrectly."""


#: Amount columns of the frozen benchmark table and their currency basis.
#: Deliberately explicit: `wrshb` and `dmshb` are NOT interchangeable, and
#: no canonical English business name is assigned to either here - naming
#: requires the currency basis and semantics to be verified first (Q17 is
#: approved as a naming standard, but these two mappings are not approved).
BENCH_AMOUNT_FIELDS: Final[dict[str, str]] = {
    "wrshb": "waers",    # document-currency amount -> document currency
    "dmshb": "hwaer",    # local-currency amount -> local currency
    "amt_lc2": "curr_lc2",  # second local-currency amount -> its code
}


@dataclass(frozen=True)
class ReconciliationSpec:
    """A reconciliation target that cannot be stated ambiguously.

    Every field is required because every one of them changes the expected
    figure. `amount_field` and `currency_field` are separate so that a
    total can never be quoted without the basis it was measured in.
    """

    dataset_id: str
    t_code: str
    source_system: str
    company_code: str
    amount_field: str
    currency_field: str
    expected_record_count: int
    expected_total: Decimal
    evidence: str
    fiscal_scope: str = "ALL"
    record_identity: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        if not self.amount_field:
            raise ReconciliationError(
                "amount_field is required: a total without a named source "
                "amount column is not reconcilable (the wrshb/dmshb defect)"
            )
        if not self.currency_field:
            raise ReconciliationError(
                f"currency_field is required for amount_field "
                f"{self.amount_field!r}: an amount without a currency basis "
                f"cannot be compared"
            )
        if self.amount_field == self.currency_field:
            raise ReconciliationError(
                "amount_field and currency_field must be different columns"
            )
        if self.expected_record_count < 0:
            raise ReconciliationError("expected_record_count cannot be negative")
        if not self.company_code:
            raise ReconciliationError(
                "company_code is required: reconciliation scope is per "
                "company code (filter on BUKRS/RBUKRS, never WERKS)"
            )
        if not self.evidence:
            raise ReconciliationError(
                "evidence is required: an unmeasured figure must not be "
                "recorded as a reconciliation reference"
            )

    def describe(self) -> str:
        return (
            f"{self.dataset_id}@{self.company_code}: "
            f"{self.expected_record_count:,} records, "
            f"sum({self.amount_field}) = {self.expected_total} "
            f"[currency basis: {self.currency_field}, scope: {self.fiscal_scope}]"
        )


#: The protected benchmark reference. 1,392,252 real rows of FBL1N@6400.
#: `sap_bench` is never Alembic-managed and must not be modified.
FBL1N_6400_BENCHMARK: Final = ReconciliationSpec(
    dataset_id="FBL1N_6400",
    t_code="FBL1N",
    source_system="SAP_ARCHIVE",
    company_code="6400",
    amount_field="dmshb",
    currency_field="hwaer",
    expected_record_count=1_392_252,
    expected_total=Decimal("-1091062891.25"),
    evidence=(
        "Measured on sap_bench.fi_line_item_flat, 2026-12-04: "
        "select count(*), sum(dmshb) -> 1392252, -1091062891.25. "
        "sum(wrshb) = 19346592115.61 and sum(amt_lc2) = 5328475.62 are "
        "DIFFERENT financial meanings and must never be substituted."
    ),
    record_identity=("bukrs", "belnr", "gjahr", "buzei"),
)


def assert_amount_field_matches(
    spec: ReconciliationSpec, amount_field: str
) -> None:
    """Refuse a reconciliation run against the wrong amount column.

    This is the guard the earlier verification lacked. It is deliberately a
    hard failure rather than a warning: a reconciliation that compares the
    wrong column produces a confident wrong answer.
    """
    if amount_field != spec.amount_field:
        other = BENCH_AMOUNT_FIELDS.get(amount_field)
        extra = (
            f" {amount_field!r} has currency basis {other!r}, "
            f"not {spec.currency_field!r}."
            if other
            else ""
        )
        raise ReconciliationError(
            f"reconciliation for {spec.dataset_id} is defined on "
            f"{spec.amount_field!r} but was run against {amount_field!r}."
            f"{extra} These columns hold different financial meanings; "
            f"substituting one for the other invalidates the comparison."
        )


def currency_wise_totals_required(totals: dict[str, Decimal]) -> bool:
    """Whether a per-currency breakdown is needed to interpret a total.

    A single aggregate over more than one currency is not a meaningful
    figure: FBL1N_6400 carries 15 currencies, including `RMB` and `CNY` for
    the same currency. Q19 normalises `RMB` to `CNY` for reporting while
    preserving `source_currency_code`, with NO monetary conversion - so
    summing across currency codes without a breakdown hides the mix.
    """
    return len({c for c, v in totals.items() if v != 0}) > 1
