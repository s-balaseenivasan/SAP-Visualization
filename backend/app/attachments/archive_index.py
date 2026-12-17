"""The checksum index delivered with the historical attachment store."""
from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath


@dataclass(frozen=True)
class ArchiveFile:
    attachment_id: int
    folder: str
    relative_path: str
    title: str
    reference: str
    suffix: str
    size_bytes: int
    sha256: str


def read_archive_index(root: Path) -> dict[int, ArchiveFile]:
    index = root / "_index.tsv"
    stat = index.stat()
    return _indexed_files(index, (stat.st_mtime_ns, stat.st_size))


@lru_cache(maxsize=2)
def _indexed_files(index: Path, _stamp: tuple[int, int]) -> dict[int, ArchiveFile]:
    files: dict[int, ArchiveFile] = {}
    indexed_paths: set[str] = set()
    with index.open(encoding="utf-8-sig", newline="") as handle:
        rows = csv.DictReader(handle, delimiter="\t")
        if not {"t_code", "relative_path", "size_bytes", "sha256"} <= set(rows.fieldnames or ()):
            raise ValueError("Invalid attachment index header")
        for row in rows:
            folder = row["t_code"] or ""
            raw = (row["relative_path"] or "").replace("\\", "/")
            path = PurePosixPath(raw)
            if (not re.fullmatch(r"[A-Z0-9_]+", folder) or not path.name or path.is_absolute()
                    or any(part in {"", ".", ".."} or ":" in part for part in raw.split("/"))):
                raise ValueError("Invalid attachment index path")
            relative = (PurePosixPath(folder) / path).as_posix()
            size = int(row["size_bytes"] or "")
            sha = (row["sha256"] or "").lower()
            if size < 0 or not re.fullmatch(r"[0-9a-f]{64}", sha):
                raise ValueError("Invalid attachment index evidence")
            digest = hashlib.sha256(f"{relative}\n{size}\n{sha}".encode()).digest()
            attachment_id = int.from_bytes(digest[:6]) + 1
            if attachment_id in files or relative.casefold() in indexed_paths:
                raise ValueError("Duplicate attachment index entry")
            indexed_paths.add(relative.casefold())
            files[attachment_id] = ArchiveFile(
                attachment_id, folder, relative, path.name, " / ".join(path.parts[:-1]),
                path.suffix.lower(), size, sha,
            )
    return files
