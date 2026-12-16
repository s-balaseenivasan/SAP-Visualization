"""Map database failures to the error taxonomy by SQLSTATE.

SQLSTATE is a stable, documented five-character code. Driver exception
CLASSES are also stable. Message TEXT is neither - it varies by server
version and locale, and may embed query fragments or identifiers.

So: SQLSTATE first, exception type second, and string matching only as a
last resort for a small set of connection failures that carry no SQLSTATE
because the connection never opened.
"""
from __future__ import annotations

from app.errors.taxonomy import AppError, Category

# PostgreSQL error codes. https://www.postgresql.org/docs/18/errcodes-appendix.html
SQLSTATE_MAP: dict[str, Category] = {
    # Class 08 - connection exception
    "08000": Category.DATABASE_UNAVAILABLE,
    "08003": Category.DATABASE_UNAVAILABLE,
    "08006": Category.DATABASE_UNAVAILABLE,
    "08001": Category.DATABASE_UNAVAILABLE,
    "08004": Category.DATABASE_UNAVAILABLE,
    "08007": Category.DATABASE_UNAVAILABLE,
    "08P01": Category.DATABASE_UNAVAILABLE,

    # Class 53 - insufficient resources
    "53000": Category.DATABASE_UNAVAILABLE,
    "53100": Category.DATABASE_UNAVAILABLE,   # disk full
    "53200": Category.DATABASE_UNAVAILABLE,   # out of memory
    "53300": Category.DATABASE_POOL_EXHAUSTED,  # too_many_connections
    "53400": Category.DATABASE_POOL_EXHAUSTED,

    # Class 57 - operator intervention
    "57014": Category.QUERY_TIMEOUT,          # query_canceled (statement_timeout)
    "57P01": Category.DATABASE_UNAVAILABLE,   # admin_shutdown
    "57P02": Category.DATABASE_UNAVAILABLE,   # crash_shutdown
    "57P03": Category.DATABASE_UNAVAILABLE,   # cannot_connect_now
    "57P05": Category.DATABASE_UNAVAILABLE,

    # Class 40 - transaction rollback
    "40001": Category.DEADLOCK_DETECTED,      # serialization_failure
    "40P01": Category.DEADLOCK_DETECTED,      # deadlock_detected

    # Class 22 - data exception (malformed UUID, date, numeric literal, etc.)
    "22P02": Category.SELECTION_INVALID,
    "22007": Category.SELECTION_INVALID,

    # Class 23 - integrity constraint violation
    "23000": Category.INTEGRITY_VIOLATION,
    "23502": Category.INTEGRITY_VIOLATION,
    "23503": Category.INTEGRITY_VIOLATION,
    "23505": Category.INTEGRITY_VIOLATION,
    "23514": Category.INTEGRITY_VIOLATION,

    # Class 25 - invalid transaction state
    "25006": Category.READ_ONLY_TRANSACTION,

    # Class 42 - syntax / access rule violation. A permission failure here
    # is a BUG or an attack, never something to explain to the user.
    "42501": Category.AUTHORIZATION_DENIED,   # insufficient_privilege
    "42P01": Category.INTERNAL_ERROR,         # undefined_table
    "42703": Category.INTERNAL_ERROR,         # undefined_column
    "42601": Category.INTERNAL_ERROR,         # syntax_error

    # Class 55 - object not in prerequisite state
    "55P03": Category.DEADLOCK_DETECTED,      # lock_not_available
    "55006": Category.DEADLOCK_DETECTED,      # object_in_use
}

# Connection-level failures that never reach the server and so carry no
# SQLSTATE. Matched on exception TYPE NAME, not message text.
CONNECTION_EXC_NAMES = frozenset({
    "OperationalError", "InterfaceError", "ConnectionDoesNotExist",
    "ConnectionFailure", "PoolTimeout", "TimeoutError",
})

POOL_EXC_NAMES = frozenset({"PoolTimeout", "PoolClosed"})


def sqlstate_of(exc: BaseException) -> str | None:
    """Extract SQLSTATE from a psycopg or SQLAlchemy exception."""
    # psycopg 3
    code = getattr(getattr(exc, "sqlstate", None), "__str__", lambda: None)()
    if isinstance(getattr(exc, "sqlstate", None), str):
        return exc.sqlstate  # type: ignore[attr-defined]
    # SQLAlchemy wraps the driver error
    orig = getattr(exc, "orig", None)
    if orig is not None:
        inner = getattr(orig, "sqlstate", None)
        if isinstance(inner, str):
            return inner
        pgcode = getattr(orig, "pgcode", None)
        if isinstance(pgcode, str):
            return pgcode
    pgcode = getattr(exc, "pgcode", None)
    if isinstance(pgcode, str):
        return pgcode
    return code if isinstance(code, str) else None


def is_user_cancellation(exc: BaseException) -> bool:
    """Distinguish a user-initiated cancel from a statement timeout.

    Both surface as SQLSTATE 57014, so the caller must tell us which it
    was by tagging the exception. Defaulting to 'timeout' is the safer
    guess: it tells the user to narrow their selection, whereas claiming
    'cancelled' when nobody cancelled is simply wrong.
    """
    return bool(getattr(exc, "user_cancelled", False))


def map_db_exception(exc: BaseException) -> AppError:
    """Map a database exception to an AppError. Never leaks driver text."""
    state = sqlstate_of(exc)

    if state == "57014":
        category = (Category.QUERY_CANCELLED if is_user_cancellation(exc)
                    else Category.QUERY_TIMEOUT)
        return AppError(category, cause=exc,
                        context={"sqlstate": state, "exc": type(exc).__name__})

    if state and state in SQLSTATE_MAP:
        return AppError(SQLSTATE_MAP[state], cause=exc,
                        context={"sqlstate": state, "exc": type(exc).__name__})

    if state:
        # Unknown SQLSTATE: classify by CLASS (first two characters).
        by_class = {
            "08": Category.DATABASE_UNAVAILABLE,
            "53": Category.DATABASE_UNAVAILABLE,
            "57": Category.DATABASE_UNAVAILABLE,
            "40": Category.DEADLOCK_DETECTED,
            "22": Category.SELECTION_INVALID,
            "23": Category.INTEGRITY_VIOLATION,
        }.get(state[:2])
        if by_class:
            return AppError(by_class, cause=exc,
                            context={"sqlstate": state, "exc": type(exc).__name__})

    name = type(exc).__name__
    if name in POOL_EXC_NAMES:
        return AppError(Category.DATABASE_POOL_EXHAUSTED, cause=exc,
                        context={"exc": name})
    if name in CONNECTION_EXC_NAMES:
        return AppError(Category.DATABASE_UNAVAILABLE, cause=exc,
                        context={"exc": name})

    return AppError(Category.INTERNAL_ERROR, cause=exc,
                    context={"exc": name, "sqlstate": state})
