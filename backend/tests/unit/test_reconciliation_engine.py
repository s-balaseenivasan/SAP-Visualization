"""Phase D3: the reconciliation engine.

The central property under test is NOT that reconciliation succeeds. It
is that a reconciliation cannot succeed for the wrong reason: no
copying an expectation into a result, no summing across currencies, no
rounding a difference away, no treating an unparseable amount as zero.
Each of those produces a confident wrong total, which this project
treats as worse than a visible failure.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.reconciliation.engine import (
    AmountTotals,
    CountIdentity,
    DatabaseTotals,
    FailureEvidence,
    ReconciliationOutcome,
    reconcile,
)
from app.reconciliation.spec import ReconciliationError

#: The protected reference. sum(dmshb) over 1,392,252 FBL1N@6400 rows.
REFERENCE_TOTAL = Decimal("-1091062891.25")
REFERENCE_RECORDS = 1_392_252


def totals(
    *,
    by_currency: dict[str, Decimal] | None = None,
    unparseable: int = 0,
    column: str = "amount_local_currency",
) -> AmountTotals:
    return AmountTotals(
        amount_business_column=column,
        by_currency=by_currency
        if by_currency is not None
        else {"INR": REFERENCE_TOTAL},
        unparseable_count=unparseable,
    )


def db(
    *,
    records: int = REFERENCE_RECORDS,
    amounts: AmountTotals | None = None,
) -> DatabaseTotals:
    return DatabaseTotals(
        record_count=records,
        amounts=amounts if amounts is not None else totals(),
        scope={"table": "fbl1n_line_item"},
    )


def counts(
    *,
    source: int = REFERENCE_RECORDS,
    clean: int = REFERENCE_RECORDS,
    quarantined: int = 0,
    rejected: int = 0,
    malformed: int = 0,
    excluded: int = 0,
    prevented: int = 0,
) -> CountIdentity:
    return CountIdentity(
        source_records=source,
        accepted_clean=clean,
        accepted_with_field_quarantine=quarantined,
        rejected_row_level=rejected,
        malformed_records=malformed,
        excluded_by_selection=excluded,
        prevented_replays=prevented,
    )


class TestTheCountingIdentity:
    def test_a_balanced_identity_balances(self) -> None:
        c = counts(source=100, clean=90, quarantined=5, rejected=5)
        assert c.balances
        assert c.shortfall == 0
        assert c.accepted == 95
        assert c.expected_loaded == 95

    def test_a_shortfall_is_detected_not_absorbed(self) -> None:
        c = counts(source=100, clean=90, quarantined=0, rejected=0)
        assert not c.balances
        assert c.shortfall == 10

    def test_malformed_records_count_toward_the_source_population(
        self,
    ) -> None:
        c = counts(source=100, clean=95, malformed=5)
        assert c.balances

    def test_selection_exclusions_sit_outside_the_identity(self) -> None:
        """A superseded file was never part of this import's source
        population; adding it would make a correct import look short."""
        c = counts(source=100, clean=100, excluded=5_000)
        assert c.balances

    def test_prevented_replays_do_not_inflate_the_source_count(
        self,
    ) -> None:
        c = counts(source=100, clean=100, prevented=3)
        assert c.balances
        assert c.source_records == 100

    def test_negative_counters_are_refused(self) -> None:
        with pytest.raises(ReconciliationError, match="negative"):
            counts(clean=-1)

    def test_the_equation_states_its_numbers(self) -> None:
        text = counts(
            source=100, clean=90, quarantined=5, rejected=5
        ).equation()
        assert "100 source records" in text
        assert "90 accepted clean" in text
        assert "5 accepted with field quarantine" in text

    def test_the_equation_names_a_shortfall_explicitly(self) -> None:
        assert "SHORTFALL" in counts(source=100, clean=90).equation()


class TestAmountTotalsRefuseMisleadingFigures:
    def test_a_float_total_is_refused(self) -> None:
        with pytest.raises(ReconciliationError, match="not exactly"):
            AmountTotals(
                amount_business_column="x",
                by_currency={"INR": 1.5},  # type: ignore[dict-item]
            )

    def test_an_unnamed_amount_column_is_refused(self) -> None:
        with pytest.raises(ReconciliationError, match="unnamed total"):
            AmountTotals(amount_business_column="", by_currency={})

    def test_a_single_currency_aggregate_is_allowed(self) -> None:
        """Measured: dmshb has one local currency (INR), so a single
        aggregate IS valid for it."""
        assert totals().aggregate_or_refuse() == REFERENCE_TOTAL

    def test_a_mixed_currency_aggregate_is_refused(self) -> None:
        """Measured: wrshb spans 15 document currencies."""
        mixed = totals(
            by_currency={
                "INR": Decimal("-5.00"),
                "USD": Decimal("3.00"),
            }
        )
        with pytest.raises(
            ReconciliationError, match="not a financial figure"
        ):
            mixed.aggregate_or_refuse()

    def test_a_zero_currency_does_not_make_a_total_mixed(self) -> None:
        t = totals(
            by_currency={
                "INR": REFERENCE_TOTAL,
                "USD": Decimal("0"),
            }
        )
        assert t.aggregate_or_refuse() == REFERENCE_TOTAL

    def test_an_empty_total_aggregates_to_zero(self) -> None:
        assert (
            totals(by_currency={}).aggregate_or_refuse() == Decimal("0")
        )

    def test_rmb_is_looked_up_under_its_iso_reporting_code(self) -> None:
        """Q19: RMB reports as CNY, no conversion."""
        t = totals(by_currency={"CNY": Decimal("100.00")})
        assert t.total_for("RMB") == Decimal("100.00")
        assert t.total_for("CNY") == Decimal("100.00")

    def test_negative_unparseable_count_is_refused(self) -> None:
        with pytest.raises(ReconciliationError, match="negative"):
            totals(unparseable=-1)


class TestDatabaseTotalsCannotBeParserSourced:
    """§10: *"Measure database totals independently."*"""

    def test_a_parser_sourced_total_is_refused(self) -> None:
        with pytest.raises(
            ReconciliationError, match="measured from the database"
        ):
            DatabaseTotals(
                record_count=1,
                amounts=totals(),
                scope={},
                measured_by="parser",
            )

    def test_a_negative_record_count_is_refused(self) -> None:
        with pytest.raises(ReconciliationError, match="negative"):
            DatabaseTotals(
                record_count=-1, amounts=totals(), scope={}
            )

    def test_the_default_is_database_measured(self) -> None:
        assert db().measured_by == "database"


class TestReconcileVerdicts:
    def test_the_protected_reference_reconciles(self) -> None:
        report = reconcile(
            counts=counts(),
            database=db(),
            expected_amounts={"INR": REFERENCE_TOTAL},
        )
        assert report.outcome is ReconciliationOutcome.RECONCILED
        assert report.reconciled
        assert report.may_publish
        assert report.count_difference == 0
        assert report.amount_differences["INR"] == Decimal("0")
        assert report.evidence is None

    def test_a_count_difference_is_reported(self) -> None:
        report = reconcile(
            counts=counts(),
            database=db(records=REFERENCE_RECORDS - 1),
            expected_amounts={"INR": REFERENCE_TOTAL},
        )
        assert report.outcome is ReconciliationOutcome.COUNT_DIFFERENCE
        assert report.count_difference == -1
        assert not report.may_publish
        assert report.evidence is not None
        assert report.evidence.missing_record_count == 1

    def test_an_amount_difference_of_one_cent_is_reported(self) -> None:
        """No tolerance. A cent is a difference."""
        off_by_a_cent = totals(
            by_currency={"INR": REFERENCE_TOTAL + Decimal("0.01")}
        )
        report = reconcile(
            counts=counts(),
            database=db(amounts=off_by_a_cent),
            expected_amounts={"INR": REFERENCE_TOTAL},
        )
        assert report.outcome is ReconciliationOutcome.AMOUNT_DIFFERENCE
        assert report.amount_differences["INR"] == Decimal("0.01")
        assert not report.may_publish

    def test_both_differences_give_the_combined_outcome(self) -> None:
        report = reconcile(
            counts=counts(),
            database=db(
                records=1,
                amounts=totals(by_currency={"INR": Decimal("1.00")}),
            ),
            expected_amounts={"INR": REFERENCE_TOTAL},
        )
        assert (
            report.outcome
            is ReconciliationOutcome.COUNT_AND_AMOUNT_DIFFERENCE
        )

    def test_no_expectation_gives_not_measured_not_a_pass(self) -> None:
        """The absence of a measurement must not render as success."""
        report = reconcile(counts=counts(), database=db())
        assert report.outcome is ReconciliationOutcome.NOT_MEASURED
        assert not report.reconciled
        assert not report.may_publish

    def test_an_unparseable_amount_is_not_treated_as_zero(self) -> None:
        """§10. The counts balance and the total matches, yet rows carry
        no parseable amount - so the total is not trustworthy."""
        report = reconcile(
            counts=counts(),
            database=db(amounts=totals(unparseable=7)),
            expected_amounts={"INR": REFERENCE_TOTAL},
        )
        assert report.outcome is ReconciliationOutcome.AMOUNT_DIFFERENCE
        assert report.evidence is not None
        assert "not counted as zero" in report.evidence.summary

    def test_an_unbalanced_identity_fails_even_when_the_db_agrees(
        self,
    ) -> None:
        """The DB holding exactly `accepted` rows is not enough if the
        source population does not add up: records vanished earlier."""
        c = counts(source=100, clean=90, quarantined=0, rejected=0)
        report = reconcile(
            counts=c,
            database=db(
                records=90,
                amounts=totals(by_currency={"INR": Decimal("1.00")}),
            ),
            expected_amounts={"INR": Decimal("1.00")},
        )
        assert report.outcome is ReconciliationOutcome.COUNT_DIFFERENCE
        assert report.evidence is not None
        assert "unaccounted for" in report.evidence.summary

    def test_a_currency_present_only_in_the_database_is_flagged(
        self,
    ) -> None:
        report = reconcile(
            counts=counts(),
            database=db(
                amounts=totals(
                    by_currency={
                        "INR": REFERENCE_TOTAL,
                        "USD": Decimal("5.00"),
                    }
                )
            ),
            expected_amounts={"INR": REFERENCE_TOTAL},
        )
        assert report.outcome is ReconciliationOutcome.AMOUNT_DIFFERENCE
        assert report.amount_differences["USD"] == Decimal("5.00")

    def test_a_currency_expected_but_absent_is_flagged(self) -> None:
        report = reconcile(
            counts=counts(),
            database=db(),
            expected_amounts={
                "INR": REFERENCE_TOTAL,
                "USD": Decimal("5.00"),
            },
        )
        assert report.amount_differences["USD"] == Decimal("-5.00")
        assert report.outcome is ReconciliationOutcome.AMOUNT_DIFFERENCE

    def test_extra_database_rows_are_reported_as_duplicates(
        self,
    ) -> None:
        report = reconcile(
            counts=counts(),
            database=db(records=REFERENCE_RECORDS + 3),
            expected_amounts={"INR": REFERENCE_TOTAL},
        )
        assert report.evidence is not None
        assert report.evidence.duplicate_record_count == 3
        assert report.evidence.missing_record_count == 0


class TestTheReportIsSelfExplaining:
    def test_a_failure_description_names_the_difference(self) -> None:
        report = reconcile(
            counts=counts(),
            database=db(records=5),
            expected_amounts={"INR": REFERENCE_TOTAL},
        )
        text = report.describe()
        assert "COUNT_DIFFERENCE" in text
        assert "DIFFERENCE" in text

    def test_a_success_description_states_the_equation(self) -> None:
        text = reconcile(
            counts=counts(),
            database=db(),
            expected_amounts={"INR": REFERENCE_TOTAL},
        ).describe()
        assert "1,392,252 source records" in text
        assert "RECONCILED" in text

    def test_unparseable_rows_appear_in_the_description(self) -> None:
        text = reconcile(
            counts=counts(),
            database=db(amounts=totals(unparseable=4)),
            expected_amounts={"INR": REFERENCE_TOTAL},
        ).describe()
        assert "NOT counted as zero" in text


class TestFailureEvidence:
    def test_a_summary_is_required(self) -> None:
        with pytest.raises(ReconciliationError, match="requires a summary"):
            FailureEvidence(summary="  ")

    def test_evidence_carries_the_section_11_fields(self) -> None:
        ev = FailureEvidence(
            summary="2 records missing",
            source_files=("a.csv",),
            extraction_runs=("RUN_1",),
            source_record_ranges=((1, 100),),
            rejected_record_numbers=(7,),
            invalid_financial_fields=("amount_local_currency",),
            currency_groups=("INR",),
            missing_record_count=2,
            unexpected_company_codes=("1885",),
            unexpected_coverage=("FY2025",),
        )
        assert ev.source_files == ("a.csv",)
        assert ev.unexpected_company_codes == ("1885",)


class TestThereIsNoForcePublishPath:
    def test_may_publish_follows_only_from_reconciled(self) -> None:
        for outcome in ReconciliationOutcome:
            report = reconcile(
                counts=counts(),
                database=db(),
                expected_amounts=(
                    {"INR": REFERENCE_TOTAL}
                    if outcome is not ReconciliationOutcome.NOT_MEASURED
                    else None
                ),
            )
            if report.outcome is ReconciliationOutcome.RECONCILED:
                assert report.may_publish
            else:
                assert not report.may_publish

    def test_the_engine_exposes_no_override_parameter(self) -> None:
        import inspect

        params = set(inspect.signature(reconcile).parameters)
        for forbidden in ("force", "override", "tolerance", "ignore"):
            assert forbidden not in params
