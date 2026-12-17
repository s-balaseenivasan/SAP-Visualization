"""Serving one delivered attachment file, only after it is proven to be the file.

The owner asked (2026-12-07) for attachments to open in the browser. The
archive holds the delivered files under `Data/`, and the evidence import
(revision 0035) recorded each one's relative path, byte size and SHA-256.
This module turns a recorded row into a servable file - or into a refusal -
using the same five checks `availability.decide()` already encodes:

* physical file exists      - the path resolves to a regular file;
* document relationship     - established by the CALLER's query (the row is
                              read under row security, for the document's
                              published version), passed in;
* integrity                 - size AND SHA-256 re-measured now, against the
                              values recorded at import. Never trusted from
                              the import alone: a file edited, truncated or
                              swapped since must not be shown as the
                              original;
* source identity           - the row carries the import run and source
                              file it came from, passed in;
* user authorization        - checked by the caller before this runs.

PATH CONTAINMENT. The recorded path is data, and data can be wrong. It is
resolved and must stay INSIDE the archive root; `..`, an absolute path or a
symlink leading out is refused as "file not found", never followed. The
archive root itself is read-only to this application - nothing here opens
a file for writing.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from app.attachments.availability import (
    AvailabilityEvidence,
    AvailabilityVerdict,
    SourceStatus,
    decide,
)

#: The SAME bytes that were verified are the bytes sent - never a second
#: read after the check - so the file is read into memory once. Bounded:
#: the largest delivered attachment is ~12 MiB (measured 2026-12-07), and
#: the size is compared with the recorded size from `stat` BEFORE reading,
#: so an unexpectedly large file is refused without being loaded.
MAX_SERVED_BYTES: Final = 64 * 1024 * 1024

EXECUTABLE_SUFFIXES: Final = frozenset({
    ".exe", ".dll", ".com", ".scr", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jar",
})

#: Types a browser can display safely inline. Everything else is offered as
#: a download: an archived HTML or SVG attachment rendered inline on this
#: application's origin could run script with the user's session.
INLINE_MEDIA_TYPES: Final[dict[str, str]] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".jpe": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".txt": "text/plain",
}


@dataclass(frozen=True)
class ServableFile:
    """A verdict, and the file to send when the verdict allows it."""

    verdict: AvailabilityVerdict
    #: The verified content. Present only when the verdict is AVAILABLE.
    content: bytes | None
    media_type: str
    inline: bool
    filename: str


def _inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def resolve_attachment(
    *,
    data_root: Path,
    relative_path: str | None,
    recorded_size: int | None,
    recorded_sha256: str | None,
    document_relationship_verified: bool,
    source_identity_verified: bool,
) -> ServableFile:
    """Decide whether one recorded attachment may be served, and how.

    Never raises for a missing, escaped or altered file: each is a verdict,
    so the route can answer with the archive's own error vocabulary.
    """
    root = data_root.resolve()
    name = Path(relative_path).name if relative_path else "attachment"
    suffix = Path(name).suffix.lower()
    media = INLINE_MEDIA_TYPES.get(suffix, "application/octet-stream")
    inline = suffix in INLINE_MEDIA_TYPES

    exists = False
    target: Path | None = None
    if relative_path:
        candidate = (root / relative_path).resolve()
        if _inside(root, candidate) and candidate.is_file():
            exists = True
            target = candidate

    integrity = False
    content: bytes | None = None
    if (
        exists
        and target is not None
        # Nothing recorded to verify against is unverifiable, not "fine".
        and recorded_sha256 is not None
        and recorded_size is not None
        and recorded_size <= MAX_SERVED_BYTES
        and target.stat().st_size == recorded_size
    ):
        data = target.read_bytes()
        integrity = (
            len(data) == recorded_size
            and hashlib.sha256(data).hexdigest() == recorded_sha256.lower()
        )
        if integrity:
            content = data

    evidence = AvailabilityEvidence(
        physical_file_exists=exists,
        document_relationship_verified=document_relationship_verified,
        # A file that does not exist was not checked for integrity; record
        # that honestly as False only when it was really measured.
        integrity_verified=integrity,
        source_identity_verified=source_identity_verified,
        user_authorized=True,
        source_status=SourceStatus.DONE if exists else SourceStatus.UNKNOWN,
    )
    verdict = decide(evidence)
    return ServableFile(
        verdict=verdict,
        content=content if verdict.is_viewable else None,
        media_type=media,
        inline=inline,
        filename=name,
    )
