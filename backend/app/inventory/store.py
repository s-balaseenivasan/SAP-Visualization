"""Durable, resumable inventory storage (Wave B1/B3).

Owner instruction 2026-12-05:

    "Store the inventory and integrity metadata outside the protected
     source directories."
    "Do not make the entire archive inventory a single large in-memory
     object."

Both are honoured by using SQLite in a path the caller chooses, and by
never holding more than one row at a time in the write path. A 232,172-row
inventory with full metadata is a few hundred MB as Python objects and a
fraction of that on disk; SQLite also gives us the two things a JSON file
cannot - an atomic resumable checkpoint and an index to resume FROM.

WHY SQLITE AND NOT POSTGRESQL

The inventory describes the archive, not the business data. Putting it in
PostgreSQL would make the archive scan depend on the database being up,
RLS being configured and a migration having run - none of which is true
when someone first points this at a 312 GB folder. It is also written
once and read by one process, which is exactly SQLite's case. The import
engine (Phase C) writes to PostgreSQL; this does not.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from app.inventory.records import FileRecord

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory_run (
    run_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_utc     TEXT NOT NULL,
    finished_utc    TEXT,
    archive_root    TEXT NOT NULL,
    schema_version  INTEGER NOT NULL,
    status          TEXT NOT NULL,
    note            TEXT
);

CREATE TABLE IF NOT EXISTS file_record (
    relative_path           TEXT PRIMARY KEY,
    file_name               TEXT NOT NULL,
    extension               TEXT NOT NULL,
    size_bytes              INTEGER NOT NULL,
    modified_utc            TEXT NOT NULL,
    t_code                  TEXT,
    t_code_verification     TEXT NOT NULL,
    source_system           TEXT,
    company_code            TEXT,
    company_verification    TEXT NOT NULL,
    logical_dataset         TEXT,
    extraction_run          TEXT,
    coverage_note           TEXT,
    file_class              TEXT NOT NULL,
    classification_reason   TEXT NOT NULL,
    processing_status       TEXT NOT NULL,
    authoritative_status    TEXT NOT NULL,
    authoritative_reason    TEXT NOT NULL,
    integrity_status        TEXT NOT NULL,
    sha256                  TEXT,
    verification_method     TEXT NOT NULL,
    verified_at_utc         TEXT,
    duplicate_of            TEXT,
    first_seen_run          INTEGER,
    last_seen_run           INTEGER
);

-- Resume needs to find unhashed files fast; a scan of 232k rows per
-- resume would make an interrupted job expensive to restart.
CREATE INDEX IF NOT EXISTS ix_file_integrity
    ON file_record (integrity_status);
CREATE INDEX IF NOT EXISTS ix_file_class
    ON file_record (file_class);
CREATE INDEX IF NOT EXISTS ix_file_dataset
    ON file_record (logical_dataset);
-- Duplicate-content detection is a GROUP BY on this.
CREATE INDEX IF NOT EXISTS ix_file_sha
    ON file_record (sha256);

CREATE TABLE IF NOT EXISTS checkpoint (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);
"""

_COLUMNS = (
    "relative_path", "file_name", "extension", "size_bytes", "modified_utc",
    "t_code", "t_code_verification", "source_system", "company_code",
    "company_verification", "logical_dataset", "extraction_run",
    "coverage_note", "file_class", "classification_reason",
    "processing_status", "authoritative_status", "authoritative_reason",
    "integrity_status", "sha256", "verification_method", "verified_at_utc",
    "duplicate_of",
)


#: The upsert, assembled ONCE at import time from `_COLUMNS`.
#:
#: Built here rather than per call for two reasons. It is the same string
#: on every one of 232,172 inserts, so rebuilding it is pure waste; and
#: no caller input reaches it - every fragment comes from the module-level
#: `_COLUMNS` tuple - so there is no interpolation of untrusted data to
#: audit. Values are bound as parameters, as they must be.
_UPSERT_SQL: Final[str] = (
    "INSERT INTO file_record ("  # noqa: S608 - built from _COLUMNS only
    + ",".join(_COLUMNS)
    + ", first_seen_run, last_seen_run) VALUES ("
    + ",".join("?" for _ in _COLUMNS)
    + ", ?, ?) ON CONFLICT(relative_path) DO UPDATE SET "
    + ",".join(
        f"{c}=excluded.{c}"
        for c in _COLUMNS
        # These four carry INTEGRITY EVIDENCE and are handled below, not
        # overwritten. Found by a test: listing `integrity_status` here
        # meant a cheap metadata re-scan reset seven hashed files back to
        # `catalogued`, destroying the evidence while keeping the hash
        # column - so `is_integrity_verified` went false and the archive
        # looked unverified again. Re-running a safe, read-only scan must
        # never cost integrity evidence.
        if c not in (
            "relative_path", "sha256", "verified_at_utc",
            "integrity_status", "verification_method",
        )
    )
    + ", sha256=COALESCE(excluded.sha256, file_record.sha256)"
    + ", verified_at_utc=COALESCE(excluded.verified_at_utc,"
      " file_record.verified_at_utc)"
    # Keep the recorded status when a hash exists; otherwise take the
    # incoming one, so a newly discovered file still gets `catalogued`
    # and a `missing` file that reappears is re-evaluated.
    + ", integrity_status=CASE WHEN file_record.sha256 IS NOT NULL"
      " THEN file_record.integrity_status ELSE excluded.integrity_status END"
    + ", verification_method=CASE WHEN file_record.sha256 IS NOT NULL"
      " THEN file_record.verification_method"
      " ELSE excluded.verification_method END"
    + ", last_seen_run=excluded.last_seen_run"
)

#: Pre-built aggregate statements, one per groupable column.
#:
#: Written out rather than generated because SQLite cannot parameterise
#: an identifier: a generated statement would mean interpolation, and a
#: whitelist a reader has to go and check. These are literals, so there
#: is no injection surface to reason about at all.
_COUNT_SQL: Final[dict[str, str]] = {
    col: (
        f"SELECT COALESCE({col},'(none)') AS k, count(*) AS n "  # noqa: S608
        "FROM file_record GROUP BY k ORDER BY n DESC"
    )
    for col in (
        "file_class", "integrity_status", "processing_status",
        "authoritative_status", "t_code", "logical_dataset",
        "extension", "company_code",
    )
}

_SIZE_SQL: Final[dict[str, str]] = {
    col: (
        f"SELECT COALESCE({col},'(none)') AS k, "                # noqa: S608
        "sum(size_bytes) AS b FROM file_record GROUP BY k ORDER BY b DESC"
    )
    for col in ("file_class", "t_code", "logical_dataset", "extension")
}


def _now() -> str:
    return datetime.now(tz=UTC).isoformat()


class InventoryStore:
    """SQLite-backed inventory. One row at a time, never the whole set.

    Not a context manager by accident: the caller holds it open across a
    long scan, and `close()` is explicit so an interrupted scan leaves a
    valid database rather than a half-flushed one.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        # WAL so a reader (progress reporting) never blocks the writer,
        # and so an abrupt termination recovers rather than corrupting.
        self._conn.execute("PRAGMA journal_mode=WAL")
        # NORMAL rather than FULL: a lost final transaction on power
        # failure costs one batch of re-scanning, which is cheap, and
        # FULL would fsync 232k times.
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(_SCHEMA)

    # ---------------------------------------------------------- runs ---
    def start_run(self, archive_root: str, note: str = "") -> int:
        cur = self._conn.execute(
            "INSERT INTO inventory_run "
            "(started_utc, archive_root, schema_version, status, note) "
            "VALUES (?,?,?,?,?)",
            (_now(), str(archive_root), SCHEMA_VERSION, "running", note),
        )
        run_id = int(cur.lastrowid or 0)
        return run_id

    def finish_run(self, run_id: int, status: str, note: str = "") -> None:
        self._conn.execute(
            "UPDATE inventory_run SET finished_utc=?, status=?, "
            "note=COALESCE(NULLIF(?,''), note) WHERE run_id=?",
            (_now(), status, note, run_id),
        )

    def latest_run(self) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM inventory_run ORDER BY run_id DESC LIMIT 1"
        ).fetchone()

    # --------------------------------------------------------- files ---
    def upsert(self, record: FileRecord, run_id: int) -> None:
        """Insert or update one file row.

        Preserves `first_seen_run` so a file's history survives a
        re-scan: Wave B3 asks for newly discovered files to be
        distinguishable, which needs the first sighting kept.

        Deliberately does NOT clobber an existing `sha256` with NULL. A
        metadata re-scan must not silently downgrade a hashed file to
        unverified - that would turn re-running the cheap scan into a
        loss of integrity evidence.
        """
        row = record.to_row()
        self._conn.execute(
            _UPSERT_SQL,
            (*[row[c] for c in _COLUMNS], run_id, run_id),
        )

    def upsert_many(self, records: Iterable[FileRecord], run_id: int) -> int:
        """Batch insert inside ONE transaction.

        The transaction boundary is the durability unit: either the whole
        batch is visible on resume or none of it is, so a resume never
        sees a half-written batch.
        """
        count = 0
        self._conn.execute("BEGIN")
        try:
            for record in records:
                self.upsert(record, run_id)
                count += 1
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return count

    def record_hash(
        self, relative_path: str, sha256: str, method: str,
    ) -> None:
        self._conn.execute(
            "UPDATE file_record SET sha256=?, integrity_status='hashed', "
            "verification_method=?, verified_at_utc=? WHERE relative_path=?",
            (sha256, method, _now(), relative_path),
        )

    def record_integrity_problem(
        self, relative_path: str, status: str, method: str,
    ) -> None:
        """An unreadable or changed file. Never left looking verified."""
        self._conn.execute(
            "UPDATE file_record SET integrity_status=?, "
            "verification_method=?, verified_at_utc=? WHERE relative_path=?",
            (status, method, _now(), relative_path),
        )

    def iter_pending_hash(
        self, *, limit: int | None = None,
    ) -> Iterator[sqlite3.Row]:
        """Files still needing a hash, in a stable order.

        Stable order is what makes resume deterministic: the same job
        restarted picks up where it stopped rather than re-walking from
        a different place.
        """
        sql = (
            "SELECT relative_path, size_bytes, modified_utc "
            "FROM file_record "
            "WHERE integrity_status IN ('catalogued','partial') "
            "ORDER BY relative_path"
        )
        if limit:
            sql += f" LIMIT {int(limit)}"
        yield from self._conn.execute(sql)

    def mark_missing(self, run_id: int) -> int:
        """Files present in an earlier run but not seen in this one."""
        cur = self._conn.execute(
            "UPDATE file_record SET integrity_status='missing' "
            "WHERE last_seen_run < ? AND integrity_status != 'missing'",
            (run_id,),
        )
        return cur.rowcount or 0

    # ----------------------------------------------------- reporting ---
    def counts_by(self, column: str) -> dict[str, int]:
        """Row counts grouped by one column.

        Looks the statement up rather than building it. SQLite cannot
        parameterise an identifier, so the alternative is string
        interpolation plus a whitelist - and "it is validated above" is
        the argument every real injection bug makes. A literal map leaves
        a reader nothing to verify.
        """
        sql = _COUNT_SQL.get(column)
        if sql is None:
            raise ValueError(
                f"column {column!r} is not aggregatable; expected one of "
                f"{sorted(_COUNT_SQL)}"
            )
        return {r["k"]: r["n"] for r in self._conn.execute(sql)}

    def size_by(self, column: str) -> dict[str, int]:
        """Byte totals grouped by one column."""
        sql = _SIZE_SQL.get(column)
        if sql is None:
            raise ValueError(
                f"column {column!r} is not aggregatable; expected one of "
                f"{sorted(_SIZE_SQL)}"
            )
        return {r["k"]: int(r["b"] or 0) for r in self._conn.execute(sql)}

    def totals(self) -> dict[str, int]:
        row = self._conn.execute(
            "SELECT count(*) AS files, "
            "COALESCE(sum(size_bytes),0) AS bytes, "
            "count(DISTINCT t_code) AS t_codes, "
            "count(DISTINCT logical_dataset) AS datasets "
            "FROM file_record"
        ).fetchone()
        return {
            "files": row["files"], "bytes": row["bytes"],
            "t_codes": row["t_codes"], "datasets": row["datasets"],
        }

    def duplicate_content_groups(self) -> list[tuple[str, int, int]]:
        """`(sha256, file_count, size_bytes)` for hashes seen more than
        once. Wave B2 requires detecting duplicate FILES; Wave D2 warns
        that this is NOT business-record duplication."""
        rows = self._conn.execute(
            "SELECT sha256, count(*) AS n, max(size_bytes) AS b "
            "FROM file_record WHERE sha256 IS NOT NULL "
            "GROUP BY sha256 HAVING n > 1 ORDER BY b*n DESC"
        )
        return [(r["sha256"], r["n"], int(r["b"])) for r in rows]

    def integrity_coverage(self) -> dict[str, Any]:
        """How much of the archive is ACTUALLY hash-verified."""
        row = self._conn.execute(
            "SELECT count(*) AS total, "
            "COALESCE(sum(size_bytes),0) AS total_bytes, "
            "SUM(CASE WHEN integrity_status='hashed' THEN 1 ELSE 0 END) "
            "  AS hashed, "
            "COALESCE(SUM(CASE WHEN integrity_status='hashed' "
            "  THEN size_bytes ELSE 0 END),0) AS hashed_bytes "
            "FROM file_record"
        ).fetchone()
        total = row["total"] or 0
        return {
            "files_total": total,
            "files_hashed": row["hashed"] or 0,
            "bytes_total": row["total_bytes"] or 0,
            "bytes_hashed": row["hashed_bytes"] or 0,
            "file_pct": (100.0 * (row["hashed"] or 0) / total) if total else 0.0,
        }

    # --------------------------------------------------- checkpoints ---
    def set_checkpoint(self, key: str, value: Any) -> None:
        self._conn.execute(
            "INSERT INTO checkpoint (key, value, updated_utc) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, "
            "updated_utc=excluded.updated_utc",
            (key, json.dumps(value), _now()),
        )

    def get_checkpoint(self, key: str, default: Any = None) -> Any:
        row = self._conn.execute(
            "SELECT value FROM checkpoint WHERE key=?", (key,)
        ).fetchone()
        return json.loads(row["value"]) if row else default

    def close(self) -> None:
        with closing(self._conn):
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
