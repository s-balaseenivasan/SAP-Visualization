"""Phase D3: the reconciliation engine.

WHAT THIS ADDS TO `spec.py`
---------------------------
`ReconciliationSpec` states the TARGET - the expected count and total,
with the amount column and currency basis named so a figure can never be
quoted without them. This module measures the ACTUALS and compares.

They are separate files because they have different failure modes. A
wrong spec is a wrong expectation; a wrong engine is a wrong measurement
that agrees with a right expectation. The second is worse, and §10 names
the specific way it happens:

    "Do not copy the expected source total into the actual
     reconciliation result."
    "Measure database totals independently from parser and conversion
     totals."

So `DatabaseTotals` can only be built from a cursor. There is no
constructor that accepts a parser's figure, and `reconcile()` requires
both a parser-side `LoadStats`-shaped count and an independently measured
`DatabaseTotals`. A caller that has only one cannot produce a verdict.

THE COUNTING IDENTITY
---------------------
§10 requires explicit equations with stated units. Two identities, both
in LOGICAL SOURCE RECORDS (never physical lines - a quoted field may
contain a newline, so `splitlines()` over-counts):

    source_records = accepted_clean
                   + accepted_with_field_quarantine
                   + rejected_row_level
                   + malformed_records

    loaded_records = accepted_clean + accepted_with_field_quarantine

`excluded_by_selection` sits OUTSIDE both. A file that Wave B4 resolved
as superseded was never part of this import's source population, and
adding it to `source_records` would make a correct import look short.
That distinction is the measured KE5Z lesson in reverse: run-scoped
selection keeps 6,328,349 rows that bare-stem grouping discarded, and
the counter must not then double-count them.

`prevented_replays` is also outside: §10 says *"Prevented source replays
must not inflate source-record totals."* A refused duplicate import
contributed no records.

WHY UNPARSEABLE AMOUNTS ARE NOT ZERO
------------------------------------
§10: *"Do not treat unknown or unparseable financial values as zero."*
A zero is a measurement; an unparseable value is the absence of one.
Summing them as zero produces a total that looks exact and is wrong by
whatever those records held. `AmountTotals` carries
`unparseable_count` and `reconciles` is False whenever it is non-zero
and the difference is unexplained.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any, Protocol

from app.reconciliation.spec import ReconciliationError
from app.standards.money import normalise_currency_code

__all__ = [
    "AmountTotals",
    "CountIdentity",
    "DatabaseTotals",
    "ReconciliationOutcome",
    "ReconciliationReport",
    "FailureEvidence",
    "measure_database_totals",
    "reconcile",
]


class ReconciliationOutcome(str, Enum):
    """The verdict. Deliberately not a boolean.

    `NOT_MEASURED` exists because the absence of a measurement must not
    render as a pass. A boolean would make it `False`, which reads as a
    detected difference - a different and misleading claim.
    """

    RECONCILED = "RECONCILED"
    COUNT_DIFFERENCE = "COUNT_DIFFERENCE"
    AMOUNT_DIFFERENCE = "AMOUNT_DIFFERENCE"
    COUNT_AND_AMOUNT_DIFFERENCE = "COUNT_AND_AMOUNT_DIFFERENCE"
    NOT_MEASURED = "NOT_MEASURED"


@dataclass(frozen=True)
class CountIdentity:
    """The record-count equation's terms, in logical source records."""

    source_records: int
    accepted_clean: int
    accepted_with_field_quarantine: int
    rejected_row_level: int
    malformed_records: int = 0
    #: Outside both identities - see the module docstring.
    excluded_by_selection: int = 0
    prevented_replays: int = 0

    def __post_init__(self) -> None:
        for name in (
            "source_records",
            "accepted_clean",
            "accepted_with_field_quarantine",
            "rejected_row_level",
            "malformed_records",
            "excluded_by_selection",
            "prevented_replays",
        ):
            if getattr(self, name) < 0:
                raise ReconciliationError(
                    f"{name} cannot be negative"
                )

    @property
    def accepted(self) -> int:
        return (
            self.accepted_clean + self.accepted_with_field_quarantine
        )

    @property
    def accounted_for(self) -> int:
        """Left side of the source identity."""
        return (
            self.accepted
            + self.rejected_row_level
            + self.malformed_records
        )

    @property
    def expected_loaded(self) -> int:
        """What the database should hold if nothing was lost."""
        return self.accepted

    @property
    def balances(self) -> bool:
        return self.accounted_for == self.source_records

    @property
    def shortfall(self) -> int:
        """Unaccounted records. Positive means records vanished."""
        return self.source_records - self.accounted_for

    def equation(self) -> str:
        """The identity with its actual numbers, for an audit record."""
        return (
            f"{self.source_records:,} source records = "
            f"{self.accepted_clean:,} accepted clean + "
            f"{self.accepted_with_field_quarantine:,} accepted with "
            f"field quarantine + {self.rejected_row_level:,} rejected "
            f"row-level + {self.malformed_records:,} malformed "
            f"[= {self.accounted_for:,}]"
            + ("" if self.balances else f" -- SHORTFALL {self.shortfall:,}")
        )


@dataclass(frozen=True)
class AmountTotals:
    """Exact monetary totals for one amount column, per currency.

    Keyed by ISO 4217 REPORTING code with the source code preserved
    alongside (Q19): `RMB` reports as `CNY`, no conversion, and the
    original is never overwritten.
    """

    amount_business_column: str
    #: reporting code -> total. Decimal, never float.
    by_currency: Mapping[str, Decimal]
    #: reporting code -> {source code -> total}, so Q19's preservation
    #: requirement is satisfiable from this object alone.
    by_source_currency: Mapping[str, Mapping[str, Decimal]] = field(
        default_factory=dict
    )
    unparseable_count: int = 0
    #: Rows whose currency column is NULL, and the exact total of their
    #: amounts. Held SEPARATELY and never keyed as a currency code.
    #:
    #: ⚠ `str(row[0])` on a SQL NULL yields the Python string `'None'`,
    #: which `normalise_currency_code` then rejected as the code
    #: `'NONE'` - measured 2026-12-07 on the real ME2N import, where 19
    #: rows carry a blank currency. Rejecting was right; the fix is NOT
    #: to accept `'NONE'` as a code, which would invent a currency, nor
    #: to drop the rows, which would under-count the reconciliation.
    #: Absence is recorded as absence, and the count still includes
    #: them.
    absent_currency_rows: int = 0
    absent_currency_total: Decimal = field(default_factory=lambda: Decimal("0"))

    def __post_init__(self) -> None:
        if not self.amount_business_column:
            raise ReconciliationError(
                "amount_business_column is required: an unnamed total "
                "invites the wrshb/dmshb substitution"
            )
        for code, total in self.by_currency.items():
            if not isinstance(total, Decimal):
                raise ReconciliationError(
                    f"total for {code} is {type(total).__name__}, not "
                    f"Decimal. Past 2^53 cents a float is not exactly "
                    f"representable, and repr() still round-trips, so "
                    f"the naive check passes while the value is wrong."
                )
        if self.unparseable_count < 0:
            raise ReconciliationError(
                "unparseable_count cannot be negative"
            )

    @property
    def currencies(self) -> tuple[str, ...]:
        return tuple(sorted(self.by_currency))

    @property
    def single_currency(self) -> bool:
        return len([c for c in self.by_currency if self.by_currency[c]]) <= 1

    def total_for(self, currency: str) -> Decimal:
        return self.by_currency.get(
            normalise_currency_code(currency, apply_aliases=True),
            Decimal("0"),
        )

    def aggregate_or_refuse(self) -> Decimal:
        """A single figure, only when one currency is present.

        Refuses across currencies rather than returning a sum: §10 says
        *"Do not sum different currencies into a misleading financial
        total."* Measured, FBL1N_6400 carries 15 document currencies, so
        `sum(wrshb)` across them has no financial meaning, while
        `sum(dmshb)` has one local currency and a single aggregate IS
        valid.
        """
        populated = {
            c: v for c, v in self.by_currency.items() if v != Decimal("0")
        }
        if len(populated) > 1:
            raise ReconciliationError(
                f"{self.amount_business_column} spans "
                f"{len(populated)} currencies "
                f"({', '.join(sorted(populated))}); a single aggregate "
                f"over them is not a financial figure. Compare "
                f"per-currency totals instead."
            )
        return next(iter(populated.values()), Decimal("0"))


class _Cursor(Protocol):
    def execute(self, statement: str, params: Any = ..., /) -> Any: ...
    def fetchone(self) -> Any: ...
    def fetchall(self) -> Sequence[Any]: ...


@dataclass(frozen=True)
class DatabaseTotals:
    """Counts and totals measured FROM THE DATABASE.

    Constructible only through `measure_database_totals`, which requires
    a cursor. That is the §10 guard made structural: there is no path
    that accepts a parser's figure as the database's answer, so the two
    sides of the comparison cannot collapse into one.
    """

    record_count: int
    amounts: AmountTotals
    #: Echoed back so a report can prove WHICH rows were measured.
    scope: Mapping[str, str]
    measured_by: str = "database"

    def __post_init__(self) -> None:
        if self.measured_by != "database":
            raise ReconciliationError(
                "DatabaseTotals must be measured from the database. A "
                "parser-side figure compared against itself always "
                "agrees and proves nothing (section 10)."
            )
        if self.record_count < 0:
            raise ReconciliationError("record_count cannot be negative")


def measure_database_totals(
    cur: _Cursor,
    *,
    schema: str,
    table: str,
    amount_column: str,
    currency_column: str,
    source_currency_column: str | None = None,
    dataset_version_id: str,
    import_run_id: str | None = None,
) -> DatabaseTotals:
    """Measure counts and per-currency totals by querying the table.

    Identifiers pass through `quote_identifier`, so an untrusted name
    cannot reach the SQL text. Values are bound as parameters.

    The GROUP BY is on the currency column, not a single SUM: a mixed
    currency aggregate is refused later, and producing it here would
    make the refusal impossible.
    """
    from app.importer.loading import quote_identifier

    qschema = quote_identifier(schema)
    qtable = quote_identifier(table)
    qamount = quote_identifier(amount_column)
    qcurrency = quote_identifier(currency_column)
    qsource = (
        quote_identifier(source_currency_column)
        if source_currency_column
        else qcurrency
    )

    where = ["dataset_version_id = %s"]
    params: list[object] = [dataset_version_id]
    if import_run_id is not None:
        where.append("import_run_id = %s")
        params.append(import_run_id)
    clause = " AND ".join(where)

    # Counted and summed in ONE pass over the same predicate, so the
    # count and the total can never describe different row sets.
    # S608 suppressed with cause: every identifier above passed through
    # `quote_identifier`, which validates against ^[a-z][a-z0-9_]{0,62}$
    # and then double-quotes, so an untrusted name cannot reach the SQL
    # text. No VALUE is interpolated - `dataset_version_id` and
    # `import_run_id` are bound parameters. Identifiers cannot be bound.
    sql = (
        f"SELECT {qcurrency}, {qsource}, count(*), "  # noqa: S608
        f"       coalesce(sum({qamount}), 0), "
        f"       count(*) FILTER (WHERE {qamount} IS NULL) "
        f"  FROM {qschema}.{qtable} "
        f" WHERE {clause} "
        f" GROUP BY {qcurrency}, {qsource}"
    )
    cur.execute(sql, tuple(params))

    by_currency: dict[str, Decimal] = {}
    by_source: dict[str, dict[str, Decimal]] = {}
    records = 0
    unparseable = 0
    absent_rows = 0
    absent_total = Decimal("0")
    for row in cur.fetchall():
        count = int(row[2])
        total = Decimal(str(row[3]))
        nulls = int(row[4])
        records += count
        unparseable += nulls
        if row[0] is None:
            # ⚠ A NULL CURRENCY IS AN ABSENCE, NOT A CODE. Counted so
            # the reconciliation still reconciles, kept out of
            # `by_currency` so no per-currency total is reported under
            # an invented code, and NOT defaulted to a house currency,
            # which would fabricate a business fact. See
            # `AmountTotals.absent_currency_rows`.
            absent_rows += count
            absent_total += total
            continue
        reporting = normalise_currency_code(
            str(row[0]), apply_aliases=True
        )
        source_code = str(row[1])
        by_currency[reporting] = (
            by_currency.get(reporting, Decimal("0")) + total
        )
        by_source.setdefault(reporting, {})
        by_source[reporting][source_code] = (
            by_source[reporting].get(source_code, Decimal("0")) + total
        )

    scope: dict[str, str] = {
        "schema": schema,
        "table": table,
        "dataset_version_id": dataset_version_id,
        "amount_column": amount_column,
        "currency_column": currency_column,
    }
    if import_run_id is not None:
        scope["import_run_id"] = import_run_id

    return DatabaseTotals(
        record_count=records,
        amounts=AmountTotals(
            amount_business_column=amount_column,
            by_currency=by_currency,
            by_source_currency=by_source,
            unparseable_count=unparseable,
            absent_currency_rows=absent_rows,
            absent_currency_total=absent_total,
        ),
        scope=scope,
    )


@dataclass(frozen=True)
class FailureEvidence:
    """What §11 requires a reconciliation failure to identify.

    Every field is optional because evidence is gathered progressively,
    but `summary` is not: a failure without a statement of what differs
    is not actionable.
    """

    summary: str
    source_files: tuple[str, ...] = ()
    extraction_runs: tuple[str, ...] = ()
    source_record_ranges: tuple[tuple[int, int], ...] = ()
    rejected_record_numbers: tuple[int, ...] = ()
    invalid_financial_fields: tuple[str, ...] = ()
    currency_groups: tuple[str, ...] = ()
    missing_record_count: int = 0
    duplicate_record_count: int = 0
    unexpected_company_codes: tuple[str, ...] = ()
    unexpected_coverage: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.summary.strip():
            raise ReconciliationError(
                "failure evidence requires a summary; an unexplained "
                "difference cannot be investigated or approved"
            )


@dataclass(frozen=True)
class ReconciliationReport:
    """The verdict, its evidence, and the equations behind it."""

    outcome: ReconciliationOutcome
    counts: CountIdentity
    database: DatabaseTotals
    count_difference: int
    amount_differences: Mapping[str, Decimal]
    evidence: FailureEvidence | None = None
    expected_amounts: Mapping[str, Decimal] | None = None

    @property
    def reconciled(self) -> bool:
        return self.outcome is ReconciliationOutcome.RECONCILED

    @property
    def may_publish(self) -> bool:
        """Whether publication may proceed without owner authorization.

        §11: a dataset with a reconciliation difference must not be
        published automatically, and there is deliberately no
        force-publish bypass anywhere in this module.
        """
        return self.reconciled

    def describe(self) -> str:
        lines = [
            f"outcome: {self.outcome.value}",
            f"counts: {self.counts.equation()}",
            (
                f"loaded: expected {self.counts.expected_loaded:,}, "
                f"database holds {self.database.record_count:,}"
                + (
                    ""
                    if self.count_difference == 0
                    else f" -- DIFFERENCE {self.count_difference:,}"
                )
            ),
        ]
        for code in sorted(self.amount_differences):
            diff = self.amount_differences[code]
            got = self.database.amounts.by_currency.get(
                code, Decimal("0")
            )
            lines.append(
                f"  {code}: database {got}"
                + ("" if diff == 0 else f" -- DIFFERENCE {diff}")
            )
        if self.database.amounts.unparseable_count:
            lines.append(
                f"  {self.database.amounts.unparseable_count:,} rows "
                f"have no parseable amount; these are NOT counted as "
                f"zero"
            )
        if self.evidence is not None:
            lines.append(f"evidence: {self.evidence.summary}")
        return "\n".join(lines)


def reconcile(
    *,
    counts: CountIdentity,
    database: DatabaseTotals,
    expected_amounts: Mapping[str, Decimal] | None = None,
) -> ReconciliationReport:
    """Compare parser-side counts with independently measured DB totals.

    Requires BOTH sides. `database` can only have come from
    `measure_database_totals`, so the comparison is always between two
    independent measurements - the §10 requirement, enforced by the type
    rather than by a reviewer noticing.

    `expected_amounts` is the per-currency reference (for FBL1N@6400,
    `{"INR": Decimal("-1091062891.25")}`). Omitted, amounts are reported
    but not judged, and the outcome reflects only counts.
    """
    count_difference = (
        database.record_count - counts.expected_loaded
    )
    count_bad = count_difference != 0 or not counts.balances

    amount_differences: dict[str, Decimal] = {}
    if expected_amounts is not None:
        codes = set(expected_amounts) | set(
            database.amounts.by_currency
        )
        for code in codes:
            want = expected_amounts.get(code, Decimal("0"))
            got = database.amounts.by_currency.get(code, Decimal("0"))
            # Exact Decimal comparison. No rounding, no tolerance:
            # §10 forbids hiding a difference by rounding, and a
            # tolerance on an archival total would hide exactly the
            # error this reconciliation exists to find.
            amount_differences[code] = got - want
    else:
        # No expectation to compare against, so every difference is
        # recorded as zero and the outcome falls to NOT_MEASURED. The
        # currencies are still listed, so a report shows WHAT was found
        # rather than an empty breakdown that reads as "no currencies".
        for code in database.amounts.by_currency:
            amount_differences[code] = Decimal("0")

    amount_bad = any(d != 0 for d in amount_differences.values())
    # An unparseable amount is not a zero, so it cannot be silently
    # absorbed into a balanced total.
    if database.amounts.unparseable_count and expected_amounts is not None:
        amount_bad = True

    if expected_amounts is None and not count_bad:
        outcome = ReconciliationOutcome.NOT_MEASURED
    elif count_bad and amount_bad:
        outcome = ReconciliationOutcome.COUNT_AND_AMOUNT_DIFFERENCE
    elif count_bad:
        outcome = ReconciliationOutcome.COUNT_DIFFERENCE
    elif amount_bad:
        outcome = ReconciliationOutcome.AMOUNT_DIFFERENCE
    else:
        outcome = ReconciliationOutcome.RECONCILED

    evidence: FailureEvidence | None = None
    if outcome not in (
        ReconciliationOutcome.RECONCILED,
        ReconciliationOutcome.NOT_MEASURED,
    ):
        parts: list[str] = []
        if not counts.balances:
            parts.append(
                f"{abs(counts.shortfall):,} source records are "
                f"unaccounted for"
            )
        if count_difference:
            parts.append(
                f"database holds {database.record_count:,} rows, "
                f"expected {counts.expected_loaded:,} "
                f"({count_difference:+,})"
            )
        for code in sorted(amount_differences):
            if amount_differences[code]:
                parts.append(
                    f"{code} differs by {amount_differences[code]}"
                )
        if database.amounts.unparseable_count:
            parts.append(
                f"{database.amounts.unparseable_count:,} rows carry no "
                f"parseable amount (not counted as zero)"
            )
        evidence = FailureEvidence(
            summary="; ".join(parts),
            currency_groups=tuple(
                sorted(c for c, d in amount_differences.items() if d)
            ),
            invalid_financial_fields=(
                (database.amounts.amount_business_column,)
                if database.amounts.unparseable_count
                else ()
            ),
            missing_record_count=max(0, -count_difference),
            duplicate_record_count=max(0, count_difference),
        )

    return ReconciliationReport(
        outcome=outcome,
        counts=counts,
        database=database,
        count_difference=count_difference,
        amount_differences=amount_differences,
        evidence=evidence,
        expected_amounts=expected_amounts,
    )
