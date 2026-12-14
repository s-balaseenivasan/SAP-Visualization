"""A NULL currency column is an ABSENCE, never the code 'NONE'.

Measured 2026-12-07 on the real ME2N_6400 import: 19 of 1,198,981 rows
carry a blank currency. `measure_database_totals` did
`str(row[0])` on the grouped value, so a SQL NULL became the Python
string `'None'`, which `normalise_currency_code` uppercased to `'NONE'`
and correctly REFUSED - crashing the import with
`CurrencyStandardError: unrecognised currency code 'NONE'`.

Refusing was right. The two tempting fixes are both wrong:

  * adding `'NONE'` to the ISO codes would INVENT a currency, and R-68
    plus Q19 exist precisely to stop a currency being conjured;
  * dropping the rows would UNDER-COUNT the reconciliation, and
    `CountIdentity` would then disagree with the source for a reason
    nobody could see.

So absence is recorded as absence: the rows are counted, their amounts
are held in `absent_currency_*`, and `by_currency` gains no key.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from app.reconciliation.engine import measure_database_totals


class _FakeCursor:
    """Returns rows shaped exactly like the real GROUP BY."""

    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows
        self.executed: list[str] = []

    def execute(self, sql: str, params: Any = None, /) -> None:
        self.executed.append(sql)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


def _measure(rows: list[tuple[Any, ...]]):
    return measure_database_totals(
        _FakeCursor(rows),
        schema="purchasing",
        table="me2n",
        amount_column="net_order_value_amount",
        currency_column="document_currency_code",
        dataset_version_id="dsv-test",
    )


class TestANullCurrencyIsNotACurrencyCode:
    def test_a_null_currency_group_does_not_raise(self):
        """The exact shape that crashed the real import."""
        totals = _measure([(None, None, 19, Decimal("0.00"), 0)])
        assert totals.amounts.absent_currency_rows == 19

    def test_no_invented_code_appears_in_by_currency(self):
        totals = _measure([(None, None, 19, Decimal("0.00"), 0)])
        assert "NONE" not in totals.amounts.by_currency
        assert "None" not in totals.amounts.by_currency
        assert totals.amounts.by_currency == {}

    def test_the_rows_are_still_counted(self):
        """Dropping them would under-count the reconciliation."""
        totals = _measure([
            ("INR", "INR", 100, Decimal("500.00"), 0),
            (None, None, 19, Decimal("0.00"), 0),
        ])
        assert totals.record_count == 119

    def test_the_absent_total_is_exact_and_decimal(self):
        totals = _measure([(None, None, 3, Decimal("12.34"), 0)])
        assert totals.amounts.absent_currency_total == Decimal("12.34")
        assert isinstance(totals.amounts.absent_currency_total, Decimal)

    def test_a_real_code_is_unaffected(self):
        totals = _measure([
            ("INR", "INR", 100, Decimal("500.00"), 0),
            (None, None, 19, Decimal("0.00"), 0),
        ])
        assert totals.amounts.by_currency == {"INR": Decimal("500.00")}

    def test_rmb_still_reports_as_cny_alongside_an_absence(self):
        """Q19 is not disturbed by the absence branch."""
        totals = _measure([
            ("RMB", "RMB", 7, Decimal("81.00"), 0),
            (None, None, 2, Decimal("0.00"), 0),
        ])
        assert totals.amounts.by_currency == {"CNY": Decimal("81.00")}
        assert totals.amounts.by_source_currency["CNY"] == {
            "RMB": Decimal("81.00")
        }
        assert totals.amounts.absent_currency_rows == 2

    def test_an_unknown_non_null_code_is_still_refused(self):
        """The control must not have been weakened into accepting junk."""
        from app.standards.money import CurrencyStandardError

        with pytest.raises(CurrencyStandardError):
            _measure([("ZZZ", "ZZZ", 1, Decimal("1.00"), 0)])

    def test_the_literal_string_none_is_still_refused(self):
        """A source column really holding the TEXT 'None' is not absence.

        The fix branches on `row[0] is None`, the SQL NULL - not on the
        string. A column whose stored value is literally 'None' is a
        data problem and must still be refused, or the fix would have
        laundered junk text into an absence.
        """
        from app.standards.money import CurrencyStandardError

        with pytest.raises(CurrencyStandardError):
            _measure([("None", "None", 1, Decimal("1.00"), 0)])

    def test_default_is_zero_absence_so_existing_callers_are_unchanged(self):
        totals = _measure([("INR", "INR", 5, Decimal("5.00"), 0)])
        assert totals.amounts.absent_currency_rows == 0
        assert totals.amounts.absent_currency_total == Decimal("0")
