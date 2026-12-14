"""Exact quantity reconciliation for non-monetary (logistics) datasets.

WHY THIS EXISTS SEPARATELY FROM `engine.measure_database_totals`
----------------------------------------------------------------
`measure_database_totals` requires an `amount_column` and a
`currency_column`. A logistics fact has neither: measured 2026-12-07 over
all 860,426 rows of ZFI114_6400, the dataset carries **no monetary column
and no currency column at all**. Its only numeric measures are
quantities, in `unit_of_measure`.

So reconciling a logistics import through the FI path is impossible, and
the alternative - reconciling record counts only, with
`expected_amounts=None` - would leave the source's own control total
unchecked. The ZFI114 reconciliation workbook publishes
`Sum DC Qty` per month, summing to **42500415.082**, which is exactly the
kind of evidence this project treats as mandatory. Owner decision
2026-12-07 ("option 1"): reconcile counts AND quantities.

WHY A UNIT IS NOT A CURRENCY
----------------------------
`AmountTotals` keys on an ISO 4217 REPORTING code and `total_for`
normalises through `normalise_currency_code` so that `RMB` reports as
`CNY` (Q19). A unit of measure must NOT travel that path: `ST`, `KG`,
`L`, `M2` are not currencies, no alias table applies to them, and
normalising one would either fail or silently rewrite it.

What IS carried over, deliberately, is the part that makes the FI
reconciliation trustworthy:

  * **`Decimal`, never `float`.** Enforced at construction with the same
    reasoning: `repr(float)` round-trips, so a naive equality check
    passes while the value is wrong. ZFI114's quantities carry 3 decimal
    places and reach 160,050.
  * **Refusal to aggregate across units.** Measured 2026-12-07: ZFI114
    spans **19 distinct units**, and 130,986 rows carry a BLANK unit
    while holding 6,387,326.685 of PGI quantity. A single `SUM` over the
    column adds ST to KG to L - structurally the same defect as the
    measured unscoped sum that added INR to LKR and returned
    `-740,197,696.72`. `aggregate_or_refuse` refuses, exactly as the
    monetary version does.
  * **A named column.** An unnamed total invites the `wrshb`/`dmshb`
    substitution (R-68). Three quantity columns exist here - delivery
    challan, goods issue and goods receipt - and measured 2026-12-07 they
    are *different* figures (42,500,415.082 / 48,777,191.100 /
    41,723,948.958), so an unnamed one is ambiguous in the same way.
  * **A blank unit is a REAL KEY, not a missing one.** It is recorded as
    `UNIT_ABSENT` rather than dropped or merged into another unit:
    130,986 rows is 15.2 percent of the dataset, and silently discarding
    their quantity would understate the goods-issue total by
    6,387,326.685.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol


class QuantityReconciliationError(RuntimeError):
    """A quantity reconciliation could not be constructed or trusted."""


#: The key used for rows whose `unit_of_measure` is NULL or empty.
#: Explicit sentinel, never `None` and never merged into a real unit: a
#: nullable key reads as "unset" and is easy to create by omission,
#: which is the reasoning migration 0023 applied to `'*'`.
UNIT_ABSENT = "UNIT_ABSENT"


class _Cursor(Protocol):
    """Only what this module uses - a Protocol that over-states its needs
    breaks the implementation it was written for."""

    def execute(self, query: str, params: Any = ...) -> Any: ...
    def fetchall(self) -> list[Any]: ...


@dataclass(frozen=True)
class QuantityTotals:
    """Exact totals for one quantity column, per unit of measure.

    Keyed by the unit AS THE SOURCE DELIVERED IT. No alias table, no
    normalisation: a unit is not a currency.
    """

    quantity_business_column: str
    #: unit -> total. Decimal, never float.
    by_unit: Mapping[str, Decimal]
    #: unit -> row count, so a total can always be scoped to the rows
    #: that produced it.
    rows_by_unit: Mapping[str, int] = field(default_factory=dict)
    null_count: int = 0

    def __post_init__(self) -> None:
        if not self.quantity_business_column:
            raise QuantityReconciliationError(
                "quantity_business_column is required: ZFI114 carries "
                "three quantity columns whose measured totals differ "
                "(42,500,415.082 / 48,777,191.100 / 41,723,948.958), so "
                "an unnamed total is ambiguous in exactly the way the "
                "wrshb/dmshb substitution is"
            )
        for unit, total in self.by_unit.items():
            if not isinstance(total, Decimal):
                raise QuantityReconciliationError(
                    f"total for unit {unit!r} is "
                    f"{type(total).__name__}, not Decimal. A float is "
                    f"not exactly representable at this scale and "
                    f"repr() still round-trips, so the naive check "
                    f"passes while the value is wrong."
                )
        if self.null_count < 0:
            raise QuantityReconciliationError(
                "null_count cannot be negative"
            )

    @property
    def units(self) -> tuple[str, ...]:
        return tuple(sorted(self.by_unit))

    @property
    def single_unit(self) -> bool:
        return len([u for u in self.by_unit if self.by_unit[u]]) <= 1

    def total_for(self, unit: str) -> Decimal:
        """The total for one unit, verbatim. No alias resolution."""
        return self.by_unit.get(unit, Decimal("0"))

    def aggregate_or_refuse(self) -> Decimal:
        """A single figure, only when one unit carries a non-zero total.

        Refuses across units rather than returning a sum. Measured:
        ZFI114 spans 19 units, so an unscoped SUM would add ST to KG to
        L - the same defect class as adding INR to LKR.
        """
        populated = [u for u in self.by_unit if self.by_unit[u]]
        if len(populated) > 1:
            raise QuantityReconciliationError(
                f"refusing to aggregate {self.quantity_business_column} "
                f"across {len(populated)} units of measure "
                f"({', '.join(sorted(populated))}): a cross-unit total "
                f"is not a quantity. Report per unit instead."
            )
        if not populated:
            return Decimal("0")
        return self.by_unit[populated[0]]


@dataclass(frozen=True)
class DatabaseQuantities:
    """Quantity totals MEASURED BY QUERYING THE DATABASE.

    `measured_by` is checked at construction for the same reason
    `DatabaseTotals` checks it: comparing a parser's figure against
    itself must be structurally impossible, not merely discouraged.
    """

    record_count: int
    quantities: Mapping[str, QuantityTotals]
    scope: Mapping[str, str]
    measured_by: str = "database"

    def __post_init__(self) -> None:
        if self.measured_by != "database":
            raise QuantityReconciliationError(
                f"measured_by is {self.measured_by!r}. A "
                f"DatabaseQuantities must be measured by querying the "
                f"database; comparing a parser's own figure against "
                f"itself is not a reconciliation."
            )
        if self.record_count < 0:
            raise QuantityReconciliationError(
                "record_count cannot be negative"
            )
        if not self.scope:
            raise QuantityReconciliationError(
                "scope is required. A count is meaningless until you "
                "say which run it counts: an unscoped reconciliation "
                "silently includes another run's rows, which this "
                "project has already measured (loaded: 400 against an "
                "expected 100)."
            )


def measure_database_quantities(
    cur: _Cursor,
    *,
    schema: str,
    table: str,
    quantity_columns: tuple[str, ...],
    unit_column: str,
    dataset_version_id: str,
    import_run_id: str | None = None,
) -> DatabaseQuantities:
    """Measure counts and per-unit quantity totals by querying the table.

    Identifiers pass through `quote_identifier`; values are bound.

    The GROUP BY is on the unit column, not a single SUM per column: a
    cross-unit aggregate is refused by `aggregate_or_refuse`, and
    producing one here would make that refusal impossible.

    One pass over one predicate, so the count and every total describe
    the SAME row set - the defect being avoided is a totals panel scoped
    differently from its grid.
    """
    from app.importer.loading import quote_identifier

    if not quantity_columns:
        raise QuantityReconciliationError(
            "quantity_columns is empty: there is nothing to reconcile"
        )

    qschema = quote_identifier(schema)
    qtable = quote_identifier(table)
    qunit = quote_identifier(unit_column)
    qcols = [quote_identifier(c) for c in quantity_columns]

    where = ["dataset_version_id = %s"]
    params: list[object] = [dataset_version_id]
    if import_run_id is not None:
        where.append("import_run_id = %s")
        params.append(import_run_id)
    clause = " AND ".join(where)

    sums = ", ".join(
        f"coalesce(sum({q}), 0), count(*) FILTER (WHERE {q} IS NULL)"
        for q in qcols
    )
    # S608 suppressed with cause: every identifier above passed through
    # `quote_identifier`, which validates against ^[a-z][a-z0-9_]{0,62}$
    # and then double-quotes, so an untrusted name cannot reach the SQL
    # text. No VALUE is interpolated - both bound.
    sql = (
        f"SELECT coalesce(nullif(btrim({qunit}), ''), '{UNIT_ABSENT}'), "  # noqa: S608
        f"       count(*), {sums} "
        f"  FROM {qschema}.{qtable} "
        f" WHERE {clause} "
        f" GROUP BY 1"
    )
    cur.execute(sql, tuple(params))

    records = 0
    by_unit: dict[str, dict[str, Decimal]] = {c: {} for c in quantity_columns}
    rows_by_unit: dict[str, int] = {}
    nulls: dict[str, int] = dict.fromkeys(quantity_columns, 0)

    for row in cur.fetchall():
        unit = str(row[0])
        count = int(row[1])
        records += count
        rows_by_unit[unit] = rows_by_unit.get(unit, 0) + count
        for i, col in enumerate(quantity_columns):
            total = Decimal(str(row[2 + 2 * i]))
            null_n = int(row[3 + 2 * i])
            by_unit[col][unit] = by_unit[col].get(unit, Decimal("0")) + total
            nulls[col] += null_n

    quantities = {
        col: QuantityTotals(
            quantity_business_column=col,
            by_unit=dict(by_unit[col]),
            rows_by_unit=dict(rows_by_unit),
            null_count=nulls[col],
        )
        for col in quantity_columns
    }

    scope = {"dataset_version_id": dataset_version_id}
    if import_run_id is not None:
        scope["import_run_id"] = import_run_id

    return DatabaseQuantities(
        record_count=records,
        quantities=quantities,
        scope=scope,
        measured_by="database",
    )


class QuantityOutcome:
    """Verdict codes, mirroring `ReconciliationOutcome`.

    `NOT_MEASURED` exists for the same reason it does there: the absence
    of a measurement must not render as a boolean `False`, which reads
    as "a difference was detected".
    """

    RECONCILED = "RECONCILED"
    DIFFERENCE = "DIFFERENCE"
    NOT_MEASURED = "NOT_MEASURED"


@dataclass(frozen=True)
class QuantityReconciliationReport:
    """The verdict, with every difference stated per column and unit."""

    outcome: str
    database: DatabaseQuantities
    expected_records: int | None = None
    #: column -> unit -> (expected - measured). Zero means equal.
    differences: Mapping[str, Mapping[str, Decimal]] = field(
        default_factory=dict
    )
    count_difference: int = 0

    @property
    def reconciled(self) -> bool:
        return self.outcome == QuantityOutcome.RECONCILED

    @property
    def may_publish(self) -> bool:
        """No force bypass exists here, matching the monetary path."""
        return self.reconciled

    def describe(self) -> str:
        lines = [
            f"outcome: {self.outcome}",
            f"scope: {dict(self.database.scope)}",
        ]
        if self.expected_records is None:
            lines.append(
                f"records: database holds "
                f"{self.database.record_count:,} (no expectation "
                f"supplied, so NOT verified)"
            )
        else:
            lines.append(
                f"records: expected {self.expected_records:,}, database "
                f"holds {self.database.record_count:,}"
                + (
                    ""
                    if self.count_difference == 0
                    else f" -- DIFFERENCE {self.count_difference:,}"
                )
            )
        for col in sorted(self.database.quantities):
            totals = self.database.quantities[col]
            diffs = self.differences.get(col, {})
            lines.append(f"{col}:")
            for unit in totals.units:
                got = totals.by_unit[unit]
                rows = totals.rows_by_unit.get(unit, 0)
                d = diffs.get(unit)
                suffix = ""
                if d is not None and d != 0:
                    suffix = f" -- DIFFERENCE {d}"
                elif d is None and self.expected_records is not None:
                    suffix = " (no expectation for this unit)"
                lines.append(
                    f"  {unit:12s} {got} over {rows:,} rows{suffix}"
                )
            if totals.null_count:
                lines.append(
                    f"  {totals.null_count:,} rows have no quantity; "
                    f"these are NOT counted as zero"
                )
        return "\n".join(lines)


def reconcile_quantities(
    *,
    database: DatabaseQuantities,
    expected_records: int | None = None,
    expected_quantities: Mapping[str, Mapping[str, Decimal]] | None = None,
) -> QuantityReconciliationReport:
    """Compare independently measured DB quantities with expectations.

    `database` can only have come from `measure_database_quantities`,
    whose `measured_by` check makes a parser figure compared against
    itself structurally impossible.

    With NO expectation supplied the verdict is `NOT_MEASURED`, never a
    pass: an absent measurement is not agreement. There is **no
    tolerance and no rounding** - a difference of one thousandth of a
    unit is a DIFFERENCE, exactly as one cent is in the monetary path.
    """
    if expected_records is None and not expected_quantities:
        return QuantityReconciliationReport(
            outcome=QuantityOutcome.NOT_MEASURED,
            database=database,
        )

    count_difference = 0
    if expected_records is not None:
        count_difference = expected_records - database.record_count

    differences: dict[str, dict[str, Decimal]] = {}
    for col, per_unit in (expected_quantities or {}).items():
        if col not in database.quantities:
            raise QuantityReconciliationError(
                f"an expectation was supplied for {col!r}, which the "
                f"database measurement does not cover "
                f"({sorted(database.quantities)}). Comparing against a "
                f"column that was never measured would report agreement "
                f"it cannot have observed."
            )
        measured = database.quantities[col]
        row: dict[str, Decimal] = {}
        for unit, expected in per_unit.items():
            if not isinstance(expected, Decimal):
                raise QuantityReconciliationError(
                    f"expected total for {col}/{unit} is "
                    f"{type(expected).__name__}, not Decimal"
                )
            row[unit] = expected - measured.total_for(unit)
        differences[col] = row

    any_diff = any(
        d != 0 for row in differences.values() for d in row.values()
    )
    outcome = (
        QuantityOutcome.RECONCILED
        if count_difference == 0 and not any_diff
        else QuantityOutcome.DIFFERENCE
    )
    return QuantityReconciliationReport(
        outcome=outcome,
        database=database,
        expected_records=expected_records,
        differences=differences,
        count_difference=count_difference,
    )
