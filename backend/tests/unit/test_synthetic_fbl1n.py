"""The synthetic fixture must be identifiable, deterministic, and correct.

"Correct" here does not mean realistic. It means the fixture obeys the
rules the application enforces, so a test that passes against the fixture
is evidence about the application rather than about the fixture.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.db.migration_safety import PROTECTED_DATABASES
from app.synthetic.fbl1n import (
    COLUMNS,
    COMPANY_CURRENCY,
    PILOT_COMPANY_CODE,
    SYNTHETIC_SOURCE_SYSTEM,
    fiscal_year_period_for,
    generate,
)
from app.synthetic.load import (
    ProtectedDatabaseError,
    assert_disposable,
    insert_statement,
)

ROWS = generate(count=400)


class TestSyntheticDataIsSelfIdentifying:
    """'Clearly distinguish synthetic development records from real data.'"""

    def test_every_row_carries_the_synthetic_source_system(self) -> None:
        assert all(r.source_system == SYNTHETIC_SOURCE_SYSTEM for r in ROWS)

    def test_the_marker_is_in_the_data_not_only_the_table_name(self) -> None:
        """A row pasted into a spreadsheet must still be identifiable."""
        assert "SYNTH" in SYNTHETIC_SOURCE_SYSTEM

    def test_no_row_reproduces_the_protected_benchmark_total(self) -> None:
        """-1,091,062,891.25 is the sap_bench reconciliation reference.

        A synthetic fixture that reproduced it could be mistaken for the
        real archive in a screenshot or a failing assertion.
        """
        protected_total = Decimal("-1091062891.25")
        total = sum(
            (r.amount_company_currency for r in ROWS), Decimal(0)
        )
        assert total != protected_total


class TestDeterminism:
    def test_the_same_seed_yields_identical_rows(self) -> None:
        a = generate(count=50, seed=7)
        b = generate(count=50, seed=7)
        assert [r.as_tuple() for r in a] == [r.as_tuple() for r in b]

    def test_a_different_seed_yields_different_rows(self) -> None:
        a = generate(count=50, seed=7)
        b = generate(count=50, seed=8)
        assert [r.as_tuple() for r in a] != [r.as_tuple() for r in b]

    def test_generation_does_not_disturb_the_global_random_stream(self) -> None:
        import random

        random.seed(99)
        before = [random.random() for _ in range(3)]
        random.seed(99)
        generate(count=20, seed=1)
        after = [random.random() for _ in range(3)]
        assert before == after


class TestFiscalCalendarMatchesTheVerifiedVariant:
    @pytest.mark.parametrize(
        ("posting", "expected"),
        [
            (date(2015, 1, 15), (2015, 1)),
            (date(2016, 12, 31), (2016, 12)),
            # FY2017 is a nine-month stub: Jan-Sep 2017.
            (date(2017, 1, 10), (2017, 1)),
            (date(2017, 9, 30), (2017, 9)),
            # The variant changes on 2017-10-01.
            (date(2017, 10, 1), (2018, 1)),
            (date(2017, 12, 31), (2018, 3)),
            (date(2018, 1, 1), (2018, 4)),
            (date(2018, 9, 30), (2018, 12)),
            (date(2018, 10, 1), (2019, 1)),
        ],
    )
    def test_boundary_dates(
        self, posting: date, expected: tuple[int, int]
    ) -> None:
        assert fiscal_year_period_for(posting, PILOT_COMPANY_CODE) == expected

    def test_fy2017_never_has_a_period_above_nine(self) -> None:
        """The stub is the single most misread fact in this archive."""
        periods = {r.fiscal_period for r in ROWS if r.fiscal_year == 2017}
        assert periods
        assert max(periods) <= 9

    def test_an_unverified_company_is_refused_not_guessed(self) -> None:
        with pytest.raises(ValueError, match="not verified"):
            fiscal_year_period_for(date(2020, 1, 1), "1885")

    def test_every_generated_period_is_in_range(self) -> None:
        assert all(1 <= r.fiscal_period <= 12 for r in ROWS)


class TestAmountsAndCurrencies:
    def test_amounts_have_exactly_two_decimal_places(self) -> None:
        """numeric(23,2) is the application-wide amount standard."""
        for r in ROWS:
            assert -r.amount_company_currency.as_tuple().exponent <= 2
            assert -r.amount_transaction_currency.as_tuple().exponent <= 2

    def test_amounts_are_decimal_never_float(self) -> None:
        for r in ROWS:
            assert isinstance(r.amount_company_currency, Decimal)
            assert isinstance(r.amount_transaction_currency, Decimal)

    def test_company_currency_is_single_valued(self) -> None:
        """A single company-currency aggregate is only valid because of this."""
        assert {r.company_currency_code for r in ROWS} == {COMPANY_CURRENCY}

    def test_more_than_one_transaction_currency_is_present(self) -> None:
        """Forces per-currency totals to be exercised, never one blended sum."""
        assert len({r.transaction_currency_code for r in ROWS}) > 1

    def test_rmb_is_never_emitted(self) -> None:
        """Q19: CNY is the standardised reporting code; RMB is not ISO 4217."""
        assert all(r.transaction_currency_code != "RMB" for r in ROWS)

    def test_currency_codes_are_three_upper_case_letters(self) -> None:
        for r in ROWS:
            assert len(r.transaction_currency_code) == 3
            assert r.transaction_currency_code.isupper()


class TestBusinessInvariants:
    def test_clearing_status_and_document_agree(self) -> None:
        """Measured in FBL1N_1885 over 11,688 rows with zero exceptions:
        'E' always has a clearing document, 'U' never does."""
        for r in ROWS:
            if r.clearing_status == "E":
                assert r.clearing_document_number is not None
                assert r.clearing_date is not None
            else:
                assert r.clearing_status == "U"
                assert r.clearing_document_number is None
                assert r.clearing_date is None

    def test_document_date_never_follows_posting_date(self) -> None:
        assert all(r.document_date <= r.posting_date for r in ROWS)

    def test_clearing_date_never_precedes_posting_date(self) -> None:
        for r in ROWS:
            if r.clearing_date is not None:
                assert r.clearing_date >= r.posting_date

    def test_the_primary_key_is_unique(self) -> None:
        keys = {
            (r.company_code, r.accounting_document_number,
             r.fiscal_year, r.line_item_number)
            for r in ROWS
        }
        assert len(keys) == len(ROWS)

    def test_no_vendor_column_exists(self) -> None:
        """Q20: FBL1N@6400 must expose no vendor column."""
        assert not any("vendor" in c for c in COLUMNS)
        assert not any("lifnr" in c.lower() for c in COLUMNS)


class TestColumnNamesAreEnglishBusinessNames:
    def test_no_sap_technical_name_among_the_columns(self) -> None:
        from app.columns.validation import SAP_TECHNICAL_FIELD_NAMES

        for c in COLUMNS:
            assert c.lower() not in SAP_TECHNICAL_FIELD_NAMES, c

    def test_column_tuple_matches_row_arity(self) -> None:
        """A mismatch here would misalign every INSERT silently."""
        assert len(COLUMNS) == len(ROWS[0].as_tuple())

    def test_insert_statement_binds_every_value(self) -> None:
        stmt = insert_statement()
        assert stmt.count("%s") == len(COLUMNS)
        # No value interpolation: the statement must carry placeholders only.
        assert "'" not in stmt


class TestProtectedDatabasesAreRefused:
    @pytest.mark.parametrize("db", sorted(PROTECTED_DATABASES))
    def test_a_protected_database_is_refused(self, db: str) -> None:
        with pytest.raises(ProtectedDatabaseError, match="refusing"):
            assert_disposable(db)

    def test_sap_bench_is_among_the_protected_databases(self) -> None:
        """If this ever fails, the guard above protects nothing."""
        assert "sap_bench" in PROTECTED_DATABASES

    def test_a_disposable_database_is_allowed(self) -> None:
        assert_disposable("sap_provision_test")


class TestGeneratorInputValidation:
    def test_zero_rows_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least 1"):
            generate(count=0)

    def test_an_inverted_date_window_is_refused(self) -> None:
        with pytest.raises(ValueError, match="before"):
            generate(count=5, start=date(2020, 1, 1), end=date(2019, 1, 1))

    def test_the_window_straddles_the_variant_change(self) -> None:
        """Both fiscal variants must appear, or a calendar bug hides."""
        years = {r.fiscal_year for r in ROWS}
        assert any(y <= 2017 for y in years)
        assert any(y >= 2018 for y in years)
