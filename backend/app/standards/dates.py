"""The single date and time standard.

Storage   DATE for business dates, TIMESTAMPTZ for system timestamps
API       YYYY-MM-DD; datetimes ISO 8601 with offset
Display   DD-MM-YYYY

Source data uses THREE formats, varying per column rather than per dataset:
DD.MM.YYYY, MM/DD/YYYY, and an SAP-internal ISO form found inside
FBL1N_6400. Parsing is therefore strict and driven by the data dictionary -
never inferred. `01.02.2019` is a different date under two of the three
formats and a wrong guess is silent, which is why this module offers no
"smart" parser.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Final

#: Wire formats. Changing these is a breaking API change.
API_DATE_FORMAT: Final = "%Y-%m-%d"
API_DATETIME_FORMAT: Final = "%Y-%m-%dT%H:%M:%S%z"

#: Frontend display format, as set by the project owner.
DISPLAY_DATE_FORMAT: Final = "%d-%m-%Y"

_API_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

#: Fiscal periods 13-16 are year-end special periods, NOT months. Rendering
#: "13" in a month dropdown is a defect.
SPECIAL_PERIODS: Final = frozenset({13, 14, 15, 16})
MIN_PERIOD: Final = 1
MAX_PERIOD: Final = 16

#: Shared vocabulary for data-quality flags. A column whose parse can fail
#: gets a `dq_<column>_flag` carrying one of these. NULL means clean.
#:
#: Measured in FBL1N_6400: dq_bldat_flag = 51 sap_internal_iso + 25
#: implausible_year; dq_netdt_flag = 2,072 + 35. Zero rows dropped.
DQ_FLAG_VALUES: Final = frozenset({
    "sap_internal_iso",   # the third, SAP-internal ISO date form (DQ-20)
    "implausible_year",   # year outside a plausible business range
    "unparsable",         # no configured format matched
})

#: Plausible business range. Outside this, flag rather than accept - the
#: real data contained values like 1010-06-17.
MIN_PLAUSIBLE_YEAR: Final = 1990
MAX_PLAUSIBLE_YEAR: Final = 2100


class DateStandardError(ValueError):
    """A date violated the application standard."""


# --------------------------------------------------------------------------
# API boundary
# --------------------------------------------------------------------------

def format_api_date(value: date) -> str:
    """Render a date for the API: always YYYY-MM-DD."""
    return value.strftime(API_DATE_FORMAT)


def parse_api_date(raw: str) -> date:
    """Parse an API date. Accepts YYYY-MM-DD and nothing else.

    No locale guessing: an API that accepts both 01/02/2019 and 01.02.2019
    has no single interpretation, and the caller never learns which it got.
    """
    if not isinstance(raw, str) or not _API_DATE_RE.match(raw):
        raise DateStandardError(
            f"API dates must be YYYY-MM-DD; got {raw!r}"
        )
    try:
        return datetime.strptime(raw, API_DATE_FORMAT).date()
    except ValueError as exc:
        raise DateStandardError(f"not a valid date: {raw!r}") from exc


def format_api_datetime(value: datetime) -> str:
    """Render a datetime as ISO 8601 with offset.

    A naive datetime is rejected rather than assumed to be UTC or local:
    guessing the zone of a timestamp is how audit trails drift.
    """
    if value.tzinfo is None:
        raise DateStandardError(
            "datetimes must be timezone-aware; store TIMESTAMPTZ and keep "
            "the offset"
        )
    return value.isoformat()


# --------------------------------------------------------------------------
# display
# --------------------------------------------------------------------------

def format_display_date(value: date | None) -> str:
    """Render a date for the UI: always DD-MM-YYYY. None renders empty."""
    if value is None:
        return ""
    return value.strftime(DISPLAY_DATE_FORMAT)


# --------------------------------------------------------------------------
# fiscal
# --------------------------------------------------------------------------

def validate_period(period: int) -> int:
    """Fiscal period must be 1-16. 13-16 are special periods."""
    if not isinstance(period, int) or isinstance(period, bool):
        raise DateStandardError(f"fiscal period must be an int; got {period!r}")
    if not MIN_PERIOD <= period <= MAX_PERIOD:
        raise DateStandardError(
            f"fiscal period must be {MIN_PERIOD}-{MAX_PERIOD} "
            f"(13-16 are year-end special periods); got {period}"
        )
    return period


def is_special_period(period: int) -> bool:
    return period in SPECIAL_PERIODS


def fiscal_period_key(fiscal_year: int, period: int) -> int:
    """The composite key used for cross-year range queries.

    `gjahr * 100 + monat`, matching the STORED generated column.

    This exists because applying independent BETWEEN conditions to year and
    period returns the WRONG SET for a cross-year range: 2018/10 to 2019/03
    as `year BETWEEN 2018 AND 2019 AND period BETWEEN 10 AND 3` is empty,
    and with the bounds swapped it wrongly includes 2018/03 and 2019/10.
    One composite BETWEEN is correct.
    """
    validate_period(period)
    if not isinstance(fiscal_year, int) or isinstance(fiscal_year, bool):
        raise DateStandardError(f"fiscal year must be an int; got {fiscal_year!r}")
    if not MIN_PLAUSIBLE_YEAR <= fiscal_year <= MAX_PLAUSIBLE_YEAR:
        raise DateStandardError(f"implausible fiscal year: {fiscal_year}")
    return fiscal_year * 100 + period


def is_plausible_year(year: int) -> bool:
    """Whether a parsed year is inside the plausible business range."""
    return MIN_PLAUSIBLE_YEAR <= year <= MAX_PLAUSIBLE_YEAR


def classify_parse_failure(year: int | None) -> str:
    """Pick the dq_* flag for a failed or suspicious parse."""
    if year is None:
        return "unparsable"
    return "clean" if is_plausible_year(year) else "implausible_year"
