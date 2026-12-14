"""Enforcement tests for the application-wide standards.

ONE APPLICATION = ONE STANDARD. A standard that only exists in a document
drifts; these tests make it fail a build instead.

Each test states the real defect it guards against, because a validator
whose purpose is unclear eventually gets an exception added to it.
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

pytestmark = [pytest.mark.unit]

from app.standards.dates import (  # noqa: E402
    API_DATE_FORMAT,
    DISPLAY_DATE_FORMAT,
    DQ_FLAG_VALUES,
    SPECIAL_PERIODS,
    DateStandardError,
    classify_parse_failure,
    fiscal_period_key,
    format_api_date,
    format_api_datetime,
    format_display_date,
    is_special_period,
    parse_api_date,
    validate_period,
)
from app.standards.money import (  # noqa: E402
    AMOUNT_SCALE,
    ISO4217_CODES,
    NON_ISO_ALIASES,
    CurrencyStandardError,
    CurrencyTotal,
    assert_single_currency,
    format_amount,
    is_iso4217,
    normalise_currency_code,
    normalise_trailing_minus,
    to_amount,
)
from app.standards.naming import (  # noqa: E402
    EXEMPT_TABLES,
    explain_column,
    is_valid_column_name,
    is_valid_table_name,
    missing_audit_columns,
    naming_violations,
)
from app.standards.pagination import (  # noqa: E402
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    PaginationStandardError,
    pagination_meta,
    validate_page_size,
    validate_sort_is_total,
)

# ==========================================================================
# DATES
# ==========================================================================

class TestDateStandard:
    def test_api_format_is_iso(self):
        assert format_api_date(date(2019, 3, 31)) == "2019-03-31"
        assert API_DATE_FORMAT == "%Y-%m-%d"

    def test_display_format_is_dd_mm_yyyy(self):
        """Set by the project owner. DD-MM-YYYY everywhere in the UI."""
        assert format_display_date(date(2019, 3, 31)) == "31-03-2019"
        assert DISPLAY_DATE_FORMAT == "%d-%m-%Y"

    def test_display_of_none_is_empty_not_the_word_none(self):
        assert format_display_date(None) == ""

    def test_api_parse_accepts_only_iso(self):
        assert parse_api_date("2019-03-31") == date(2019, 3, 31)

    @pytest.mark.parametrize(
        "bad",
        ["31-03-2019", "31.03.2019", "03/31/2019", "2019/03/31",
         "2019-3-31", "20190331", "", "today", None, 20190331],
    )
    def test_api_parse_rejects_every_other_form(self, bad):
        """The source has three date formats and `01.02.2019` means two
        different dates among them. An API that guesses is silently wrong."""
        with pytest.raises(DateStandardError):
            parse_api_date(bad)

    def test_naive_datetime_is_rejected(self):
        """Assuming the zone of a timestamp is how audit trails drift."""
        with pytest.raises(DateStandardError, match="timezone-aware"):
            format_api_datetime(datetime(2026, 12, 4, 9, 15))

    def test_aware_datetime_keeps_its_offset(self):
        ist = timezone(timedelta(hours=5, minutes=30))
        out = format_api_datetime(datetime(2026, 12, 4, 9, 15, tzinfo=ist))
        assert out.startswith("2026-12-04T09:15:00")
        assert out.endswith("+05:30")


class TestFiscalStandard:
    def test_special_periods_are_13_to_16(self):
        assert {13, 14, 15, 16} == SPECIAL_PERIODS
        assert all(is_special_period(p) for p in (13, 14, 15, 16))
        assert not is_special_period(12)

    @pytest.mark.parametrize("p", [1, 6, 12, 13, 16])
    def test_valid_periods_accepted(self, p):
        assert validate_period(p) == p

    @pytest.mark.parametrize("p", [0, 17, -1, 100, True, 1.5, "6", None])
    def test_invalid_periods_rejected(self, p):
        with pytest.raises(DateStandardError):
            validate_period(p)

    def test_composite_key_matches_the_generated_column(self):
        assert fiscal_period_key(2019, 6) == 201906
        assert fiscal_period_key(2009, 7) == 200907    # measured minimum
        assert fiscal_period_key(2024, 6) == 202406    # measured maximum

    def test_composite_key_orders_correctly_across_a_year_boundary(self):
        """The whole reason this key exists: 2018/10 must sort before
        2019/03, which independent year/period BETWEEN cannot express."""
        oct_2018 = fiscal_period_key(2018, 10)
        mar_2019 = fiscal_period_key(2019, 3)
        assert oct_2018 < mar_2019
        # the FY2019 split window, from the measured KE5Z data
        assert oct_2018 == 201810
        assert mar_2019 == 201903

    def test_composite_key_rejects_an_implausible_year(self):
        """The real data contained 1010-06-17."""
        with pytest.raises(DateStandardError, match="implausible"):
            fiscal_period_key(1010, 6)

    def test_dq_flag_vocabulary_is_shared(self):
        """These exact values are in the loaded data; the vocabulary must not
        be re-invented per dataset."""
        assert "sap_internal_iso" in DQ_FLAG_VALUES
        assert "implausible_year" in DQ_FLAG_VALUES

    def test_parse_failure_classification(self):
        assert classify_parse_failure(None) == "unparsable"
        assert classify_parse_failure(1010) == "implausible_year"
        assert classify_parse_failure(2019) == "clean"


# ==========================================================================
# CURRENCY
# ==========================================================================

class TestCurrencyStandard:
    MEASURED = ["INR", "EUR", "USD", "CNY", "JPY", "LKR", "GBP",
                "CHF", "SGD", "BRL", "DKK", "AED", "MVR", "HKD"]

    @pytest.mark.parametrize("code", MEASURED)
    def test_every_measured_code_is_accepted(self, code):
        """All 14 ISO codes actually present in FBL1N_6400."""
        assert is_iso4217(code)
        assert normalise_currency_code(code) == code

    @pytest.mark.parametrize("code", MEASURED)
    def test_space_padded_codes_are_trimmed(self, code):
        """SAP stores these space-padded. "INR  " != "INR" would split one
        currency into two groups in every aggregate."""
        assert normalise_currency_code(f"{code}  ") == code

    def test_rmb_is_refused_without_explicit_approval(self):
        """RMB is not ISO 4217. Normalising it changes reported groupings,
        so it is gated on owner approval rather than applied silently."""
        assert "RMB" not in ISO4217_CODES
        assert NON_ISO_ALIASES["RMB"] == "CNY"
        with pytest.raises(CurrencyStandardError) as exc:
            normalise_currency_code("RMB")
        assert "CNY" in str(exc.value)
        assert "approval" in str(exc.value)

    def test_rmb_converts_only_when_opted_in(self):
        assert normalise_currency_code("RMB", apply_aliases=True) == "CNY"

    def test_an_unknown_code_is_refused_not_passed_through(self):
        with pytest.raises(CurrencyStandardError, match="unrecognised"):
            normalise_currency_code("XYZ")

    @pytest.mark.parametrize("bad", ["", "   ", None, 123])
    def test_missing_currency_is_refused(self, bad):
        with pytest.raises(CurrencyStandardError):
            normalise_currency_code(bad)


class TestAmountStandard:
    def test_float_is_refused(self):
        """0.1 is not 0.1 in binary floating point, and the error compounds
        across 88 million rows."""
        with pytest.raises(CurrencyStandardError, match="never be float"):
            to_amount(0.1)

    def test_decimal_and_string_and_int_accepted(self):
        assert to_amount(Decimal("-1091062891.25")) == Decimal("-1091062891.25")
        assert to_amount("-1091062891.25") == Decimal("-1091062891.25")
        assert to_amount(1500) == Decimal("1500.00")

    def test_amounts_quantise_to_two_decimals(self):
        assert AMOUNT_SCALE == 2
        assert to_amount("1.005") == Decimal("1.01")   # half-up
        assert to_amount("1.004") == Decimal("1.00")

    def test_api_amount_is_a_string(self):
        """A JSON number is a double in most clients and would silently lose
        precision on financial data."""
        out = format_amount(Decimal("-1091062891.25"))
        assert isinstance(out, str)
        assert out == "-1091062891.25"

    def test_the_reconciled_benchmark_total_round_trips_exactly(self):
        """sap_bench's verified total. If this ever changes, the standard
        has broken something load-bearing."""
        assert format_amount("-1091062891.25") == "-1091062891.25"

    def test_trailing_minus_is_normalised(self):
        """81% of FBL1N_1885 rows use `1500-`. Parsed naively this becomes
        positive, flipping the sign of a financial figure (R-09)."""
        assert normalise_trailing_minus("1500-") == "-1500"
        assert to_amount(normalise_trailing_minus("1500-")) == Decimal("-1500.00")
        assert normalise_trailing_minus("1500") == "1500"


class TestCurrencyTotals:
    def test_a_total_carries_its_currency(self):
        t = CurrencyTotal("INR", 1_392_252, Decimal("-1091062891.25"))
        assert t.to_api() == {
            "currency": "INR",
            "row_count": 1_392_252,
            "total_amount": "-1091062891.25",
        }

    def test_a_total_without_a_valid_currency_is_refused(self):
        with pytest.raises(CurrencyStandardError):
            CurrencyTotal("RMB", 1, Decimal("1.00"))

    def test_mixed_currencies_are_never_collapsed_to_one_figure(self):
        """The defect this type exists to prevent: adding USD to INR."""
        totals = [
            CurrencyTotal("INR", 1_336_387, Decimal("-1000000.00")),
            CurrencyTotal("USD", 17_769, Decimal("50000.00")),
        ]
        with pytest.raises(CurrencyStandardError) as exc:
            assert_single_currency(totals)
        assert "not meaningful" in str(exc.value)
        assert "INR" in str(exc.value) and "USD" in str(exc.value)

    def test_a_single_currency_passes_through(self):
        only = CurrencyTotal("INR", 10, Decimal("5.00"))
        assert assert_single_currency([only]) is only


# ==========================================================================
# DATABASE NAMING
# ==========================================================================

class TestNamingStandard:
    @pytest.mark.parametrize(
        "col", ["bukrs", "budat", "company_code", "posting_date",
                "fiscal_period_key", "created_at", "amt_lc2", "curr_lc2"],
    )
    def test_good_column_names_pass(self, col):
        assert is_valid_column_name(col), explain_column(col)

    @pytest.mark.parametrize(
        "col", ["lifnr_p028", "lifnr_p084", "usnam_p024", "usnam_p037",
                "clr_status_p029", "clr_status_p100"],
    )
    def test_the_real_positional_suffixes_are_rejected(self, col):
        """These exist in the Phase 0 benchmark table. The suffix is the
        source CSV column number (R-11) and would surface verbatim in API
        responses and Excel headers."""
        assert not is_valid_column_name(col)
        assert "positional suffix" in explain_column(col)

    @pytest.mark.parametrize(
        "col", ["CompanyCode", "company-code", "Company_Code", "1col",
                "tmp", "temp", "dummy", "col__x", ""],
    )
    def test_bad_column_names_rejected(self, col):
        assert not is_valid_column_name(col)
        assert explain_column(col)

    def test_identifier_length_limit_is_postgres_63(self):
        assert is_valid_column_name("a" * 63)
        assert not is_valid_column_name("a" * 64)

    def test_table_names_are_snake_case(self):
        assert is_valid_table_name("fi_line_item")
        assert not is_valid_table_name("FiLineItem")
        assert not is_valid_table_name("fi-line-item")

    def test_violations_are_reported_with_location_and_reason(self):
        rows = [
            ("financial_accounting", "fi_line_item", "bukrs"),
            ("financial_accounting", "fi_line_item", "lifnr_p028"),
        ]
        found = naming_violations(rows)
        assert len(found) == 1
        v = found[0]
        assert (v.schema, v.table, v.column) == ("financial_accounting", "fi_line_item", "lifnr_p028")
        assert "positional" in v.detail
        assert "financial_accounting.fi_line_item.lifnr_p028" in str(v)

    def test_plural_table_names_are_flagged(self):
        found = naming_violations([("financial_accounting", "fi_line_items", "bukrs")])
        assert any(v.rule == "TABLE_PLURAL" for v in found)

    def test_sap_bench_tables_are_exempt_and_documented(self):
        """sap_bench is frozen benchmark evidence (1,392,252 rows, sum
        -1,091,062,891.25). Migrating it would invalidate every measured
        figure, so its known defects are exempt rather than hidden."""
        assert "fi_line_item_flat" in EXEMPT_TABLES
        rows = [("public", "fi_line_item_flat", "lifnr_p028")]
        assert naming_violations(rows) == []

    def test_exemption_does_not_leak_to_production_tables(self):
        rows = [("financial_accounting", "fi_line_item", "lifnr_p028")]
        assert len(naming_violations(rows)) == 1

    def test_missing_created_at_is_flagged(self):
        cols = {("financial_accounting", "fi_line_item"): {"bukrs", "budat"}}
        found = missing_audit_columns(cols)
        assert len(found) == 1
        assert found[0].rule == "MISSING_AUDIT_COLUMN"
        assert "created_at" in found[0].detail

    def test_present_created_at_passes(self):
        cols = {("financial_accounting", "fi_line_item"): {"bukrs", "created_at"}}
        assert missing_audit_columns(cols) == []


# ==========================================================================
# PAGINATION
# ==========================================================================

class TestPaginationStandard:
    def test_defaults(self):
        assert validate_page_size(None) == DEFAULT_PAGE_SIZE == 100
        assert MAX_PAGE_SIZE == 1000

    @pytest.mark.parametrize("n", [1, 100, 1000])
    def test_valid_sizes(self, n):
        assert validate_page_size(n) == n

    @pytest.mark.parametrize("n", [0, -1, 1001, 5000, True, 10.5, "100"])
    def test_invalid_sizes_are_rejected_not_clamped(self, n):
        """Silently clamping 5000 to 1000 means the caller believes it
        received everything."""
        with pytest.raises(PaginationStandardError):
            validate_page_size(n)

    def test_a_partial_sort_order_is_refused(self):
        """Keyset pagination skips or repeats rows that tie on the sort key,
        and nothing in the output reveals it."""
        with pytest.raises(PaginationStandardError, match="total ordering"):
            validate_sort_is_total(
                ["budat"], ["bukrs", "gjahr", "belnr", "buzei"]
            )

    def test_a_total_sort_order_passes(self):
        validate_sort_is_total(
            ["budat", "bukrs", "gjahr", "belnr", "buzei"],
            ["bukrs", "gjahr", "belnr", "buzei"],
        )

    def test_an_empty_sort_is_refused(self):
        with pytest.raises(PaginationStandardError):
            validate_sort_is_total([], ["belnr"])

    def test_has_more_is_explicit_not_inferred(self):
        """Inferring "more pages" from a full page is wrong exactly once per
        query - on the final page - and that is the case users notice."""
        meta = pagination_meta(page_size=100, next_cursor=None, has_more=False)
        assert meta == {
            "page_size": 100, "next_cursor": None, "has_more": False,
        }
