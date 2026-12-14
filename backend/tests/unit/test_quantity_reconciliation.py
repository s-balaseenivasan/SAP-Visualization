"""Tests for `app.reconciliation.quantities`.

Every control is tested in BOTH directions: the thing it permits and the
thing it refuses. A one-directional test on a refusal cannot tell a
working control from an absent one.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.reconciliation.quantities import (
    UNIT_ABSENT,
    DatabaseQuantities,
    QuantityOutcome,
    QuantityReconciliationError,
    QuantityTotals,
    measure_database_quantities,
    reconcile_quantities,
)

#: The real measured ZFI114_6400 figures, 2026-12-07, over all 860,426
#: rows. Used so the tests exercise the actual magnitudes and scale
#: rather than toy numbers.
ZFI114_DC_QTY_TOTAL = Decimal("42500415.082")
ZFI114_ROWS = 860426


class TestQuantityTotalsRefusals:
    def test_a_float_total_is_refused(self):
        with pytest.raises(QuantityReconciliationError, match="not Decimal"):
            QuantityTotals(
                quantity_business_column="delivery_challan_quantity",
                by_unit={"ST": 24770311.644},  # type: ignore[dict-item]
            )

    def test_a_decimal_total_is_accepted(self):
        """The other direction: the guard must not refuse a valid total."""
        t = QuantityTotals(
            quantity_business_column="delivery_challan_quantity",
            by_unit={"ST": Decimal("24770311.644")},
        )
        assert t.total_for("ST") == Decimal("24770311.644")

    def test_an_unnamed_column_is_refused(self):
        with pytest.raises(QuantityReconciliationError, match="required"):
            QuantityTotals(quantity_business_column="", by_unit={})

    def test_a_negative_null_count_is_refused(self):
        with pytest.raises(QuantityReconciliationError, match="negative"):
            QuantityTotals(
                quantity_business_column="goods_issue_quantity",
                by_unit={},
                null_count=-1,
            )


class TestCrossUnitAggregationIsRefused:
    """The defect class that added INR to LKR, in quantity form.

    Measured 2026-12-07: ZFI114 spans 19 units of measure.
    """

    def test_aggregating_across_two_units_is_refused(self):
        t = QuantityTotals(
            quantity_business_column="delivery_challan_quantity",
            by_unit={"ST": Decimal("24770311.644"), "KG": Decimal("7602930.461")},
        )
        with pytest.raises(
            QuantityReconciliationError, match="refusing to aggregate"
        ):
            t.aggregate_or_refuse()

    def test_a_single_unit_aggregates(self):
        """The other direction: one unit is a legitimate single figure."""
        t = QuantityTotals(
            quantity_business_column="delivery_challan_quantity",
            by_unit={"ST": Decimal("24770311.644")},
        )
        assert t.aggregate_or_refuse() == Decimal("24770311.644")

    def test_a_zero_unit_does_not_block_aggregation(self):
        """A unit present but empty is not a second currency.

        Measured: ZFI114's blank-unit rows hold 0 delivery-challan
        quantity but 6,387,326.685 of goods-issue quantity, so a zero
        total for one column coexisting with a real total for another is
        the real data, not a contrived case.
        """
        t = QuantityTotals(
            quantity_business_column="delivery_challan_quantity",
            by_unit={"ST": Decimal("24770311.644"), UNIT_ABSENT: Decimal("0")},
        )
        assert t.aggregate_or_refuse() == Decimal("24770311.644")

    def test_no_populated_unit_aggregates_to_zero(self):
        t = QuantityTotals(
            quantity_business_column="goods_receipt_quantity",
            by_unit={"ST": Decimal("0")},
        )
        assert t.aggregate_or_refuse() == Decimal("0")

    def test_a_unit_is_not_normalised_like_a_currency(self):
        """`total_for` must NOT resolve aliases.

        `AmountTotals.total_for` normalises through
        `normalise_currency_code` so `RMB` reports as `CNY` (Q19). A unit
        must travel no such path: there is no alias table for `ST`, and
        applying one would either fail or silently rewrite the key.
        """
        t = QuantityTotals(
            quantity_business_column="delivery_challan_quantity",
            by_unit={"ST": Decimal("1.5")},
        )
        assert t.total_for("ST") == Decimal("1.5")
        # Not a currency code, not aliased, simply absent.
        assert t.total_for("RMB") == Decimal("0")
        assert t.total_for("st") == Decimal("0")


class TestDatabaseQuantitiesCannotBeFaked:
    def test_a_parser_measurement_is_refused(self):
        """Comparing a parser figure against itself is impossible."""
        with pytest.raises(QuantityReconciliationError, match="measured by"):
            DatabaseQuantities(
                record_count=1,
                quantities={},
                scope={"dataset_version_id": "v1"},
                measured_by="parser",
            )

    def test_an_unscoped_measurement_is_refused(self):
        """A count is meaningless until you say which run it counts."""
        with pytest.raises(QuantityReconciliationError, match="scope is required"):
            DatabaseQuantities(record_count=1, quantities={}, scope={})

    def test_a_scoped_database_measurement_is_accepted(self):
        d = DatabaseQuantities(
            record_count=ZFI114_ROWS,
            quantities={},
            scope={"dataset_version_id": "v1", "import_run_id": "R1"},
        )
        assert d.record_count == ZFI114_ROWS


class TestVerdicts:
    def _db(self, total: Decimal, records: int = ZFI114_ROWS):
        return DatabaseQuantities(
            record_count=records,
            quantities={
                "delivery_challan_quantity": QuantityTotals(
                    quantity_business_column="delivery_challan_quantity",
                    by_unit={"ST": total},
                    rows_by_unit={"ST": records},
                )
            },
            scope={"dataset_version_id": "v1", "import_run_id": "R1"},
        )

    def test_no_expectation_is_not_measured_never_a_pass(self):
        r = reconcile_quantities(database=self._db(ZFI114_DC_QTY_TOTAL))
        assert r.outcome == QuantityOutcome.NOT_MEASURED
        assert r.reconciled is False
        assert r.may_publish is False

    def test_exact_agreement_reconciles(self):
        r = reconcile_quantities(
            database=self._db(ZFI114_DC_QTY_TOTAL),
            expected_records=ZFI114_ROWS,
            expected_quantities={
                "delivery_challan_quantity": {"ST": ZFI114_DC_QTY_TOTAL}
            },
        )
        assert r.outcome == QuantityOutcome.RECONCILED
        assert r.may_publish is True

    def test_one_thousandth_of_a_unit_is_a_difference(self):
        """No tolerance, no rounding - the monetary path's one-cent rule."""
        r = reconcile_quantities(
            database=self._db(ZFI114_DC_QTY_TOTAL - Decimal("0.001")),
            expected_records=ZFI114_ROWS,
            expected_quantities={
                "delivery_challan_quantity": {"ST": ZFI114_DC_QTY_TOTAL}
            },
        )
        assert r.outcome == QuantityOutcome.DIFFERENCE
        assert r.may_publish is False
        assert r.differences["delivery_challan_quantity"]["ST"] == Decimal("0.001")

    def test_a_record_count_difference_alone_fails(self):
        r = reconcile_quantities(
            database=self._db(ZFI114_DC_QTY_TOTAL, records=ZFI114_ROWS - 1),
            expected_records=ZFI114_ROWS,
            expected_quantities={
                "delivery_challan_quantity": {"ST": ZFI114_DC_QTY_TOTAL}
            },
        )
        assert r.outcome == QuantityOutcome.DIFFERENCE
        assert r.count_difference == 1

    def test_an_expectation_for_an_unmeasured_column_is_refused(self):
        """Agreement cannot be reported for something never measured."""
        with pytest.raises(QuantityReconciliationError, match="never measured"):
            reconcile_quantities(
                database=self._db(ZFI114_DC_QTY_TOTAL),
                expected_records=ZFI114_ROWS,
                expected_quantities={
                    "goods_issue_quantity": {"ST": Decimal("1")}
                },
            )

    def test_a_float_expectation_is_refused(self):
        with pytest.raises(QuantityReconciliationError, match="not Decimal"):
            reconcile_quantities(
                database=self._db(ZFI114_DC_QTY_TOTAL),
                expected_records=ZFI114_ROWS,
                expected_quantities={
                    "delivery_challan_quantity": {"ST": 42500415.082}  # type: ignore[dict-item]
                },
            )

    def test_describe_states_the_scope_and_the_difference(self):
        r = reconcile_quantities(
            database=self._db(ZFI114_DC_QTY_TOTAL - Decimal("0.001")),
            expected_records=ZFI114_ROWS,
            expected_quantities={
                "delivery_challan_quantity": {"ST": ZFI114_DC_QTY_TOTAL}
            },
        )
        text = r.describe()
        assert "DIFFERENCE" in text
        assert "import_run_id" in text, "a report must state which run it counts"
        assert "0.001" in text


class TestMeasurementSql:
    """`measure_database_quantities` against a fake cursor.

    The real-database path is covered by the integration suite; this
    pins the SQL shape and the absent-unit sentinel.
    """

    class _Cur:
        def __init__(self, rows):
            self.rows = rows
            self.sql = ""
            self.params = ()

        def execute(self, query, params=()):
            self.sql = query
            self.params = params

        def fetchall(self):
            return self.rows

    def test_it_groups_by_unit_and_never_sums_across_them(self):
        cur = self._Cur(
            [
                ("ST", 700598, Decimal("24770311.644"), 0),
                (UNIT_ABSENT, 130986, Decimal("0"), 0),
            ]
        )
        d = measure_database_quantities(
            cur,
            schema="logistics",
            table="stock_transfer",
            quantity_columns=("delivery_challan_quantity",),
            unit_column="unit_of_measure",
            dataset_version_id="v1",
            import_run_id="R1",
        )
        assert "GROUP BY 1" in cur.sql
        assert cur.params == ("v1", "R1")
        assert d.record_count == 831584
        totals = d.quantities["delivery_challan_quantity"]
        assert totals.total_for("ST") == Decimal("24770311.644")
        assert totals.total_for(UNIT_ABSENT) == Decimal("0")
        assert d.scope == {"dataset_version_id": "v1", "import_run_id": "R1"}

    def test_a_blank_unit_becomes_the_explicit_sentinel(self):
        """15.2 percent of ZFI114 rows have a blank unit; they must be a
        real key, not dropped and not merged."""
        cur = self._Cur([])
        measure_database_quantities(
            cur,
            schema="logistics",
            table="stock_transfer",
            quantity_columns=("goods_issue_quantity",),
            unit_column="unit_of_measure",
            dataset_version_id="v1",
        )
        assert UNIT_ABSENT in cur.sql
        assert "btrim" in cur.sql, "whitespace-only is not a unit either"

    def test_no_quantity_column_is_refused(self):
        with pytest.raises(QuantityReconciliationError, match="nothing to reconcile"):
            measure_database_quantities(
                self._Cur([]),
                schema="logistics",
                table="stock_transfer",
                quantity_columns=(),
                unit_column="unit_of_measure",
                dataset_version_id="v1",
            )

    def test_an_untrusted_identifier_cannot_reach_the_sql(self):
        """`quote_identifier` must refuse, and the cursor never run.

        The earlier version of this test asserted `X or True`, which
        passes unconditionally - the "test that cannot fail" defect this
        project keeps recording. It now asserts the specific exception
        type AND that no SQL was executed at all.
        """
        from app.importer.loading import LoadError

        cur = self._Cur([])
        with pytest.raises(LoadError, match="unsafe SQL identifier"):
            measure_database_quantities(
                cur,
                schema="logistics",
                table="stock_transfer; DROP TABLE x",
                quantity_columns=("goods_issue_quantity",),
                unit_column="unit_of_measure",
                dataset_version_id="v1",
            )
        assert cur.sql == "", (
            "the identifier was refused but SQL still reached the cursor"
        )
