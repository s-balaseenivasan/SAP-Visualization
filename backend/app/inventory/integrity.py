"""Resumable, bounded-memory SHA-256 verification (Wave B3).

Owner instruction 2026-12-05 Wave B3, and one sentence in it governs the
whole module:

    "A newly generated checksum baseline cannot prove that earlier files
     were never modified. State this limitation explicitly."

`BASELINE_LIMITATION` below is that statement, and it is returned with
every result rather than left in a document, because the number this
module produces is exactly the kind that gets quoted later without its
caveat.

The second governing sentence:

    "Do not silently mark an unhashed file as integrity verified."

Hence `IntegrityStatus` distinguishes HASHED from CATALOGUED, and
`FileRecord.is_integrity_verified` is true only for the former. Size and
mtime are change-detection HINTS - cheap, useful, and not proof.
"""
from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from app.inventory.store import InventoryStore

#: Returned with every verification result. Wave B3 requires it stated
#: explicitly, so it travels with the data rather than living in a doc.
BASELINE_LIMITATION: str = (
    "A checksum baseline generated now records the content of these "
    "files AS OF NOW. It CANNOT prove that a file was never modified "
    "before this run, because there is no earlier baseline to compare "
    "against. It establishes a reference point for detecting FUTURE "
    "change only. Any claim that the archive is 'unchanged' requires a "
    "baseline that predates the period in question."
)

#: 1 MiB. Measured trade-off: large enough that a 7 GiB file is ~7,000
#: reads rather than 1.8 million, small enough that peak memory stays
#: flat regardless of file size - which is what "bounded memory" means
#: here. The archive's largest file is 7.08 GiB and must never be read
#: whole.
CHUNK_BYTES: int = 1024 * 1024

#: Commit the inventory every N files, so an interruption loses at most
#: this many hashes rather than the whole run.
CHECKPOINT_EVERY: int = 200


@dataclass
class HashProgress:
    """Live counters. Wave B3 asks for progress and cancellation."""

    files_hashed: int = 0
    bytes_hashed: int = 0
    unreadable: int = 0
    missing: int = 0
    changed_during_scan: int = 0
    skipped_already_hashed: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "files_hashed": self.files_hashed,
            "bytes_hashed": self.bytes_hashed,
            "unreadable": self.unreadable,
            "missing": self.missing,
            "changed_during_scan": self.changed_during_scan,
            "skipped_already_hashed": self.skipped_already_hashed,
            "error_sample": self.errors[:20],
        }


class Cancelled(Exception):
    """Raised when a caller's cancel callback asks to stop."""


def hash_file(
    path: Path,
    *,
    chunk_bytes: int = CHUNK_BYTES,
    cancel: Callable[[], bool] | None = None,
) -> tuple[str, int]:
    """SHA-256 of one file, streamed. Returns `(hexdigest, bytes_read)`.

    Opened `"rb"` and never for writing: the archive is read-only, and
    that is a property of this code rather than of the file permissions.

    Honours cancellation BETWEEN chunks, so a 7 GiB file does not have
    to finish before a cancel takes effect.
    """
    digest = hashlib.sha256()
    read = 0
    with path.open("rb") as handle:
        while True:
            if cancel is not None and cancel():
                raise Cancelled(f"cancelled while hashing {path}")
            chunk = handle.read(chunk_bytes)
            if not chunk:
                break
            digest.update(chunk)
            read += len(chunk)
    return digest.hexdigest(), read


def verify(
    archive_root: str | Path,
    store: InventoryStore,
    *,
    max_files: int | None = None,
    max_bytes: int | None = None,
    cancel: Callable[[], bool] | None = None,
    on_progress: Callable[[HashProgress], None] | None = None,
    chunk_bytes: int = CHUNK_BYTES,
) -> HashProgress:
    """Hash catalogued files, resumably.

    RESUME comes from the store, not from a cursor this function holds:
    `iter_pending_hash()` returns files whose status is still
    `catalogued` or `partial`, in a stable path order. So an interrupted
    run resumes simply by being called again - there is no separate
    resume path to get wrong, and a file already hashed is never
    re-hashed.

    `max_files` / `max_bytes` make an incremental run possible: Wave B3
    asks for incremental processing, and hashing 312 GB in one go is not
    something an operator should be forced into. Wave E3 also warns
    against uncontrolled long benchmarks.

    CHANGE DETECTION: each file's size and mtime are re-checked after
    hashing. If either moved, the hash describes content that is no
    longer there, so the file is recorded as `changed_during_scan`
    rather than as verified. Wave B3 is explicit that size and mtime are
    hints, not proof - which is why they are used to INVALIDATE a hash
    here, never to substitute for one.
    """
    root = Path(archive_root)
    prog = HashProgress()
    since_checkpoint = 0

    for row in store.iter_pending_hash():
        if cancel is not None and cancel():
            break
        if max_files is not None and prog.files_hashed >= max_files:
            break
        if max_bytes is not None and prog.bytes_hashed >= max_bytes:
            break

        rel = row["relative_path"]
        path = root / rel

        try:
            stat_before = path.stat()
        except FileNotFoundError:
            store.record_integrity_problem(rel, "missing", "file_absent")
            prog.missing += 1
            continue
        except OSError as exc:
            store.record_integrity_problem(rel, "unreadable", f"stat: {exc}")
            prog.unreadable += 1
            prog.errors.append(f"{rel}: stat failed: {exc}")
            continue

        try:
            digest, read = hash_file(
                path, chunk_bytes=chunk_bytes, cancel=cancel
            )
        except Cancelled:
            # Leave it `catalogued` so the next run picks it up. Marking
            # it `partial` would also work, but `catalogued` means the
            # resume query needs no special case.
            break
        except (OSError, PermissionError) as exc:
            store.record_integrity_problem(
                rel, "unreadable", f"read: {type(exc).__name__}"
            )
            prog.unreadable += 1
            prog.errors.append(f"{rel}: {type(exc).__name__}: {exc}")
            continue

        try:
            stat_after = path.stat()
        except OSError:
            store.record_integrity_problem(
                rel, "changed_during_scan", "disappeared while hashing"
            )
            prog.changed_during_scan += 1
            continue

        if (
            stat_after.st_size != stat_before.st_size
            or stat_after.st_mtime != stat_before.st_mtime
        ):
            store.record_integrity_problem(
                rel, "changed_during_scan",
                f"size {stat_before.st_size}->{stat_after.st_size}, "
                f"mtime {stat_before.st_mtime}->{stat_after.st_mtime}",
            )
            prog.changed_during_scan += 1
            continue

        store.record_hash(rel, digest, f"sha256_streamed_{chunk_bytes}b")
        prog.files_hashed += 1
        prog.bytes_hashed += read
        since_checkpoint += 1

        if since_checkpoint >= CHECKPOINT_EVERY:
            store.set_checkpoint("hash_progress", prog.as_dict())
            store.set_checkpoint("hash_last_path", rel)
            since_checkpoint = 0
            if on_progress:
                on_progress(prog)

    store.set_checkpoint("hash_progress", prog.as_dict())
    store.set_checkpoint("hash_baseline_limitation", BASELINE_LIMITATION)
    store.set_checkpoint(
        "hash_baseline_generated_utc", datetime.now(tz=UTC).isoformat()
    )
    return prog


def coverage_report(store: InventoryStore) -> dict[str, object]:
    """Integrity coverage, WITH the limitation attached.

    The limitation is part of the return value rather than a docstring
    note, because "96% of the archive is verified" is precisely the
    sentence that gets quoted without its caveat.
    """
    cov = store.integrity_coverage()
    return {
        **cov,
        "baseline_limitation": BASELINE_LIMITATION,
        "baseline_generated_utc": store.get_checkpoint(
            "hash_baseline_generated_utc"
        ),
        "proves": (
            "that these files have this content NOW, and enables "
            "detection of future change"
        ),
        "does_not_prove": (
            "that any file was unmodified before this baseline existed"
        ),
    }


def available_workers(requested: int | None = None) -> int:
    """Bounded I/O concurrency (Wave B3: "configurable worker limits").

    Defaults to ONE. Deliberately: this workload is disk-bound, not
    CPU-bound, and on spinning or network storage parallel readers make
    a sequential scan slower by turning it into random I/O. A caller who
    has measured their storage can raise it; a default of `cpu_count()`
    would be a guess dressed up as optimisation.
    """
    if requested is None:
        return 1
    if requested < 1:
        raise ValueError("worker count must be at least 1")
    ceiling = (os.cpu_count() or 1) * 2
    return min(requested, ceiling)
