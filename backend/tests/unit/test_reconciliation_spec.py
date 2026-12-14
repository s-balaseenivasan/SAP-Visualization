"""Regression tests for the wrong-amount-field reconciliation defect.

A verification of the protected benchmark summed `wrshb` and compared the
result to a figure that is a `dmshb` total. Measured on sap_bench:

    sum(wrshb)   =  19,346,592,115.61
    sum(dmshb)   =  -1,091,062,891.25   <- the protected reference
    sum(amt_lc2) =       5,328,475.62

These are different financial meanings. The tests below make the
substitution impossible to perform silently.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.reconciliation.spec import (
    BENCH_AMOUNT_FIELDS,
    FBL1N_6400_BENCHMARK,
    ReconciliationError,
    ReconciliationSpec,
    assert_amount_field_matches,
    currency_wise_totals_required,
)


class TestProtectedBenchmarkReference:
    def test_the_reference_names_dmshb_not_wrshb(self):
        assert FBL1N_6400_BENCHMARK.amount_field == "dmshb"
        assert FBL1N_6400_BENCHMARK.amount_field != "wrshb"

    def test_the_exact_protected_figures(self):
        spec = FBL1N_6400_BENCHMARK
        assert spec.expected_record_count == 1_392_252
        assert spec.expected_total == Decimal("-1091062891.25")
        assert spec.company_code == "6400"
        assert spec.dataset_id == "FBL1N_6400"

    def test_the_reference_names_its_currency_basis(self):
        assert FBL1N_6400_BENCHMARK.currency_field == "hwaer"
        assert (
            BENCH_AMOUNT_FIELDS[FBL1N_6400_BENCHMARK.amount_field]
            == FBL1N_6400_BENCHMARK.currency_field
        )

    def test_the_reference_carries_measurement_evidence(self):
        assert "1392252" in FBL1N_6400_BENCHMARK.evidence
        assert "-1091062891.25" in FBL1N_6400_BENCHMARK.evidence

    def test_record_identity_uses_company_code_not_plant(self):
        """Company code != plant code. Measured: KE5Z FY2019 is 100%
        company 6400 but spans 51 distinct plants, with 2.83 M rows having
        a blank plant - filtering by plant would drop ~90% of valid data."""
        ident = FBL1N_6400_BENCHMARK.record_identity
        assert "bukrs" in ident
        assert "werks" not in ident

    def test_describe_states_the_amount_field_and_basis(self):
        text = FBL1N_6400_BENCHMARK.describe()
        assert "dmshb" in text
        assert "hwaer" in text
        assert "1,392,252" in text


class TestWrongAmountFieldIsRefused:
    def test_running_against_wrshb_raises(self):
        with pytest.raises(ReconciliationError, match="different financial meanings"):
            assert_amount_field_matches(FBL1N_6400_BENCHMARK, "wrshb")

    def test_running_against_amt_lc2_raises(self):
        with pytest.raises(ReconciliationError):
            assert_amount_field_matches(FBL1N_6400_BENCHMARK, "amt_lc2")

    def test_the_refusal_names_both_columns(self):
        with pytest.raises(ReconciliationError) as exc:
            assert_amount_field_matches(FBL1N_6400_BENCHMARK, "wrshb")
        msg = str(exc.value)
        assert "dmshb" in msg
        assert "wrshb" in msg

    def test_the_refusal_names_the_mismatched_basis(self):
        """The message must explain WHY, or the next person disables it."""
        with pytest.raises(ReconciliationError) as exc:
            assert_amount_field_matches(FBL1N_6400_BENCHMARK, "wrshb")
        assert "waers" in str(exc.value)

    def test_the_correct_field_passes(self):
        # Returns None; the assertion that matters is that it does NOT raise.
        assert assert_amount_field_matches(
            FBL1N_6400_BENCHMARK, "dmshb"
        ) is None

    def test_every_bench_amount_field_except_the_reference_is_refused(self):
        for fld in BENCH_AMOUNT_FIELDS:
            if fld == FBL1N_6400_BENCHMARK.amount_field:
                continue
            with pytest.raises(ReconciliationError):
                assert_amount_field_matches(FBL1N_6400_BENCHMARK, fld)


class TestSpecCannotBeStatedAmbiguously:
    def _kwargs(self, **over):
        base: dict[str, object] = {
            "dataset_id": "DS",
            "t_code": "TC",
            "source_system": "SAP_ARCHIVE",
            "company_code": "6400",
            "amount_field": "dmshb",
            "currency_field": "hwaer",
            "expected_record_count": 1,
            "expected_total": Decimal("0.00"),
            "evidence": "measured 2026-12-04",
        }
        base.update(over)
        return base

    def test_amount_field_is_required(self):
        with pytest.raises(ReconciliationError, match="amount_field is required"):
            ReconciliationSpec(**self._kwargs(amount_field=""))

    def test_currency_field_is_required(self):
        with pytest.raises(ReconciliationError, match="currency_field is required"):
            ReconciliationSpec(**self._kwargs(currency_field=""))

    def test_amount_and_currency_must_differ(self):
        with pytest.raises(ReconciliationError, match="must be different"):
            ReconciliationSpec(**self._kwargs(amount_field="x", currency_field="x"))

    def test_company_code_is_required(self):
        with pytest.raises(ReconciliationError, match="company_code is required"):
            ReconciliationSpec(**self._kwargs(company_code=""))

    def test_evidence_is_required(self):
        """An unmeasured figure must never be recorded as a reference."""
        with pytest.raises(ReconciliationError, match="evidence is required"):
            ReconciliationSpec(**self._kwargs(evidence=""))

    def test_negative_record_count_is_refused(self):
        with pytest.raises(ReconciliationError, match="cannot be negative"):
            ReconciliationSpec(**self._kwargs(expected_record_count=-1))

    def test_a_valid_spec_is_frozen(self):
        spec = ReconciliationSpec(**self._kwargs())
        with pytest.raises(Exception):  # noqa: B017 - FrozenInstanceError varies
            spec.amount_field = "wrshb"  # type: ignore[misc]


class TestCurrencyWiseTotals:
    def test_single_currency_needs_no_breakdown(self):
        assert currency_wise_totals_required({"INR": Decimal("10.00")}) is False

    def test_multiple_currencies_require_a_breakdown(self):
        """A single aggregate across currencies is not a meaningful figure;
        FBL1N_6400 carries 15 currency codes."""
        assert currency_wise_totals_required(
            {"INR": Decimal("10.00"), "USD": Decimal("5.00")}
        ) is True

    def test_zero_valued_currencies_do_not_force_a_breakdown(self):
        assert currency_wise_totals_required(
            {"INR": Decimal("10.00"), "USD": Decimal("0.00")}
        ) is False

    def test_rmb_and_cny_count_as_two_codes_before_normalisation(self):
        """Q19 normalises RMB to CNY for reporting while preserving
        source_currency_code, with no monetary conversion. Before that
        normalisation they are two distinct codes."""
        assert currency_wise_totals_required(
            {"RMB": Decimal("1.00"), "CNY": Decimal("2.00")}
        ) is True
