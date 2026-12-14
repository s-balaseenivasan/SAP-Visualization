"""The single pagination standard: keyset only.

`OFFSET` is forbidden for deep pages - measured 35x slower than keyset
during Phase 0 benchmarking, on a dataset two orders of magnitude smaller
than the production target.

Keyset pagination has a correctness precondition that OFFSET does not: the
sort must be a TOTAL ordering. With a partial ordering, rows that compare
equal can be silently skipped or repeated across pages, which in a financial
archive means a report that quietly omits records.
"""
from __future__ import annotations

from typing import Final

DEFAULT_PAGE_SIZE: Final = 100
MIN_PAGE_SIZE: Final = 1
MAX_PAGE_SIZE: Final = 1000


class PaginationStandardError(ValueError):
    """A pagination request violated the application standard."""


def validate_page_size(value: object | None) -> int:
    """Clamp-free validation: an out-of-range size is an error.

    Silently clamping 5000 to 1000 means the caller believes it received
    everything. Rejecting makes the limit visible.
    """
    if value is None:
        return DEFAULT_PAGE_SIZE
    if isinstance(value, bool) or not isinstance(value, int):
        raise PaginationStandardError(
            f"page_size must be an integer; got {value!r}"
        )
    if not MIN_PAGE_SIZE <= value <= MAX_PAGE_SIZE:
        raise PaginationStandardError(
            f"page_size must be {MIN_PAGE_SIZE}-{MAX_PAGE_SIZE}; got {value}"
        )
    return value


def validate_sort_is_total(
    sort_columns: list[str], unique_columns: list[str]
) -> None:
    """Refuse a sort that is not a total ordering.

    `sort_columns` must end with enough columns to be unique per row - in
    practice the table's key. Otherwise keyset paging skips or repeats rows
    that tie on the sort key, and nothing in the output reveals it.
    """
    if not sort_columns:
        raise PaginationStandardError("a sort order is required")
    if not unique_columns:
        raise PaginationStandardError(
            "cannot verify a total ordering without the table's unique key"
        )
    if not set(unique_columns).issubset(set(sort_columns)):
        missing = [c for c in unique_columns if c not in sort_columns]
        raise PaginationStandardError(
            f"sort is not a total ordering: append {missing} so ties cannot "
            f"cause keyset pagination to skip or repeat rows"
        )


def pagination_meta(
    *, page_size: int, next_cursor: str | None, has_more: bool
) -> dict[str, object]:
    """The `meta.pagination` block. `has_more` is explicit, never inferred.

    Inferring "more pages" from a full page is wrong exactly once per query -
    on the final page, when the row count happens to be a multiple of the
    page size - and that is the case users notice.
    """
    return {
        "page_size": page_size,
        "next_cursor": next_cursor,
        "has_more": has_more,
    }
