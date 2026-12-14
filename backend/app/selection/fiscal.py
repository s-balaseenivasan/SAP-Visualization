"""SAP fiscal calendar primitives.

Preserves original SAP GJAHR / MONAT / BUDAT semantics and derives calendar
fields alongside them. Never substitutes calendar month for SAP posting period.

Evidence: docs/fiscal-calendar.md - company 6400 changed fiscal year variant
on 2017-10-01; the rule below reproduces (GJAHR, MONAT) for all 1,392,252
measured rows with zero violations.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

# Regular SAP posting periods.
MIN_REGULAR_PERIOD = 1
MAX_REGULAR_PERIOD = 12
# Special (year-end adjustment) periods.
MIN_SPECIAL_PERIOD = 13
MAX_SPECIAL_PERIOD = 16


class FiscalConfigError(ValueError):
    """Raised when fiscal configuration itself is invalid."""


class FiscalValidationError(ValueError):
    """Raised when user-supplied fiscal input is invalid."""


@dataclass(frozen=True)
class FiscalYearVariant:
    """An SAP fiscal year variant valid over a date range.

    start_month is the calendar month in which fiscal period 1 falls.
      12 periods starting January  -> start_month=1  (calendar year variant)
      12 periods starting October  -> start_month=10 (Oct-Sep variant)

    year_shift is added to the calendar year for months at or after
    start_month when the fiscal year is named for the *ending* calendar year.
    For the measured 6400 Oct-Sep variant, Oct 2017 -> GJAHR 2018, so
    year_shift = 1.
    """

    code: str
    start_month: int
    year_shift: int = 0
    valid_from: date | None = None
    valid_to: date | None = None  # exclusive

    def __post_init__(self) -> None:
        if not 1 <= self.start_month <= 12:
            raise FiscalConfigError(
                f"start_month must be 1-12, got {self.start_month}"
            )
        if self.year_shift not in (0, 1):
            raise FiscalConfigError(
                f"year_shift must be 0 or 1, got {self.year_shift}"
            )

    def covers(self, d: date) -> bool:
        if self.valid_from is not None and d < self.valid_from:
            return False
        if self.valid_to is not None and d >= self.valid_to:
            return False
        return True

    def period_of(self, d: date) -> int:
        """SAP posting period for a posting date under this variant."""
        return ((d.month - self.start_month) % 12) + 1

    def fiscal_year_of(self, d: date) -> int:
        """SAP fiscal year (GJAHR) for a posting date under this variant."""
        if self.start_month == 1:
            return d.year
        return d.year + self.year_shift if d.month >= self.start_month else d.year


# Measured variants for company code 6400 (docs/fiscal-calendar.md).
VARIANT_CALENDAR = FiscalYearVariant(code="K4", start_month=1, year_shift=0)
VARIANT_OCT_SEP = FiscalYearVariant(code="V3", start_month=10, year_shift=1)


def fiscal_period_key(fiscal_year: int, period: int) -> int:
    """Monotonic composite key: GJAHR * 100 + MONAT.

    This is what makes a cross-year fiscal range a single ordered BETWEEN.
    Applying independent BETWEEN conditions to year and period is WRONG:
    measured on real data, FY2018/P10..FY2019/P03 returns 0 rows one way and
    129,535 rows (spanning 2018/01-2019/12) the other, against a correct
    66,906 rows. See docs/selection-engine.md 4.2.
    """
    return fiscal_year * 100 + period


def calendar_period_key(year: int, month: int) -> int:
    """Monotonic calendar key, kept strictly separate from the fiscal key."""
    return year * 100 + month


def validate_period(period: int, *, allow_special: bool = False) -> None:
    upper = MAX_SPECIAL_PERIOD if allow_special else MAX_REGULAR_PERIOD
    if not MIN_REGULAR_PERIOD <= period <= upper:
        hint = " (special periods 13-16 not enabled for this dataset)" if (
            not allow_special and MIN_SPECIAL_PERIOD <= period <= MAX_SPECIAL_PERIOD
        ) else ""
        raise FiscalValidationError(
            f"Posting period must be {MIN_REGULAR_PERIOD}-{upper}, got {period}{hint}"
        )


def validate_fiscal_range(
    fy_from: int, period_from: int, fy_to: int, period_to: int,
    *, allow_special: bool = False,
) -> None:
    """Validate an inclusive fiscal period range. Never reorders user input."""
    validate_period(period_from, allow_special=allow_special)
    validate_period(period_to, allow_special=allow_special)
    lo = fiscal_period_key(fy_from, period_from)
    hi = fiscal_period_key(fy_to, period_to)
    if lo > hi:
        raise FiscalValidationError(
            f"Fiscal period From ({fy_from}/{period_from:02d}) must not exceed "
            f"To ({fy_to}/{period_to:02d})"
        )
