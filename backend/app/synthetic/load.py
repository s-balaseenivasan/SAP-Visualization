"""Load synthetic fixtures into a disposable development database.

Refuses to run against a protected database. That check is not a courtesy:
`sap_bench` holds the 1,392,252-row reconciliation reference, and writing
synthetic rows into it would destroy the only evidence the project has
that its financial handling is correct.
"""
from __future__ import annotations

import re
from typing import Any, Final

from app.db.migration_safety import PROTECTED_DATABASES
from app.synthetic.fbl1n import COLUMNS, SyntheticLineItem, generate

TABLE = "sap_synthetic.fbl1n_line_item_synthetic"

#: The same strict rule the query builder enforces: plain lowercase SQL
#: names only. Duplicated deliberately rather than imported, so the
#: fixture loader cannot be weakened by a change made for the query path.
_SAFE_IDENTIFIER: Final = re.compile(r"^[a-z][a-z0-9_]{0,62}$")


class ProtectedDatabaseError(RuntimeError):
    """Refused: the target database must never receive synthetic rows."""


def assert_disposable(database: str) -> None:
    if database in PROTECTED_DATABASES:
        raise ProtectedDatabaseError(
            f"refusing to load synthetic fixtures into protected database "
            f"{database!r}; synthetic rows must never mix with archive data"
        )


def insert_statement() -> str:
    """Parameterised INSERT over a validated identifier allow-list.

    Every VALUE is a bound `%s` placeholder - no datum is ever formatted
    into this string. The only interpolated text is the table name and
    the column names, and both are re-validated here against the same
    strict pattern the query builder uses, even though they come from a
    module constant rather than from input.

    That re-validation is the point. `COLUMNS` is trusted today; the
    check means it stays safe if someone later makes it configurable,
    and it turns the S608 suppression below from "we looked at it once"
    into an invariant the code enforces on every call.
    """
    for name in (*TABLE.split("."), *COLUMNS):
        if not _SAFE_IDENTIFIER.match(name):
            raise ValueError(
                f"refusing to build SQL with unsafe identifier {name!r}"
            )
    placeholders = ", ".join(["%s"] * len(COLUMNS))
    columns = ", ".join(COLUMNS)
    # S608: identifiers are validated against _SAFE_IDENTIFIER above and
    # every value is a bound placeholder. No datum reaches this string.
    head = f"INSERT INTO {TABLE} ({columns})"  # noqa: S608
    return f"{head} VALUES ({placeholders}) ON CONFLICT DO NOTHING"


def load(
    conn: Any,
    *,
    database: str,
    count: int = 500,
    seed: int = 20261205,
    rows: list[SyntheticLineItem] | None = None,
) -> int:
    """Insert synthetic rows. Returns the number generated."""
    assert_disposable(database)
    payload = rows if rows is not None else generate(count=count, seed=seed)
    with conn.cursor() as cur:
        cur.executemany(insert_statement(), [r.as_tuple() for r in payload])
    conn.commit()
    return len(payload)
