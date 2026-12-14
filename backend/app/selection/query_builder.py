"""Metadata-driven, parameterised query builder for the selection engine.

Security invariants (architecture.md 6):
  I2  No SQL is ever built by string concatenation from user input.
  I3  Company code / source system enforced in the database (RLS).
  I8  Every query is bounded by a statement timeout.
  I9  No unbounded result set.

Identifiers come only from the registry and are re-validated against a
whitelist here, so a tampered configuration row still cannot inject SQL.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from app.columns.resolution import RegistryResolver, ResolutionError

from .modes import SelectionCriteria, SelectionMode, TCodeSelectionConfig

# Identifiers must be plain lowercase SQL names. Deliberately strict.
_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_SORT_DIR = {"asc", "desc"}


class UnsafeIdentifierError(ValueError):
    """Raised when a configured identifier fails whitelist validation."""


def _ident(name: str, kind: str) -> str:
    if not isinstance(name, str) or not _IDENT.match(name):
        raise UnsafeIdentifierError(f"Invalid {kind} identifier: {name!r}")
    return name


def _qualified_table(name: str) -> str:
    """Validate `table` or `schema.table`, each part by the SAME rule.

    Added when the synthetic pilot moved into its own `sap_synthetic`
    schema. The alternative - relaxing `_IDENT` to permit a dot - would
    have weakened the check for every identifier, including columns,
    where a dot is exactly how an injection escapes a table name.

    Splitting on the dot and validating both halves with the unchanged
    strict pattern keeps the guarantee: at most one dot, and each side is
    a plain lowercase SQL name. `a.b.c`, a leading dot and a trailing dot
    are all refused, because `str.split` yields a part that fails
    `_IDENT` in every one of those cases.
    """
    if not isinstance(name, str):
        raise UnsafeIdentifierError(f"Invalid table identifier: {name!r}")
    parts = name.split(".")
    if len(parts) > 2:
        raise UnsafeIdentifierError(
            f"Invalid table identifier: {name!r} (at most one qualifier)"
        )
    for part in parts:
        _ident(part, "table")
    return name


@dataclass
class BuiltQuery:
    sql: str
    params: dict[str, object]
    uses_partition_pruning: bool = False
    notes: list[str] = field(default_factory=list)


#: Server-side filter operators.
#:
#: A fixed vocabulary, not free SQL. The operator is looked up here and the
#: resulting fragment is built from a validated identifier plus a BOUND
#: parameter - a caller cannot contribute SQL text through either the
#: column or the value.
#:
#: `contains` is deliberately case-insensitive: a user filtering a vendor
#: name should not have to guess the archive's capitalisation. It compiles
#: to ILIKE with the wildcards added here rather than taken from the user,
#: so a value containing `%` is matched literally after escaping.
FILTER_OPERATORS: Final = frozenset({
    "eq", "ne", "gt", "gte", "lt", "lte", "contains", "contains_any", "starts_with",
    "in", "is_null", "is_not_null", "leading_code_in",
})

#: `leading_code_in` matches the FIRST whitespace-delimited token of a cell
#: exactly against a list. It exists for cells SAP delivers as "code  name"
#: in one value - ME2N's `vendor_or_supplying_plant` is `501134     Siemens
#: Gamesa ...`, measured as a numeric leading code in all 1,207,681 populated
#: rows - where `in` can never match and `starts_with` would let `5011`
#: match `501134`. Nothing is parsed out of the data or stored; the cell is
#: compared as delivered.
#:
#: `any_of` is BUILDER-INTERNAL and deliberately absent from
#: FILTER_OPERATORS, so no request can send it. Its value is a tuple of
#: condition groups, each a tuple of (column, comparator, constant); the
#: groups are OR-ed and the conditions inside one group AND-ed. The route
#: builds it from a report's FIXED status definitions (ME2N's PO status),
#: never from user text: the user picks a status key, the code supplies the
#: SQL shape, and every constant is bound.
INTERNAL_FILTER_OPERATORS: Final = frozenset({"any_of"})

_ANY_OF_COMPARATORS: Final = frozenset({"=", "<>", ">", ">=", "<", "<=", "~"})

#: Operators that take no value at all.
_NULLARY_OPERATORS: Final = frozenset({"is_null", "is_not_null"})


@dataclass(frozen=True)
class ColumnFilter:
    """One server-side filter on one already-projected column.

    `column` must be a column the query already selects. Filtering on a
    column the user cannot see would let them probe a blocked field - the
    Q20 vendor pair is exactly such a field - so the caller is required to
    validate membership before building the spec, and `build_select`
    re-checks it rather than trusting that it happened.
    """

    column: str
    operator: str
    value: object = None


class FilterNotPermittedError(ValueError):
    """A filter named a column the query does not project.

    Distinct from `UnsafeIdentifierError`: this is an authorisation and
    projection question, not an injection attempt. A blocked column must
    not become reachable through the filter parameter just because it is
    absent from the SELECT list.
    """


@dataclass(frozen=True)
class QuerySpec:
    """Everything the builder needs beyond the selection criteria."""

    table: str
    select_columns: tuple[str, ...]
    sort_columns: tuple[tuple[str, str], ...]   # (column, 'asc'|'desc')
    key_columns: tuple[str, ...]                # total ordering tiebreak
    page_size: int = 100
    cursor: tuple[object, ...] | None = None    # keyset pagination
    filters: tuple[ColumnFilter, ...] = ()      # server-side filtering

    #: The PUBLISHED dataset version a query may read, or None.
    #:
    #: None means "no version scoping", which is correct only for a
    #: table that has no provenance columns. Once a fact table carries
    #: `dataset_version_id` (migration 0020), leaving this None lets
    #: partially imported and superseded rows into a report - the exact
    #: thing D4's lifecycle exists to prevent. `build_select` and
    #: `build_totals` apply it identically, because a grid and a totals
    #: panel scoped differently is how a total describes rows that are
    #: not on screen.
    dataset_version_id: str | None = None

    #: Attachment states a row's DOCUMENT must be in (revision 0035), or
    #: empty for no attachment restriction. Values are
    #: `ATTACHMENT_STATES` members; the caller maps the API vocabulary.
    #: Applied by `build_select` and therefore by `build_totals`, which
    #: reuses its WHERE clause - a totals panel that ignored it would
    #: describe rows the grid filtered away (invariant I8).
    attachment_states: tuple[str, ...] = ()

    #: Fixed `(column, value)` equalities naming the dataset a row belongs
    #: to, for a table that holds more than one: ME2K's
    #: `(("t_code", "ME2K"), ("company_code", "6400"))`. Taken from the
    #: catalogue entry, never from request input, and bound.
    #:
    #: REDUNDANT with `dataset_version_id`, so it never narrows a result:
    #: a version belongs to exactly one dataset. It exists for the
    #: planner. The scope index is `(t_code, company_code, <date>)`, and
    #: without equality on its two leading columns PostgreSQL cannot read
    #: it in date order. Measured 2026-12-07 on purchasing.document_item
    #: (626,621 rows): January 2019 at plant 6400 took 840 ms walking the
    #: primary key and discarding 469,347 rows; with this scope and a
    #: `(purchase_order_date, fact_id)` keyset it took 0.4 ms, and the
    #: whole archive 0.3 ms instead of 1,100 ms.
    dataset_scope: tuple[tuple[str, str], ...] = ()


#: The four states of `financial_accounting.document_attachment_state`. Never merged:
#: NOT_DELIVERED is neither "with" nor "without" an attachment.
ATTACHMENT_STATES: Final = frozenset(
    {"FILE_AVAILABLE", "NOT_DELIVERED", "NONE_FOUND", "UNKNOWN"}
)

#: The FI tables that carry attachment evidence: one per FBL T-Code (revision 0061). The
#: former shared `financial_accounting.line_item` was dropped by revision 0065.
ATTACHMENT_EVIDENCE_TABLES: Final = tuple(
    f"financial_accounting.{t}" for t in ("fbl1n", "fbl3n", "fbl5n")
)


def _attachment_exists(table: str, document_column: str) -> str:
    # Called only at import, with the fixed names below - and still passed
    # through the builder's own identifier validators, so a future caller
    # cannot hand it anything else.
    table = _qualified_table(table)
    document_column = _ident(document_column, "column")
    # S608: fixed, validated identifiers only; the state list is bound.
    return (
        "EXISTS (SELECT 1 FROM financial_accounting.document_attachment_state das "  # noqa: S608
        f"WHERE das.line_item_version_id = {table}.dataset_version_id "
        f"AND das.company_code = {table}.company_code "
        f"AND das.accounting_document_number = {table}.{document_column} "
        f"AND das.fiscal_year = {table}.fiscal_year "
        "AND das.attachment_state = ANY(:attachment_states))"
    )


#: Table -> its EXISTS predicate. Constants built once from fixed names,
#: never from request input; the state list is a bound parameter.
#:
#: The evidence column `line_item_version_id` keeps its historical name: it holds the
#: published `dataset_version_id` of the documents' rows, which now live in these tables.
ATTACHMENT_EXISTS_BY_TABLE: Final[dict[str, str]] = {
    t: _attachment_exists(t, "accounting_document_number")
    for t in ATTACHMENT_EVIDENCE_TABLES
}


#: Table -> the column holding the accounting document number, for the
#: tables that carry attachment evidence. Same fixed names as above.
ATTACHMENT_DOCUMENT_COLUMN_BY_TABLE: Final[dict[str, str]] = dict.fromkeys(ATTACHMENT_EVIDENCE_TABLES, "accounting_document_number")


class SelectionColumnUnavailableError(ValueError):
    """A selection column could not be resolved from the registry.

    Deliberately distinct from `UnsafeIdentifierError`: an unresolvable
    concept is a configuration or approval problem (unapproved mapping,
    unprofiled dataset, column blocked pending a question), not an attempted
    injection. Collapsing the two would make a blocked column look like an
    attack and an attack look like a missing approval.
    """

    def __init__(self, kind: str, column_id: int, reason: str) -> None:
        super().__init__(
            f"{kind} (business_column_id={column_id}) cannot be resolved: "
            f"{reason}"
        )
        self.kind = kind
        self.column_id = column_id
        self.reason = reason


def _resolve_selection_column(
    *,
    resolver: RegistryResolver,
    dataset_id: str,
    column_id: int | None,
    kind: str,
) -> str:
    """A stable registry id -> a validated physical column name.

    A4: the selection configuration stores ids, so the physical name is
    resolved here, once, through the one registry entry point. The result is
    still passed through `_ident`, because defence in depth is the point of
    that check - a registry row is not trusted input either.
    """
    if column_id is None:
        raise SelectionColumnUnavailableError(kind, -1, "no column id configured")
    try:
        resolved = resolver.resolve(
            business_column_id=column_id, dataset_id=dataset_id
        )
    except ResolutionError as exc:
        raise SelectionColumnUnavailableError(
            kind, column_id, exc.refusal.value
        ) from exc
    return _ident(resolved.physical_column, kind)


def build_select(
    cfg: TCodeSelectionConfig,
    criteria: SelectionCriteria,
    spec: QuerySpec,
    *,
    resolver: RegistryResolver,
) -> BuiltQuery:
    """Build a parameterised SELECT for one transaction execution.

    `resolver` is required, not optional: without it the builder would have
    to fall back on a column name carried in the configuration, which is
    exactly the SAP-technical-name dependency A4 removes.
    """
    table = _qualified_table(spec.table)
    cols = [_ident(c, "column") for c in spec.select_columns]
    if not cols:
        raise ValueError("select_columns must not be empty")

    where: list[str] = []
    params: dict[str, object] = {}
    notes: list[str] = []
    pruning = False

    uses_date = criteria.mode in (SelectionMode.DATE_RANGE, SelectionMode.COMBINED)
    uses_fiscal = criteria.mode in (
        SelectionMode.FISCAL_PERIOD_RANGE, SelectionMode.COMBINED
    )

    # --- Mode A: date range, inclusive both boundaries ---
    if uses_date:
        date_col = _resolve_selection_column(
            resolver=resolver, dataset_id=cfg.dataset_id,
            column_id=cfg.business_date_column_id, kind="business date",
        )
        where.append(f"{date_col} BETWEEN :start_date AND :end_date")
        params["start_date"] = criteria.start_date
        params["end_date"] = criteria.end_date
        pruning = True  # partition key is the posting date (ADR-015)
        notes.append(f"date range on {date_col}; partition pruning expected")

    # --- Mode B: fiscal period range via monotonic composite key ---
    if uses_fiscal:
        fy_col = _resolve_selection_column(
            resolver=resolver, dataset_id=cfg.dataset_id,
            column_id=cfg.fiscal_year_column_id, kind="fiscal year",
        )
        pp_col = _resolve_selection_column(
            resolver=resolver, dataset_id=cfg.dataset_id,
            column_id=cfg.fiscal_period_column_id, kind="fiscal period",
        )
        # Single ordered BETWEEN. Independent year/period BETWEENs are wrong
        # for cross-year ranges - see docs/selection-engine.md 4.2.
        where.append(
            f"(({fy_col}::int * 100) + {pp_col}::int) "
            f"BETWEEN :fp_from AND :fp_to"
        )
        params["fp_from"] = criteria.fiscal_key_from
        params["fp_to"] = criteria.fiscal_key_to
        notes.append(
            f"fiscal range on composite ({fy_col}*100 + {pp_col}) "
            f"{criteria.fiscal_key_from}..{criteria.fiscal_key_to}"
        )

    if criteria.mode is SelectionMode.COMBINED:
        notes.append("combined mode: date AND fiscal conditions both applied")

    if criteria.mode is SelectionMode.NOTIFICATION_NUMBER:
        if not criteria.notification_number:
            raise ValueError("NC number is required")
        nc_col = _resolve_selection_column(
            resolver=resolver, dataset_id=cfg.dataset_id,
            column_id=cfg.notification_number_column_id, kind="notification number",
        )
        where.append(f"{nc_col} = :notification_number")
        params["notification_number"] = criteria.notification_number

    # --- published dataset version scope ---
    #
    # Applied BEFORE the user's filters and never derived from request
    # input: `dataset_version_id` comes from the publication ledger, so
    # a caller cannot widen its own scope by sending a filter. A row
    # belonging to an importing, failed or superseded version is not
    # "filtered out" here - it is outside the query's universe.
    if spec.dataset_version_id is not None:
        where.append("dataset_version_id = :dataset_version_id")
        params["dataset_version_id"] = spec.dataset_version_id
        notes.append("scoped to published dataset version")

    # --- the dataset's own (t_code, company_code), see QuerySpec ---
    for index, (column, value) in enumerate(spec.dataset_scope):
        name = f"scope_{index}"
        where.append(f"{_ident(column, 'scope column')} = :{name}")
        params[name] = value
    if spec.dataset_scope:
        notes.append("scoped to the dataset's own rows of a shared table")

    # --- attachment evidence (revision 0035) ---
    #
    # EXISTS on the document's verdict for the SAME published version.
    # It requires version scope: evidence is keyed to the line-item
    # version it was measured against, and without the version the join
    # could match a verdict about a different population. A row whose
    # document has NO verdict never matches any state - "no evidence" is
    # not "none found".
    if spec.attachment_states:
        unknown = set(spec.attachment_states) - ATTACHMENT_STATES
        if unknown:
            raise UnsafeIdentifierError(
                f"unknown attachment state(s): {sorted(unknown)}"
            )
        exists = ATTACHMENT_EXISTS_BY_TABLE.get(table)
        if spec.dataset_version_id is None or exists is None:
            raise ValueError(
                "an attachment filter needs a version-scoped query over "
                f"one of {sorted(ATTACHMENT_EXISTS_BY_TABLE)}"
            )
        where.append(exists)
        params["attachment_states"] = sorted(spec.attachment_states)
        notes.append(
            "attachment states " + ", ".join(sorted(spec.attachment_states))
        )

    # --- server-side filters, over projected columns only ---
    for index, flt in enumerate(spec.filters):
        fragment, bound = _filter_fragment(flt, index, spec.select_columns)
        where.append(fragment)
        params.update(bound)
        notes.append(f"filter {flt.column} {flt.operator}")

    # --- keyset pagination over a total ordering ---
    order_terms: list[str] = []
    for col, direction in spec.sort_columns:
        c = _ident(col, "sort column")
        d = direction.lower()
        if d not in _SORT_DIR:
            raise UnsafeIdentifierError(f"Invalid sort direction: {direction!r}")
        order_terms.append(f"{c} {d.upper()}")
    for col in spec.key_columns:
        c = _ident(col, "key column")
        if not any(t.startswith(f"{c} ") for t in order_terms):
            order_terms.append(f"{c} ASC")
    if not order_terms:
        raise ValueError("A total ordering is required for keyset pagination")

    if spec.cursor is not None:
        ordered_cols = [t.split(" ")[0] for t in order_terms]
        if len(spec.cursor) != len(ordered_cols):
            raise ValueError("cursor arity does not match ordering arity")
        descending = {t.split(" ")[0] for t in order_terms if t.endswith(" DESC")}
        if descending:
            raise ValueError(
                "Keyset cursors require a uniformly ascending ordering; "
                f"descending columns present: {sorted(descending)}"
            )
        if spec.sort_columns:
            # A USER sort column may hold NULLs, and a row comparison
            # `(a, b) > (x, y)` is NULL - not true - when any operand is,
            # so every row past a NULL would be skipped without an error.
            # The predicate is expanded instead, matching PostgreSQL's
            # ASC order, which places NULLs LAST.
            fragment, bound = _null_safe_keyset(ordered_cols, spec.cursor)
            where.append(fragment)
            params.update(bound)
        else:
            # Key columns only: all NOT NULL (verified 2026-12-06 on both
            # fact tables), so the row comparison is exact and index-friendly.
            lhs = ", ".join(ordered_cols)
            rhs = ", ".join(f":cur_{i}" for i in range(len(ordered_cols)))
            where.append(f"({lhs}) > ({rhs})")
            for i, v in enumerate(spec.cursor):
                params[f"cur_{i}"] = v

    if not 1 <= spec.page_size <= 1000:
        raise ValueError(f"page_size must be 1-1000, got {spec.page_size}")
    params["limit"] = spec.page_size

    sql = (
        f"SELECT {', '.join(cols)}\n"
        f"FROM {table}\n"
        f"WHERE {' AND '.join(where)}\n"
        f"ORDER BY {', '.join(order_terms)}\n"
        f"LIMIT :limit"
    )
    return BuiltQuery(sql, params, pruning, notes)


def ordering_columns(
    sort_columns: Sequence[tuple[str, str]], key_columns: Sequence[str]
) -> tuple[str, ...]:
    """The physical columns a query is ORDERED by, in order: the user's
    sort columns, then each key column not already among them.

    A keyset cursor must carry exactly these values. Measured 2026-12-06:
    the execute route built its cursor from the sort columns ALONE, so
    any sorted result answered page 2 with a 500 (`cursor arity does not
    match ordering arity`). Deriving both from this one function stops
    the two drifting apart again.
    """
    out = [col for col, _direction in sort_columns]
    out.extend(col for col in key_columns if col not in out)
    return tuple(out)


def _null_safe_keyset(
    columns: Sequence[str], values: Sequence[object]
) -> tuple[str, dict[str, object]]:
    """`(columns) > (values)` under ASC NULLS LAST, as a NULL-safe OR-chain.

    Row i of the chain: every earlier column EQUALS its cursor value (a
    NULL cursor value equals only NULL) and column i comes strictly AFTER
    its value - a larger value, or NULL, which sorts last. Nothing comes
    after a NULL cursor value, so that row of the chain is omitted.
    Every value is bound; only validated identifiers become SQL text.
    """
    params: dict[str, object] = {}
    disjuncts: list[str] = []
    for i, value in enumerate(values):
        if value is not None:
            params[f"cur_{i}"] = value
    for i, column in enumerate(columns):
        if values[i] is None:
            continue
        terms = [
            f"{columns[j]} IS NULL" if values[j] is None
            else f"{columns[j]} = :cur_{j}"
            for j in range(i)
        ]
        terms.append(f"({column} > :cur_{i} OR {column} IS NULL)")
        disjuncts.append("(" + " AND ".join(terms) + ")")
    if not disjuncts:
        return "FALSE", params
    return "(" + " OR ".join(disjuncts) + ")", params


#: `%` and `_` are LIKE wildcards. A user typing them means the literal
#: character, so they are escaped and an explicit ESCAPE clause is set.
def _escape_like(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def _filter_fragment(
    flt: ColumnFilter, index: int, projected: tuple[str, ...]
) -> tuple[str, dict[str, object]]:
    """One filter as a parameterised SQL fragment.

    Every path binds its value. The only text taken from the caller is the
    column name, which is validated as an identifier AND required to be one
    the query already projects - so a filter cannot reach a column the
    projection deliberately withheld.
    """
    if flt.operator == "record_attachment":
        from app.attachments.record_filter import RecordAttachmentFilter

        if not isinstance(flt.value, RecordAttachmentFilter):
            raise ValueError("Invalid record attachment predicate")
        return f"({flt.value.sql})", flt.value.params
    if flt.operator == "any_of":
        return _any_of_fragment(flt, index, projected)
    if flt.operator not in FILTER_OPERATORS:
        raise ValueError(
            f"unsupported filter operator {flt.operator!r}; "
            f"supported: {sorted(FILTER_OPERATORS)}"
        )
    if flt.column not in projected:
        raise FilterNotPermittedError(
            f"cannot filter on {flt.column!r}: it is not projected by this "
            "query. A column withheld from the output must not be "
            "reachable through a filter."
        )
    col = _ident(flt.column, "filter column")
    name = f"flt_{index}"

    if flt.operator in _NULLARY_OPERATORS:
        null_sql = "IS NULL" if flt.operator == "is_null" else "IS NOT NULL"
        return f"{col} {null_sql}", {}

    if flt.operator == "in":
        values = flt.value
        if not isinstance(values, (list, tuple)) or not values:
            raise ValueError("the 'in' filter requires a non-empty list")
        if len(values) > 1000:
            raise ValueError(
                f"'in' filter accepts at most 1000 values, got {len(values)}"
            )
        # ANY(:param) binds the whole list as one array parameter, so the
        # statement text does not grow with the number of values and the
        # plan is cacheable.
        return f"{col} = ANY(:{name})", {name: list(values)}

    if flt.operator == "leading_code_in":
        codes = flt.value
        if (
            not isinstance(codes, (list, tuple)) or not codes
            or not all(isinstance(v, str) and v and not v.isspace() for v in codes)
        ):
            raise ValueError("'leading_code_in' requires a non-empty list of codes")
        if len(codes) > 1000:
            raise ValueError(
                f"'leading_code_in' accepts at most 1000 values, got {len(codes)}"
            )
        # split_part on a single space: the code is followed by one or more
        # spaces, so the first part is exactly the code.
        return (
            f"split_part(ltrim({col}::text), ' ', 1) = ANY(:{name})",
            {name: [v.strip() for v in codes]},
        )

    if flt.operator in ("contains", "starts_with"):
        if not isinstance(flt.value, str):
            raise ValueError(f"{flt.operator!r} requires a string value")
        escaped = _escape_like(flt.value)
        pattern = f"%{escaped}%" if flt.operator == "contains" else f"{escaped}%"
        return f"{col}::text ILIKE :{name} ESCAPE '\\'", {name: pattern}

    if flt.operator == "contains_any":
        values = flt.value
        if (
            not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 1000
            or not all(isinstance(value, str) and value.strip() for value in values)
        ):
            raise ValueError("'contains_any' accepts a list of 1 to 1000 text values")
        # ILIKE ANY uses PostgreSQL's default backslash escape.
        return f"{col}::text ILIKE ANY(:{name})", {name: [f"%{_escape_like(value)}%" for value in values]}

    comparison = {"eq": "=", "ne": "<>", "gt": ">", "gte": ">=",
                  "lt": "<", "lte": "<="}[flt.operator]
    return f"{col} {comparison} :{name}", {name: flt.value}


def _any_of_fragment(
    flt: ColumnFilter, index: int, projected: tuple[str, ...]
) -> tuple[str, dict[str, object]]:
    """OR of AND-groups of (column, comparator, constant), all bound.

    Every column must be projected, exactly as for a plain filter, and the
    comparator comes from a closed set, so the only text in the fragment is
    validated identifiers and fixed operators.
    """
    groups = flt.value
    if not isinstance(groups, (list, tuple)) or not groups:
        raise ValueError("'any_of' requires at least one condition group")
    params: dict[str, object] = {}
    ors: list[str] = []
    for g, group in enumerate(groups):
        if not isinstance(group, (list, tuple)) or not group:
            raise ValueError("an 'any_of' group must hold at least one condition")
        ands: list[str] = []
        for k, cond in enumerate(group):
            column, comparator, constant = cond
            if column not in projected:
                raise FilterNotPermittedError(
                    f"cannot filter on {column!r}: it is not projected by this query."
                )
            if comparator not in _ANY_OF_COMPARATORS:
                raise ValueError(f"unsupported comparator {comparator!r}")
            if isinstance(constant, bool) or not isinstance(constant, (int, Decimal, str)):
                raise ValueError("an 'any_of' constant must be an integer, Decimal or text")
            pname = f"flt_{index}_{g}_{k}"
            ands.append(f"{_ident(column, 'filter column')} {comparator} :{pname}")
            params[pname] = constant
        ors.append("(" + " AND ".join(ands) + ")")
    return "(" + " OR ".join(ors) + ")", params


def build_totals(
    cfg: TCodeSelectionConfig,
    criteria: SelectionCriteria,
    *,
    table: str,
    amount_column: str | None,
    currency_column: str | None,
    resolver: RegistryResolver,
    filters: tuple[ColumnFilter, ...] = (),
    projected: Sequence[str] = (),
    dataset_version_id: str | None = None,
    attachment_states: tuple[str, ...] = (),
    dataset_scope: tuple[tuple[str, str], ...] = (),
) -> BuiltQuery:
    """Count the complete filtered set, with monetary totals when configured.

    Invariant I4: no aggregate ever mixes currencies.
    Invariant I7: totals cover the whole authorised filtered set, not a page.
    Invariant I8: the totals cover **exactly** the rows the grid shows.

    I8 is here because it was broken. `filters` was added to
    `build_select` without being added here, and measured against
    `sap_provision_test` on 2026-12-05 the grid showed **101** rows under
    `transaction_currency_code = 'INR'` while the totals panel reported
    **400** rows across four currencies - three of which had no row on
    screen. A financial report whose totals disagree with its own rows is
    worse than one with no totals, so the same filters MUST reach both.

    `projected` is required whenever `filters` is non-empty: a filter may
    only name a column the query projects, and the totals query must
    apply the identical restriction or it would become a way to filter on
    a withheld column (Q20's vendor pair) and read the result out of an
    aggregate.
    """
    if (amount_column is None) != (currency_column is None):
        raise ValueError("Monetary totals require both an amount and a currency column")
    base = build_select(
        cfg, criteria,
        QuerySpec(
            table=table,
            select_columns=tuple(projected) or (amount_column or "fact_id",),
            sort_columns=(),
            key_columns=(currency_column or "fact_id",),
            page_size=1,
            filters=filters,
            # Forwarded, not re-derived: a totals panel scoped to a
            # different version than the grid would report a total over
            # rows the user cannot see (invariant I8, extended to
            # version scope).
            dataset_version_id=dataset_version_id,
            # Forwarded for the same reason as the version: the totals
            # must cover exactly the documents the grid shows.
            attachment_states=attachment_states,
            # Forwarded with the version scope, so the grid and the
            # totals read the same rows by the same plan shape.
            dataset_scope=dataset_scope,
        ),
        resolver=resolver,
    )
    where_clause = base.sql.split("WHERE", 1)[1].split("ORDER BY", 1)[0].strip()
    tbl = _qualified_table(table)
    params = {k: v for k, v in base.params.items()
              if not k.startswith("cur_") and k != "limit"}
    if amount_column is None or currency_column is None:
        return BuiltQuery(
            f"SELECT NULL, count(*) AS row_count, NULL FROM {tbl} WHERE {where_clause}",  # noqa: S608
            params, base.uses_partition_pruning, ["row count over full filtered set"],
        )
    amt = _ident(amount_column, "amount column")
    cur = _ident(currency_column, "currency column")
    sql = (
        f"SELECT {cur} AS currency, count(*) AS row_count, sum({amt}) AS total\n"
        f"FROM {tbl}\n"
        f"WHERE {where_clause}\n"
        f"GROUP BY {cur}\n"
        f"ORDER BY {cur}"
    )
    return BuiltQuery(sql, params, base.uses_partition_pruning,
                      ["per-currency totals over full filtered set"])


def build_quantity_totals(
    cfg: TCodeSelectionConfig,
    criteria: SelectionCriteria,
    *,
    table: str,
    unit_column: str,
    quantity_columns: Sequence[str],
    resolver: RegistryResolver,
    filters: tuple[ColumnFilter, ...] = (),
    projected: Sequence[str] = (),
    dataset_version_id: str | None = None,
    attachment_states: tuple[str, ...] = (),
    dataset_scope: tuple[tuple[str, str], ...] = (),
) -> BuiltQuery:
    """Quantity totals over the COMPLETE filtered set, grouped per UNIT.

    The quantity counterpart of `build_totals`, under the same three
    invariants: a total never mixes units (as an amount never mixes
    currencies - 10 KG and 10 EA are not 20 of anything), it covers the
    whole filtered set, and it covers exactly the grid's rows, because the
    WHERE clause is `build_select`'s own (I8).

    Rows with NO unit are a group of their own (`GROUP BY` keeps NULL),
    ordered last. ZFI114_6400 has 130,986 of them carrying quantities; to
    drop them would make the totals disagree with the grid, and to add them
    to any unit would invent one.

    Columns are `unit, row_count, sum(q1), sum(q2), ...` in the order of
    `quantity_columns`, so `row_count` is the second column exactly as in
    `build_totals` and a caller counting rows reads either shape alike.
    """
    if not quantity_columns:
        raise ValueError("quantity totals need at least one quantity column")
    base = build_select(
        cfg, criteria,
        QuerySpec(
            table=table,
            select_columns=tuple(projected) or (unit_column, *quantity_columns),
            sort_columns=(),
            key_columns=(unit_column,),
            page_size=1,
            filters=filters,
            dataset_version_id=dataset_version_id,
            attachment_states=attachment_states,
            # Forwarded with the version scope, so the grid and the
            # totals read the same rows by the same plan shape.
            dataset_scope=dataset_scope,
        ),
        resolver=resolver,
    )
    where_clause = base.sql.split("WHERE", 1)[1].split("ORDER BY", 1)[0].strip()
    unit = _ident(unit_column, "unit column")
    sums = ", ".join(
        f"sum({_ident(q, 'quantity column')}) AS {_ident(q, 'quantity column')}"
        for q in quantity_columns
    )
    tbl = _qualified_table(table)
    params = {k: v for k, v in base.params.items()
              if not k.startswith("cur_") and k != "limit"}
    sql = (
        f"SELECT {unit} AS unit, count(*) AS row_count, {sums}\n"
        f"FROM {tbl}\n"
        f"WHERE {where_clause}\n"
        f"GROUP BY {unit}\n"
        f"ORDER BY {unit} NULLS LAST"
    )
    return BuiltQuery(sql, params, base.uses_partition_pruning,
                      ["per-unit quantity totals over full filtered set"])


def build_attachment_counts(
    cfg: TCodeSelectionConfig,
    criteria: SelectionCriteria,
    *,
    table: str,
    resolver: RegistryResolver,
    dataset_version_id: str,
    filters: tuple[ColumnFilter, ...] = (),
    projected: Sequence[str] = (),
) -> BuiltQuery:
    """Documents per attachment state, over the CURRENT selection.

    Owner, 2026-12-07: *"particular period data filter that time count not
    change still old count show"*. The Attachments menu counted every
    document of the published version, so over a 2019 selection of
    FBL1N@1885 it offered "With attachment 286" while every one of those
    286 was posted 2022-2024 and the grid, correctly, came back empty.

    Same rule as `build_totals` (I8): the WHERE clause is taken from
    `build_select` with the grid's own criteria, version and column
    filters, so the menu counts documents among exactly the rows the grid
    would show. The ONE thing left out is the attachment filter itself -
    the count beside "With attachment" must say what choosing it WOULD
    give, not be zero because "Without" is in force.

    Documents, not line items: attachments belong to the document, so a
    document with 12 matching line items counts once.
    """
    doc = ATTACHMENT_DOCUMENT_COLUMN_BY_TABLE.get(_qualified_table(table))
    if doc is None:
        raise ValueError(
            f"{table!r} carries no attachment evidence; one of "
            f"{sorted(ATTACHMENT_DOCUMENT_COLUMN_BY_TABLE)} is required"
        )
    base = build_select(
        cfg, criteria,
        QuerySpec(
            table=table,
            select_columns=tuple(projected) or (doc,),
            sort_columns=(),
            key_columns=(doc,),
            page_size=1,
            filters=filters,
            dataset_version_id=dataset_version_id,
            attachment_states=(),
        ),
        resolver=resolver,
    )
    where_clause = base.sql.split("WHERE", 1)[1].split("ORDER BY", 1)[0].strip()
    tbl = _qualified_table(table)
    doc_col = _ident(doc, "column")
    params = {k: v for k, v in base.params.items()
              if not k.startswith("cur_") and k != "limit"}
    # The inner WHERE's column names are unqualified; inside the derived
    # table they resolve to `tbl`, its only FROM item.
    # S608: `doc_col` and `tbl` passed `_ident`/`_qualified_table`, and
    # `where_clause` is `build_select`'s own output, whose values are all
    # bound parameters - the same construction `build_totals` uses.
    sql = (
        "SELECT das.attachment_state, das.evidence_basis, das.evidence_scope, "  # noqa: S608
        "count(*) AS documents\n"
        "FROM financial_accounting.document_attachment_state das\n"
        f"JOIN (SELECT DISTINCT company_code, {doc_col} AS document_number, "
        f"fiscal_year FROM {tbl} WHERE {where_clause}) d\n"
        "  ON das.company_code = d.company_code\n"
        " AND das.accounting_document_number = d.document_number\n"
        " AND das.fiscal_year = d.fiscal_year\n"
        "WHERE das.line_item_version_id = :dataset_version_id\n"
        "GROUP BY 1, 2, 3\n"
        "ORDER BY 1, 2, 3"
    )
    return BuiltQuery(sql, params, base.uses_partition_pruning,
                      ["attachment documents per state over the selection"])
