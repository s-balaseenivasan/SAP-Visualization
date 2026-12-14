"""Build `Attachments/` - one folder per T-Code, holding only payloads.

OWNER INSTRUCTION 2026-12-07: "create attachment folder siblings of data
folder, attachment folder inside create each tcode folder inside all
attachment store, so Data complete copy is more space and waste of
production", and "each t code import time that attachment is copy".

WHY THIS EXISTS. The production application must serve attachment bytes
without `Data/` being present: `Data/` is 291.27 GiB of SAP source that
is read-only by rule and now mirrored to E:. The attachment payloads are
**14.14 GiB** - 4.9% of the archive - so a sibling `Attachments/` tree
gives the application everything it needs to serve a download while the
other 95% stays out of production.

WHAT IS COPIED, measured 2026-12-07 over the 20 `attachments/`
directories in the 35 remaining T-Code directories:

    payloads   8,807 files   14.140 GiB   <- COPIED
    manifests 178,744 files   0.026 GiB   <- NOT copied

The manifests are `_status.tsv` / `_files.tsv` written by the extraction
tool. They are *extraction evidence*, already imported into
`financial_accounting.document_attachment*`, and no user ever downloads
one. Owner decision 2026-12-07: payloads only.

DUPLICATES ARE COPIED TWICE, DELIBERATELY. 213 files are byte-identical
between FBL1N and FBL3N (190.6 MiB, 1.3% of the total). Owner decision
2026-12-07: strict per-T-Code copy, so each folder is self-contained and
removing one T-Code can never orphan another's attachment.

GUARANTEES:
  - `Data/` is opened READ-ONLY. Nothing here writes, moves or deletes
    anything under `Data/` (project rule: never modify original SAP
    source files).
  - Every file's sha256 is computed from the SOURCE and re-computed from
    the DESTINATION, and the copy is rejected unless they match. A copy
    reported by exit code is not a verified copy - this project has the
    backup-verified-by-restore precedent.
  - A manifest (`_index.tsv`) records every file with its sha256, so the
    serving layer can verify on read without re-walking the tree.
  - Re-runnable: an existing destination file whose sha256 already
    matches is left alone and counted as `verified`, not re-copied.
  - Refuses before copying anything if the destination volume lacks the
    measured requirement plus a reserve.

USAGE
    python scripts/build_attachment_store.py --dry-run
    python scripts/build_attachment_store.py
    python scripts/build_attachment_store.py --tcode FBL1N_1885
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

#: Extensions that are extraction evidence, not downloadable attachments.
#: Derived from a full scan, not assumed: 178,325 of the 178,744 are
#: `.tsv`. Checked case-insensitively.
MANIFEST_SUFFIXES: frozenset[str] = frozenset(
    {".tsv", ".csv", ".log", ".txt", ".json"}
)

#: Free space to leave on the destination volume after the copy.
RESERVE_BYTES: int = 2 * 1024**3

#: Written into each T-Code folder, and once at the root.
INDEX_NAME = "_index.tsv"
INDEX_HEADER = ("t_code", "relative_path", "size_bytes", "sha256", "source_relative_path")


def sha256_of(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def is_payload(path: Path) -> bool:
    """A file a user could download, as opposed to extraction evidence."""
    return path.suffix.lower() not in MANIFEST_SUFFIXES


@dataclass
class Planned:
    t_code: str
    source: Path
    #: Path inside the T-Code folder. Flattened only where the source
    #: nests, so a document's own directory name is preserved.
    relative: Path
    size: int


@dataclass
class Outcome:
    copied: int = 0
    verified: int = 0
    skipped_manifest: int = 0
    failed: list[str] = field(default_factory=list)
    bytes_copied: int = 0
    rows: list[tuple[str, str, int, str, str]] = field(default_factory=list)


def plan(data_root: Path, only: str | None) -> tuple[list[Planned], int]:
    """Walk `Data/` read-only and list every payload to copy."""
    planned: list[Planned] = []
    manifests = 0
    for tcode_dir in sorted(p for p in data_root.iterdir() if p.is_dir()):
        if only is not None and tcode_dir.name != only:
            continue
        for root, dirnames, _ in os.walk(tcode_dir):
            for name in list(dirnames):
                if name.lower() != "attachments":
                    continue
                attachments = Path(root) / name
                dirnames.remove(name)  # do not descend into it twice
                for sub_root, _, filenames in os.walk(attachments):
                    for filename in filenames:
                        source = Path(sub_root) / filename
                        if not is_payload(source):
                            manifests += 1
                            continue
                        try:
                            size = source.stat().st_size
                        except OSError as exc:  # pragma: no cover
                            print(f"  ! cannot stat {source}: {exc}")
                            continue
                        planned.append(
                            Planned(
                                t_code=tcode_dir.name,
                                source=source,
                                relative=source.relative_to(attachments),
                                size=size,
                            )
                        )
    return planned, manifests


def check_space(destination: Path, required: int) -> None:
    """Refuse before copying rather than fill the volume.

    This project filled drive C: to 0 bytes once by starting a 15.65 GiB
    copy with 5.58 GiB free.
    """
    usage = shutil.disk_usage(destination.anchor or destination)
    usable = usage.free - RESERVE_BYTES
    if required > usable:
        raise SystemExit(
            f"REFUSED: {required / 1024**3:.2f} GiB needed, "
            f"{usage.free / 1024**3:.2f} GiB free on "
            f"{destination.anchor or destination} minus a "
            f"{RESERVE_BYTES / 1024**3:.0f} GiB reserve = "
            f"{usable / 1024**3:.2f} GiB usable. Nothing was copied."
        )
    print(
        f"space OK: need {required / 1024**3:.2f} GiB, "
        f"{usage.free / 1024**3:.2f} GiB free "
        f"(reserve {RESERVE_BYTES / 1024**3:.0f} GiB)"
    )


def copy_one(item: Planned, destination_root: Path, outcome: Outcome) -> None:
    target = destination_root / item.t_code / item.relative
    source_hash = sha256_of(item.source)

    # Re-runnable: verify rather than re-copy. The size test comes
    # first and short-circuits, so a differing file is not hashed.
    if (
        target.exists()
        and target.stat().st_size == item.size
        and sha256_of(target) == source_hash
    ):
        outcome.verified += 1
        outcome.rows.append(
            (item.t_code, item.relative.as_posix(), item.size,
             source_hash, item.source.name)
        )
        return

    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(item.source, target)

    # VERIFY BY READING BACK. `copy2` returning is not proof.
    written = sha256_of(target)
    if written != source_hash:
        target.unlink(missing_ok=True)
        outcome.failed.append(
            f"{item.t_code}/{item.relative.as_posix()}: sha256 mismatch "
            f"(source {source_hash[:12]}, written {written[:12]}) - "
            f"removed the bad copy"
        )
        return

    outcome.copied += 1
    outcome.bytes_copied += item.size
    outcome.rows.append(
        (item.t_code, item.relative.as_posix(), item.size, source_hash,
         item.source.name)
    )


def _deduplicate(
    rows: list[tuple[str, str, int, str, str]],
) -> list[tuple[str, str, int, str, str]]:
    """One row per (t_code, relative_path) - the index's lookup key.

    MEASURED 2026-12-07: the first index held **8,807 rows for 8,805
    files**. Two KSB1_6400 `.msg` files are reachable through more than
    one source path inside one document folder, so the walk visited each
    twice and wrote two rows pointing at ONE destination file. Both rows
    were identical (same sha256, same size), and `0` index rows lacked a
    file - so no data was missing. The defect is in the INDEX: a
    duplicate key makes a hash lookup ambiguous, and the serving layer
    verifies a download against this file.

    A conflicting duplicate - same path, DIFFERENT hash - is a real
    problem and raises rather than silently keeping one.
    """
    seen: dict[tuple[str, str], tuple[str, str, int, str, str]] = {}
    for row in rows:
        key = (row[0], row[1])
        previous = seen.get(key)
        if previous is None:
            seen[key] = row
            continue
        if previous[3] != row[3] or previous[2] != row[2]:
            raise SystemExit(
                f"REFUSED: {key[0]}/{key[1]} indexed twice with "
                f"DIFFERENT content (sha {previous[3][:12]} size "
                f"{previous[2]} vs sha {row[3][:12]} size {row[2]}). One "
                f"destination path cannot hold two different files."
            )
    return list(seen.values())


def write_index(destination_root: Path, outcome: Outcome) -> None:
    """One index per T-Code plus a root index, so the serving layer can
    verify a file's hash without walking the tree."""
    rows = _deduplicate(outcome.rows)
    if len(rows) != len(outcome.rows):
        print(
            f"index: {len(outcome.rows) - len(rows)} duplicate "
            f"(t_code, relative_path) row(s) collapsed; each pointed at "
            f"one file with identical content"
        )
    by_tcode: dict[str, list[tuple[str, str, int, str, str]]] = {}
    for row in rows:
        by_tcode.setdefault(row[0], []).append(row)

    for t_code, rows in sorted(by_tcode.items()):
        path = destination_root / t_code / INDEX_NAME
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
            writer.writerow(INDEX_HEADER)
            writer.writerows(sorted(rows, key=lambda r: r[1]))

    root = destination_root / INDEX_NAME
    with root.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(INDEX_HEADER)
        writer.writerows(sorted(outcome.rows, key=lambda r: (r[0], r[1])))
    print(f"index written: {root} ({len(outcome.rows):,} rows)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-root",
        default=r"C:\Users\balas\Desktop\SAP Visualization\Data",
    )
    parser.add_argument(
        "--destination",
        default=r"C:\Users\balas\Desktop\SAP Visualization\Attachments",
        help="sibling of Data/ by default, per owner instruction",
    )
    parser.add_argument("--tcode", default=None, help="one T-Code only")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    data_root = Path(args.data_root)
    destination_root = Path(args.destination)
    if not data_root.is_dir():
        raise SystemExit(f"no such directory: {data_root}")

    print(f"source      : {data_root}  (READ-ONLY)")
    print(f"destination : {destination_root}")
    print()

    planned, manifests = plan(data_root, args.tcode)
    required = sum(item.size for item in planned)
    per_tcode: dict[str, tuple[int, int]] = {}
    for item in planned:
        count, total = per_tcode.get(item.t_code, (0, 0))
        per_tcode[item.t_code] = (count + 1, total + item.size)

    print(f"{'T-Code':<26}{'payloads':>10}{'size':>13}")
    print("-" * 49)
    for t_code, (count, total) in sorted(per_tcode.items()):
        print(f"{t_code:<26}{count:>10,}{total / 1024**3:>9.3f} GiB")
    print("-" * 49)
    print(f"{'TOTAL':<26}{len(planned):>10,}{required / 1024**3:>9.3f} GiB")
    print(f"\nmanifests skipped (extraction evidence): {manifests:,}")

    if args.dry_run:
        print("\n[dry run] nothing copied")
        return 0

    print()
    check_space(destination_root, required)
    destination_root.mkdir(parents=True, exist_ok=True)

    outcome = Outcome(skipped_manifest=manifests)
    for done, item in enumerate(planned, start=1):
        copy_one(item, destination_root, outcome)
        if done % 250 == 0 or done == len(planned):
            print(
                f"  {done:>6,}/{len(planned):,}  "
                f"copied {outcome.copied:,}  verified {outcome.verified:,}  "
                f"failed {len(outcome.failed)}",
                flush=True,
            )

    write_index(destination_root, outcome)

    print("\n=== RESULT ===")
    print(f"copied        : {outcome.copied:,} "
          f"({outcome.bytes_copied / 1024**3:.3f} GiB)")
    print(f"verified      : {outcome.verified:,} (already present, hash matched)")
    print(f"manifests     : {outcome.skipped_manifest:,} skipped")
    print(f"hash failures : {len(outcome.failed)}")
    for line in outcome.failed[:20]:
        print(f"  ! {line}")
    if outcome.failed:
        print("\nFAILED - the destination is incomplete")
        return 1
    print("\nevery copied file's sha256 was re-read from the destination "
          "and matched its source")
    return 0


if __name__ == "__main__":
    sys.exit(main())
