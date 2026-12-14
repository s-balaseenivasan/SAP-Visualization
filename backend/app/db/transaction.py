"""Transaction and connection-safety helpers.

A connection returned to the pool while still inside a failed transaction
poisons the next borrower: every statement fails with
"current transaction is aborted". Rollback is therefore unconditional in
a `finally`, not best-effort in an `except`.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.errors.db_mapping import map_db_exception
from app.errors.taxonomy import AppError

_log = logging.getLogger(__name__)


class ConnectionState:
    """Observable outcome, so tests can assert pool safety."""

    def __init__(self) -> None:
        self.committed = False
        self.rolled_back = False
        self.returned_clean = False


@contextmanager
def transaction(conn: Any, *, state: ConnectionState | None = None) -> Iterator[Any]:
    """Run a unit of work, guaranteeing rollback and a clean connection.

    On any exception the transaction is rolled back and a database error
    is translated to an AppError before propagating, so callers never see
    a raw driver exception.
    """
    st = state or ConnectionState()
    try:
        yield conn
        conn.commit()
        st.committed = True
    except BaseException as exc:
        try:
            conn.rollback()
            st.rolled_back = True
        except Exception:
            # A connection too broken to roll back must not be reused.
            st.rolled_back = False
            _discard(conn)
            raise
        if isinstance(exc, AppError):
            raise
        if not isinstance(exc, Exception):
            # BaseException is caught so that rollback always runs, but
            # control-flow exceptions (KeyboardInterrupt, SystemExit,
            # asyncio.CancelledError) are not faults to be translated.
            # Mapping them would report an operator's Ctrl-C, or a normal
            # shutdown, as GEN_500 "Unexpected error".
            raise
        mapped = map_db_exception(exc)
        if mapped.category.value.startswith("DB_") or mapped.category.value == "GEN_500":
            raise mapped from exc
        raise
    finally:
        st.returned_clean = st.committed or st.rolled_back


def _discard(conn: Any) -> None:
    """Mark a connection unusable so the pool does not hand it out again.

    A failure here is deliberately not raised: `_discard` runs while an
    original exception is already propagating, and replacing that exception
    with a cleanup error would hide the actual fault. It is logged rather
    than swallowed, because a connection that cannot even be closed is a
    pool-exhaustion signal worth seeing.
    """
    for attr in ("close", "discard"):
        fn = getattr(conn, attr, None)
        if callable(fn):
            try:
                fn()
            except Exception as cleanup_exc:  # noqa: BLE001 - see docstring
                _log.warning(
                    "connection discard via %s() failed: %s",
                    attr, type(cleanup_exc).__name__,
                )
            return


@contextmanager
def cancellable_query(conn: Any) -> Iterator[Any]:
    """Tag a user-initiated cancellation so 57014 maps to DB_004, not DB_003.

    Both a statement timeout and a user cancel raise SQLSTATE 57014. Only
    the caller knows which happened.
    """
    try:
        yield conn
    except BaseException as exc:
        if getattr(exc, "sqlstate", None) == "57014":
            exc.user_cancelled = True   # type: ignore[attr-defined]
        raise
