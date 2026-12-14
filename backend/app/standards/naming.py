"""The single database naming standard, and its validator.

snake_case, singular tables, consistent audit columns, no ambiguous or
positional names. This module is the enforcement mechanism: a CI test runs
`naming_violations()` over `information_schema` so the standard fails a
build rather than existing only in a document.

The concrete defect that motivated the forbidden-pattern list: the Phase 0
benchmark table contains `usnam_p024`, `usnam_p037`, `lifnr_p028`,
`lifnr_p084`, `clr_status_p029`, `clr_status_p100`. The `_pNNN` suffix is the
*source CSV column number*, retained because the source has duplicate header
labels (R-11). Those names would surface verbatim in API responses and Excel
headers, where no finance user can interpret them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

#: snake_case, starting with a letter, max 63 bytes (PostgreSQL's limit).
_SNAKE: Final = re.compile(r"^[a-z][a-z0-9_]{0,62}$")

#: Patterns that must never appear in a production column name, with the
#: reason - because a validator that cannot explain itself gets disabled.
FORBIDDEN_COLUMN_PATTERNS: Final = (
    (
        re.compile(r"_p\d+$"),
        "positional suffix: encodes the source CSV column number rather than "
        "the field's meaning (R-11). Resolve the duplicate label with the "
        "extraction team and name it meaningfully.",
    ),
    (
        re.compile(r"^(tmp|temp|test|dummy|foo|bar|x|col)\d*$"),
        "placeholder name",
    ),
    (
        re.compile(r"__"),
        "double underscore in a column name",
    ),
)

#: Allowed despite matching a forbidden pattern, each justified in the data
#: dictionary. Kept explicit and short - an allow-list that grows without
#: review is how a standard dies.
#:
#: A broad "no trailing digits" rule was tried and REMOVED: it flagged
#: `sha256`, where the digits name an algorithm. The positional-suffix rule
#: already catches the real defect (`_pNNN`), so the broad rule only
#: produced false positives - and a validator that cries wolf gets switched
#: off, which is worse than not having it.
COLUMN_EXCEPTIONS: Final = frozenset({
    "amt_lc2",    # second local currency amount; basis documented
    "curr_lc2",   # second local currency code; basis documented
})

#: RLS/provisioning test fixtures created by Wave 1.3 migrations. They exist
#: to prove row-security works (R-52/R-53) and are not production tables, so
#: the production column standards do not apply to them. Named by the `t_`
#: prefix convention.
FIXTURE_TABLE_PREFIXES: Final = ("t_",)


def is_fixture_table(table: str) -> bool:
    """Whether a table is an RLS/provisioning test fixture, not production."""
    return isinstance(table, str) and table.startswith(FIXTURE_TABLE_PREFIXES)

#: Required on every table.
REQUIRED_AUDIT_COLUMNS: Final = ("created_at",)

#: Required on every fact table, for provenance.
REQUIRED_PROVENANCE_COLUMNS: Final = (
    "source_system",
    "t_code",
    "company_code",
    "dataset_id",
    "extraction_run_id",
)

#: Tables deliberately exempt from the production standard.
#:
#: `sap_bench` is frozen benchmark evidence (1,392,252 rows, sum
#: -1,091,062,891.25). Its naming defects are documented as known and
#: deliberately unmigrated: changing it would invalidate every measured
#: figure in benchmark-results.md.
EXEMPT_TABLES: Final = frozenset({
    "fi_line_item_flat",
    "fi_line_item_part",
    "fi_part_default",
})


@dataclass(frozen=True)
class NamingViolation:
    object_kind: str      # "table" | "column"
    schema: str
    table: str
    column: str | None
    rule: str
    detail: str

    def __str__(self) -> str:
        where = f"{self.schema}.{self.table}"
        if self.column:
            where += f".{self.column}"
        return f"[{self.rule}] {where}: {self.detail}"


def is_valid_table_name(name: str) -> bool:
    """snake_case and within PostgreSQL's identifier limit."""
    return bool(_SNAKE.match(name)) if isinstance(name, str) else False


def is_valid_column_name(name: str) -> bool:
    """snake_case and not matching a forbidden pattern."""
    if not isinstance(name, str) or not _SNAKE.match(name):
        return False
    if name in COLUMN_EXCEPTIONS:
        return True
    return not any(p.search(name) for p, _ in FORBIDDEN_COLUMN_PATTERNS)


def explain_column(name: str) -> str | None:
    """Why a column name is rejected, or None if it is fine."""
    if not isinstance(name, str):
        return "not a string"
    if not _SNAKE.match(name):
        return (
            "must be snake_case, start with a lowercase letter, and be at "
            "most 63 characters"
        )
    if name in COLUMN_EXCEPTIONS:
        return None
    for pattern, reason in FORBIDDEN_COLUMN_PATTERNS:
        if pattern.search(name):
            return reason
    return None


def naming_violations(
    rows: list[tuple[str, str, str]],
    *,
    exempt_tables: frozenset[str] = EXEMPT_TABLES,
) -> list[NamingViolation]:
    """Check (schema, table, column) triples against the standard.

    Takes rows rather than a connection so it is testable without a
    database, and so the CI job can feed it a plain `information_schema`
    query result.
    """
    out: list[NamingViolation] = []
    seen_tables: set[tuple[str, str]] = set()

    for schema, table, column in rows:
        if table in exempt_tables:
            continue

        if (schema, table) not in seen_tables:
            seen_tables.add((schema, table))
            if not is_valid_table_name(table):
                out.append(NamingViolation(
                    "table", schema, table, None, "TABLE_NAME",
                    "must be snake_case within 63 characters",
                ))
            if table.endswith("s") and not table.endswith("ss"):
                out.append(NamingViolation(
                    "table", schema, table, None, "TABLE_PLURAL",
                    "table names are singular (standards section 3.2)",
                ))

        reason = explain_column(column)
        if reason:
            out.append(NamingViolation(
                "column", schema, table, column, "COLUMN_NAME", reason,
            ))

    return out


def missing_audit_columns(
    table_columns: dict[tuple[str, str], set[str]],
    *,
    exempt_tables: frozenset[str] = EXEMPT_TABLES,
) -> list[NamingViolation]:
    """Tables lacking the required audit columns."""
    out: list[NamingViolation] = []
    for (schema, table), cols in sorted(table_columns.items()):
        if table in exempt_tables:
            continue
        for required in REQUIRED_AUDIT_COLUMNS:
            if required not in cols:
                out.append(NamingViolation(
                    "table", schema, table, None, "MISSING_AUDIT_COLUMN",
                    f"{required} is required on every table",
                ))
    return out
