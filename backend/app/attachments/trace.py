"""Attachment evidence for the related objects of one ZQM36 trace row."""
from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final

TRACE_DATASET: Final = "ZQM36_6400"
_OBJECT_TYPES: Final = {
    "LFA1": "vendor",
    "BUS1001006": "material",
    "BUS2012": "purchase_order",
}


@dataclass(frozen=True)
class TraceAttachment:
    attachment_id: int
    linked_to: str
    object_key: str
    relative_path: str
    size_bytes: int
    sha256: str


def attachments_for_trace_row(
    archive_root: Path,
    *,
    vendor: str | None,
    component_material: str | None,
    final_material: str | None,
    purchase_order: str | None,
) -> list[TraceAttachment]:
    """Match SAP object keys from the published row to the archived index."""
    keys = {
        "LFA1": {(vendor or "").strip().lstrip("0")},
        "BUS1001006": {(component_material or "").strip(), (final_material or "").strip()},
        "BUS2012": {(purchase_order or "").strip().lstrip("0")},
    }
    matches: dict[int, TraceAttachment] = {}
    index_path = archive_root / TRACE_DATASET / "_index.tsv"
    # Read the small index on demand so an archive replacement takes effect
    # without retaining stale file paths or checksums in the app process.
    with index_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = csv.DictReader(handle, delimiter="\t")
        if not {"t_code", "relative_path", "size_bytes", "sha256"} <= set(rows.fieldnames or ()):
            raise ValueError("Invalid trace attachment index header")
        for row in rows:
            path = PurePosixPath(row["relative_path"] or "")
            if row["t_code"] != TRACE_DATASET or len(path.parts) != 3 or path.parts[0] != "related_objects":
                continue
            object_type, _, object_key = path.parts[1].partition("_")
            if not object_key or object_key not in keys.get(object_type, ()):
                continue
            if path.name == ".." or "\\" in str(path) or ":" in str(path):
                raise ValueError("Invalid trace attachment path")
            relative = (PurePosixPath(TRACE_DATASET) / path).as_posix()
            size = int(row["size_bytes"] or "")
            sha = (row["sha256"] or "").lower()
            if size < 0 or not re.fullmatch(r"[0-9a-f]{64}", sha):
                raise ValueError("Invalid trace attachment evidence")
            # Stable across index ordering and within JavaScript's exact
            # integer range. Changed file evidence gets a new handle.
            digest = hashlib.sha256(f"{relative}\n{size}\n{sha}".encode()).digest()
            attachment_id = int.from_bytes(digest[:6]) + 1
            attachment = TraceAttachment(
                attachment_id, _OBJECT_TYPES[object_type], object_key, relative, size, sha,
            )
            if attachment_id in matches and matches[attachment_id] != attachment:
                raise ValueError("Duplicate trace attachment handle")
            matches[attachment_id] = attachment
    return list(matches.values())
