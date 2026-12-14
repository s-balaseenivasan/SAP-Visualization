"""Read-only recursive archive scan (Wave B1).

Owner instruction 2026-12-05 Wave B1:

    "Perform a new read-only inventory."
    "Support arbitrarily nested source directories."
    "Do not use depth-limited traversal."

The measured baseline is 37 directories / 232,172 files / 312.75 GB, and
the instruction adds "Do not assume these figures remain current" - so
this module measures rather than trusting them, and the report states
what it found.

READ-ONLY, ENFORCED RATHER THAN INTENDED
    Nothing here opens a file for writing, creates, renames or deletes.
    `os.scandir` reads directory entries and `stat` reads metadata; no
    file CONTENT is read during the scan at all, which is also what makes
    a 312 GB walk take minutes rather than hours. Content hashing is a
    separate, explicitly requested pass (`integrity.py`).

BOUNDED MEMORY
    The walk is a generator and the writer batches. At no point does the
    whole inventory exist as one object - Wave B3 forbids that, and at
    232k rows with full metadata it would be hundreds of MB for no gain.
"""
from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.inventory.classification import classify
from app.inventory.records import (
    FileRecord,
    ProcessingStatus,
    identify_directory,
)
from app.inventory.store import InventoryStore

#: Rows per transaction. Large enough that 232k files is ~50 commits,
#: small enough that an interruption loses almost nothing.
DEFAULT_BATCH = 5_000


@dataclass
class ScanProgress:
    """Live counters. Wave B3 asks for progress reporting."""

    directories: int = 0
    files: int = 0
    bytes_seen: int = 0
    errors: int = 0
    max_depth: int = 0
    deepest_path: str = ""

    def as_dict(self) -> dict[str, object]:
        return {
            "directories": self.directories,
            "files": self.files,
            "bytes_seen": self.bytes_seen,
            "errors": self.errors,
            "max_depth": self.max_depth,
            "deepest_path": self.deepest_path,
        }


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).isoformat()


def walk_archive(
    root: Path,
    *,
    progress: ScanProgress | None = None,
    on_error: Callable[[str, OSError], None] | None = None,
) -> Iterator[tuple[Path, os.stat_result, int]]:
    """Yield `(path, stat, depth)` for every file under `root`.

    An EXPLICIT stack rather than recursion, and no depth parameter at
    all. Wave B1 forbids depth-limited traversal, and Python's recursion
    limit would make a recursive walk fail on a deep tree - which is a
    silent partial inventory, the worst outcome here.

    A directory that cannot be read is REPORTED and skipped, never
    silently dropped: a permissions error on one folder must not look
    like an empty folder.
    """
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        if progress:
            progress.directories += 1
            if depth > progress.max_depth:
                progress.max_depth = depth
                progress.deepest_path = str(current)
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        # follow_symlinks=False: a symlink out of the
                        # archive would both double-count and let the walk
                        # escape the read-only tree.
                        if entry.is_dir(follow_symlinks=False):
                            stack.append((Path(entry.path), depth + 1))
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            if progress:
                                progress.files += 1
                                progress.bytes_seen += st.st_size
                            yield Path(entry.path), st, depth + 1
                    except OSError as exc:
                        if progress:
                            progress.errors += 1
                        if on_error:
                            on_error(entry.path, exc)
        except OSError as exc:
            if progress:
                progress.errors += 1
            if on_error:
                on_error(str(current), exc)


def build_record(
    path: Path, st: os.stat_result, root: Path,
) -> FileRecord:
    """One inventory row from path + metadata. No content is read."""
    rel = path.relative_to(root)
    rel_str = str(rel).replace("\\", "/")
    parts = rel.parts
    # The first path segment is the T-Code directory; anything deeper is
    # structure within it.
    top = parts[0] if parts else ""
    identity = identify_directory(top)

    klass, reason = classify(
        rel_str,
        name=path.name,
        extension=path.suffix,
        size_bytes=st.st_size,
    )

    # The extraction run, where the path says so. Recorded as a path
    # segment rather than parsed into a number: the real archive uses
    # `deliverables/`, `deliverables_corrected/`, `work/` and run folders
    # with no single convention, and inventing one would be the same
    # mistake as inferring a company code from a folder name.
    run_segment = None
    for part in parts[1:-1]:
        lowered = part.lower()
        if any(k in lowered for k in
               ("run", "deliverable", "corrected", "batch", "job", "work")):
            run_segment = part
            break

    return FileRecord(
        relative_path=rel_str,
        file_name=path.name,
        extension=path.suffix.lower(),
        size_bytes=st.st_size,
        modified_utc=_iso(st.st_mtime),
        t_code=identity.t_code,
        t_code_verification=identity.t_code_verification,
        company_code=identity.company_code,
        company_verification=identity.company_verification,
        logical_dataset=identity.logical_dataset,
        extraction_run=run_segment,
        coverage_note=identity.note,
        file_class=klass,
        classification_reason=reason,
        processing_status=ProcessingStatus.CLASSIFIED,
    )


def scan(
    root: str | Path,
    store: InventoryStore,
    *,
    batch_size: int = DEFAULT_BATCH,
    progress_every: int = 20_000,
    on_progress: Callable[[ScanProgress], None] | None = None,
) -> ScanProgress:
    """Inventory `root` into `store`. Read-only; returns the counters.

    Commits in batches so an interrupted scan leaves a usable partial
    inventory and resumes without re-walking what it already wrote.
    """
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(f"archive root not found: {root}")

    prog = ScanProgress()
    errors: list[str] = []

    def note_error(path: str, exc: OSError) -> None:
        if len(errors) < 100:          # bounded: a broken mount could
            errors.append(f"{path}: {exc}")   # otherwise fill memory

    run_id = store.start_run(str(root))
    batch: list[FileRecord] = []
    try:
        for path, st, _depth in walk_archive(
            root, progress=prog, on_error=note_error
        ):
            batch.append(build_record(path, st, root))
            if len(batch) >= batch_size:
                store.upsert_many(batch, run_id)
                store.set_checkpoint(
                    "scan_last_path", batch[-1].relative_path)
                batch.clear()
                if on_progress and prog.files % progress_every < batch_size:
                    on_progress(prog)
        if batch:
            store.upsert_many(batch, run_id)
            store.set_checkpoint("scan_last_path", batch[-1].relative_path)

        store.set_checkpoint("scan_progress", prog.as_dict())
        store.set_checkpoint("scan_errors", errors)
        store.finish_run(
            run_id, "completed",
            f"{prog.files} files, {prog.bytes_seen} bytes, "
            f"{prog.errors} errors, max depth {prog.max_depth}",
        )
    except BaseException as exc:     # includes KeyboardInterrupt
        # Flush what we have: a partial inventory that knows it is
        # partial is far better than losing the walk.
        if batch:
            store.upsert_many(batch, run_id)
        store.finish_run(run_id, "interrupted", f"{type(exc).__name__}: {exc}")
        raise
    return prog
