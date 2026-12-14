"""Centralised application standards - ONE APPLICATION = ONE STANDARD.

Nothing in here may be re-declared in a module. A module that formats its
own date is a defect even when the output happens to match, because the two
copies will diverge eventually and silently - the same failure mode as R-56
(two correlation sources) and R-02 (per-dataset date handling).

Normative specification: docs/architecture/standards.md
"""
from __future__ import annotations

from app.standards.dates import (
    API_DATE_FORMAT,
    API_DATETIME_FORMAT,
    DISPLAY_DATE_FORMAT,
    DQ_FLAG_VALUES,
    SPECIAL_PERIODS,
    fiscal_period_key,
    format_api_date,
    format_display_date,
    parse_api_date,
)
from app.standards.money import (
    AMOUNT_PRECISION,
    AMOUNT_SCALE,
    CurrencyTotal,
    format_amount,
    is_iso4217,
    normalise_currency_code,
)
from app.standards.naming import (
    FORBIDDEN_COLUMN_PATTERNS,
    is_valid_column_name,
    is_valid_table_name,
    naming_violations,
)
from app.standards.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    validate_page_size,
)

__all__ = [
    "AMOUNT_PRECISION",
    "AMOUNT_SCALE",
    "API_DATETIME_FORMAT",
    "API_DATE_FORMAT",
    "DEFAULT_PAGE_SIZE",
    "DISPLAY_DATE_FORMAT",
    "DQ_FLAG_VALUES",
    "FORBIDDEN_COLUMN_PATTERNS",
    "MAX_PAGE_SIZE",
    "SPECIAL_PERIODS",
    "CurrencyTotal",
    "fiscal_period_key",
    "format_amount",
    "format_api_date",
    "format_display_date",
    "is_iso4217",
    "is_valid_column_name",
    "is_valid_table_name",
    "naming_violations",
    "normalise_currency_code",
    "parse_api_date",
    "validate_page_size",
]
