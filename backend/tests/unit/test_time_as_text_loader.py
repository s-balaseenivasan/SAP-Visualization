"""SAP writes `24:00:00`; Python cannot hold it.

PostgreSQL accepts `24:00:00` as a valid `time` (end of day), but
`datetime.time` allows hours 0..23 only, so psycopg raises while
CONVERTING a value the database stored perfectly well:

    psycopg.DataError: can't parse time '24:00:00':
    hour must be in 0..23, not 24

served to the user as `500 GEN_500`.

MEASURED on production over all 277,296 COOIS rows (2026-12-08):
`outline_finish_time` holds it in **262,154** rows, `basic_finish_time` in
**185,037**, `scheduled_finish_time` in **35,308**. SAP's ordinary
end-of-day marker, not corruption - so most of a published dataset was
unreadable through the application.

The three fixes that alter the VALUE are each refused: `23:59:59` invents
a business fact, `00:00:00` moves the event to the wrong day, and NULL is
silent field loss on a populated column (CLAUDE.md: never silently
discard). Loading `time` AS TEXT changes nothing and keeps the archive's
own bytes.
"""
from __future__ import annotations

from app.db.session import _TimeAsTextLoader, configure_pooled_connection


class _FakeAdapters:
    def __init__(self) -> None:
        self.registered: list[tuple[str, type]] = []

    def register_loader(self, oid: str, loader: type) -> None:
        self.registered.append((oid, loader))


class _FakeConn:
    def __init__(self) -> None:
        self.adapters = _FakeAdapters()


def test_the_loader_returns_24_00_00_verbatim() -> None:
    """The whole point: the value survives unchanged."""
    assert _TimeAsTextLoader(0, None).load(b"24:00:00") == "24:00:00"


def test_the_loader_does_not_alter_an_ordinary_time() -> None:
    """A fix that mangles the other 99% is not a fix."""
    for value in (b"00:00:00", b"08:30:00", b"14:38:45", b"23:59:59"):
        assert _TimeAsTextLoader(0, None).load(value) == value.decode()


def test_configure_registers_the_time_loader() -> None:
    conn = _FakeConn()
    configure_pooled_connection(conn)
    assert ("time", _TimeAsTextLoader) in conn.adapters.registered


def test_only_time_is_overridden_never_timestamp() -> None:
    """`timestamp`/`timestamptz` MUST keep their native loaders: the
    archive's UTC-to-IST display rule (Q18) needs real datetimes, and
    loading them as text would silently disable that conversion."""
    conn = _FakeConn()
    configure_pooled_connection(conn)
    overridden = {oid for oid, _ in conn.adapters.registered}
    assert overridden == {"time"}, (
        f"configure_pooled_connection overrides {sorted(overridden)}; only "
        "'time' may be overridden"
    )


def test_the_pool_actually_uses_the_configure_hook() -> None:
    """A loader nothing installs is decoration. This pins that
    `pool_kwargs` wires it, so removing the hook fails here rather than
    silently restoring the 500."""
    from app.core.settings import DatabaseSettings
    from app.db.session import pool_kwargs

    kwargs = pool_kwargs(DatabaseSettings())
    assert kwargs.get("configure") is configure_pooled_connection
