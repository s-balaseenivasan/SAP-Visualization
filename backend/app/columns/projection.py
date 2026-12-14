"""Registry-driven projection: which columns a dataset may expose, and why not.

This module exists because of a consolidation, and the reason is worth
recording. Wave 5.3 introduced `app/columns/query_builder.py`, which built
SQL itself - duplicating `app/selection/query_builder.py` and giving the
project two `BuiltQuery` types and two notions of a query. That breaks the
governing rule (one application = one standard), so SQL construction now
lives in exactly one place: `app.selection.query_builder`.

Comparing the two, the selection builder was the better one and is kept:

* it enforces a *total ordering* before allowing keyset pagination;
* it refuses a descending keyset cursor, which silently skips or repeats
  rows when the ordering is not uniformly ascending;
* it reports partition pruning;
* it leaves company-code scoping to RLS session variables
  (`app.company_codes`, set via `set_config` in `app/db/session.py`) rather
  than emitting a predicate. That is strictly stronger: a forgotten
  predicate leaks, whereas fail-closed RLS applies unconditionally.

What the Wave 5.3 module contributed, and what survives here, is the part
the selection builder does not do: resolving *stable registry identifiers*
into physical columns, and reporting what had to be left out. A report that
cannot be complete must say so rather than quietly shortening itself.

So: this module decides WHICH columns; `app.selection.query_builder` decides
HOW to query them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.columns.resolution import (
    RegistryResolver,
    ResolutionError,
    ResolvedColumn,
)


@dataclass(frozen=True)
class Projection:
    """The column set for one dataset retrieval, plus its honest gaps.

    `columns` feeds `QuerySpec.select_columns`. `omitted` is not a
    diagnostic afterthought - it is the evidence that lets a caller refuse
    to label an output "complete".
    """

    dataset_id: str
    columns: tuple[str, ...]
    #: Business names, in the same order as `columns`, for export and UI
    #: headers. Never SAP technical names (Q17).
    headers: tuple[str, ...]
    #: (business_name, refusal_reason) for every column that could not be
    #: included.
    omitted: tuple[tuple[str, str], ...] = field(default=())

    @property
    def is_complete(self) -> bool:
        return not self.omitted

    def completeness_note(self) -> str | None:
        """Text a report must carry when it is not complete."""
        if self.is_complete:
            return None
        names = ", ".join(n for n, _ in self.omitted)
        return (
            f"This output is NOT a complete {self.dataset_id} report. "
            f"Columns omitted: {names}. "
            f"See the dataset's mapping readiness report."
        )


def build_projection(
    *,
    resolver: RegistryResolver,
    dataset_id: str,
    requested: tuple[str, ...],
    required: tuple[str, ...] = (),
) -> Projection:
    """Resolve requested business names into physical columns.

    Pulls in a currency or quantity basis column automatically: an amount
    must never travel without its currency, nor a quantity without its
    unit. Deduplicates, because a column appearing twice in the SELECT
    becomes a duplicated export header.

    A requested column that cannot be resolved is REPORTED in `omitted`,
    never silently dropped. A `required` column that was never requested is
    also reported - otherwise a mandatory field vanishes without trace.
    """
    physical: list[str] = []
    headers: list[str] = []
    omitted: list[tuple[str, str]] = []

    def _add(col: ResolvedColumn) -> None:
        if col.physical_column in physical:
            return
        physical.append(col.physical_column)
        headers.append(col.canonical_name)

    for name in requested:
        try:
            col = resolver.resolve_by_name(
                canonical_name=name, dataset_id=dataset_id
            )
        except ResolutionError as exc:
            omitted.append((name, exc.refusal.value))
            continue
        _add(col)
        for basis in (col.currency_basis_column, col.quantity_basis_column):
            if not basis:
                continue
            try:
                _add(
                    resolver.resolve_by_name(
                        canonical_name=basis, dataset_id=dataset_id
                    )
                )
            except ResolutionError as exc:
                # A basis column that cannot be resolved is a correctness
                # problem, not a cosmetic one: the amount or quantity would
                # be presented without its unit.
                omitted.append((basis, exc.refusal.value))

    for name in required:
        if name not in requested:
            omitted.append((name, "MANDATORY_COLUMN_NOT_REQUESTED"))

    return Projection(
        dataset_id=dataset_id,
        columns=tuple(physical),
        headers=tuple(headers),
        omitted=tuple(omitted),
    )
