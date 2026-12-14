"""The single currency and amount standard.

ISO 4217 codes. numeric(23,2). Never assume INR. Never convert without an
approved rate and conversion date. Transaction currency and company/local
currency are always distinguishable.

Measured context: FBL1N_6400 alone carries 15 distinct currency codes, and
includes BOTH `RMB` and `CNY` for the same currency (R-39). `RMB` is not an
ISO 4217 code. Summing across codes, or treating those two as different
currencies, both produce wrong totals.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Final

#: Storage precision. numeric(23,2) throughout - never float, because this
#: is financial data and IEEE-754 cannot represent it exactly.
AMOUNT_PRECISION: Final = 23
AMOUNT_SCALE: Final = 2

_QUANT = Decimal("0.01")

#: ISO 4217 alphabetic codes seen in or expected for this archive. Not the
#: full ISO list - extend deliberately as datasets are profiled, so an
#: unexpected code is caught rather than silently accepted.
ISO4217_CODES: Final = frozenset({
    # The 14 ISO codes MEASURED in FBL1N_6400 (2026-12-04), with row counts:
    #   INR 1,336,387 · EUR 36,491 · USD 17,769 · CNY 460 · JPY 294
    #   LKR 220 · GBP 82 · CHF 29 · SGD 24 · BRL 6 · DKK 4 · AED 3
    #   MVR 2 · HKD 2        (plus non-ISO "RMB" 479 - see NON_ISO_ALIASES)
    "AED", "BRL", "CHF", "CNY", "DKK", "EUR", "GBP", "HKD", "INR", "JPY",
    "LKR", "MVR", "SGD", "USD",
    # Plausible for future datasets; added deliberately, not speculatively.
    "AUD", "CAD", "CZK", "HUF", "IDR", "ILS", "KRW", "MXN", "MYR", "NOK",
    "NZD", "PHP", "PLN", "RUB", "SAR", "SEK", "THB", "TRY", "TWD", "VND",
    "ZAR",
})

#: Non-ISO codes present in the SAP source, mapped to their ISO equivalent.
#:
#: `RMB` is the popular name for the Chinese currency; `CNY` is its ISO 4217
#: code. Both appear in FBL1N_6400 for the same currency.
#:
#: NOTE: applying this mapping CHANGES REPORTED GROUPINGS, so it is gated on
#: owner approval (gap analysis section 6, item D). `normalise_currency_code`
#: therefore does not apply it unless explicitly asked, and the original code
#: is always retained in `source_currency_code`.
NON_ISO_ALIASES: Final = {
    "RMB": "CNY",
}


class CurrencyStandardError(ValueError):
    """A currency or amount violated the application standard."""


def is_iso4217(code: str) -> bool:
    """Whether a code is a recognised ISO 4217 alphabetic code."""
    return isinstance(code, str) and code.upper() in ISO4217_CODES


def normalise_currency_code(code: str, *, apply_aliases: bool = False) -> str:
    """Canonicalise a currency code.

    Upper-cases and validates. `apply_aliases` maps known non-ISO codes
    (RMB -> CNY) and defaults to **False**: that mapping changes reported
    groupings and is gated on owner approval. The caller must opt in, and
    must retain the original in `source_currency_code`.
    """
    if not isinstance(code, str) or not code.strip():
        raise CurrencyStandardError(f"currency code required; got {code!r}")

    # SAP stores these space-padded (`char(5)` holding "INR  "), so trimming
    # is mandatory, not cosmetic: "INR  " != "INR" would split one currency
    # into two groups in every aggregate.

    upper = code.strip().upper()

    if apply_aliases and upper in NON_ISO_ALIASES:
        return NON_ISO_ALIASES[upper]

    if upper in ISO4217_CODES:
        return upper

    if upper in NON_ISO_ALIASES:
        raise CurrencyStandardError(
            f"{upper!r} is not an ISO 4217 code (ISO equivalent: "
            f"{NON_ISO_ALIASES[upper]!r}). Normalisation changes reported "
            f"groupings and needs owner approval - pass apply_aliases=True "
            f"only once that approval is recorded, and keep the original in "
            f"source_currency_code."
        )

    raise CurrencyStandardError(
        f"unrecognised currency code {upper!r}. Add it to ISO4217_CODES "
        f"deliberately after profiling the dataset - do not accept unknown "
        f"codes silently."
    )


def to_amount(value: object) -> Decimal:
    """Coerce to the storage precision. Rejects float.

    A float argument is refused rather than converted: 0.1 is not 0.1 in
    binary floating point, and the error compounds across 88 million rows.
    """
    if isinstance(value, float):
        raise CurrencyStandardError(
            "amounts must never be float; pass Decimal or str. "
            "numeric(23,2) cannot be represented exactly in IEEE-754."
        )
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int) and not isinstance(value, bool):
        dec = Decimal(value)
    elif isinstance(value, str):
        try:
            dec = Decimal(value.strip())
        except InvalidOperation as exc:
            raise CurrencyStandardError(f"not a valid amount: {value!r}") from exc
    else:
        raise CurrencyStandardError(f"not a valid amount: {value!r}")
    return dec.quantize(_QUANT, rounding=ROUND_HALF_UP)


def format_amount(value: object) -> str:
    """Serialise an amount for the API: a STRING with exactly 2 decimals.

    A string, not a JSON number, because a JSON number is a double in most
    clients and would silently lose precision on financial data.
    """
    return str(to_amount(value))


def normalise_trailing_minus(raw: str) -> str:
    """Convert SAP's trailing-minus form to a leading sign.

    81% of FBL1N_1885 rows use `1500-`. Parsed naively this becomes a
    positive number, flipping the sign of a financial figure (R-09).
    """
    if not isinstance(raw, str):
        raise CurrencyStandardError(f"expected str; got {raw!r}")
    s = raw.strip()
    if s.endswith("-"):
        return "-" + s[:-1].strip()
    return s


@dataclass(frozen=True)
class CurrencyTotal:
    """A total for ONE currency.

    Aggregates are always a list of these, never a single scalar. A total
    across mixed currencies is meaningless, and an API or report that shows
    one is the defect this type exists to prevent.
    """

    currency: str
    row_count: int
    total_amount: Decimal

    def __post_init__(self) -> None:
        if not is_iso4217(self.currency):
            raise CurrencyStandardError(
                f"CurrencyTotal requires an ISO 4217 code; got "
                f"{self.currency!r}"
            )
        if self.row_count < 0:
            raise CurrencyStandardError("row_count cannot be negative")

    def to_api(self) -> dict[str, object]:
        return {
            "currency": self.currency,
            "row_count": self.row_count,
            "total_amount": format_amount(self.total_amount),
        }


def assert_single_currency(totals: list[CurrencyTotal]) -> CurrencyTotal:
    """Return the only total, or refuse.

    Use where a caller genuinely needs one figure. It refuses rather than
    summing, because silently adding USD to INR is exactly the failure this
    standard forbids.
    """
    if len(totals) != 1:
        found = sorted(t.currency for t in totals)
        raise CurrencyStandardError(
            f"expected a single currency; got {len(totals)} ({found}). "
            f"A total across currencies is not meaningful - report per "
            f"currency instead."
        )
    return totals[0]
