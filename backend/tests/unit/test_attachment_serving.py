"""`app.attachments.serving`: a recorded attachment becomes servable bytes
only when it is proven to be the recorded file.

Both directions of every control: the genuine file IS served (so the
checks are not refusing everything), and each way of being the wrong file
is refused with its own verdict.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.attachments.availability import Availability  # noqa: E402
from app.attachments.serving import MAX_SERVED_BYTES, resolve_attachment  # noqa: E402

PDF = b"%PDF-1.4\n% a delivered attachment\n%%EOF\n"


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    root = tmp_path / "Data"
    (root / "FBL3N_1885" / "attachments").mkdir(parents=True)
    (root / "FBL3N_1885" / "attachments" / "invoice.pdf").write_bytes(PDF)
    (root / "FBL3N_1885" / "attachments" / "mail.msg").write_bytes(b"msg-bytes")
    # A file OUTSIDE the archive root, reachable only by escaping it.
    (tmp_path / "secret.pdf").write_bytes(PDF)
    return root


def _resolve(root: Path, path: str | None, data: bytes = PDF, **over: object):
    args: dict[str, object] = {
        "data_root": root,
        "relative_path": path,
        "recorded_size": len(data),
        "recorded_sha256": hashlib.sha256(data).hexdigest(),
        "document_relationship_verified": True,
        "source_identity_verified": True,
    }
    args.update(over)
    return resolve_attachment(**args)  # type: ignore[arg-type]


def test_the_genuine_file_is_served_inline_with_its_exact_bytes(archive: Path) -> None:
    result = _resolve(archive, "FBL3N_1885/attachments/invoice.pdf")
    assert result.verdict.availability is Availability.AVAILABLE
    assert result.content == PDF
    assert result.media_type == "application/pdf"
    assert result.inline is True
    assert result.filename == "invoice.pdf"


def test_a_type_a_browser_could_execute_is_a_download_never_inline(archive: Path) -> None:
    result = _resolve(archive, "FBL3N_1885/attachments/mail.msg", data=b"msg-bytes")
    assert result.verdict.is_viewable
    assert result.inline is False
    assert result.media_type == "application/octet-stream"


@pytest.mark.parametrize("escape", ["../secret.pdf", "FBL3N_1885/../../secret.pdf"])
def test_a_path_leaving_the_archive_root_is_never_followed(archive: Path, escape: str) -> None:
    result = _resolve(archive, escape)
    assert result.content is None
    assert result.verdict.availability is Availability.NOT_DELIVERED


def test_an_absolute_path_is_never_followed(archive: Path, tmp_path: Path) -> None:
    result = _resolve(archive, str(tmp_path / "secret.pdf"))
    assert result.content is None


def test_a_missing_file_is_not_delivered_not_corrupt(archive: Path) -> None:
    result = _resolve(archive, "FBL3N_1885/attachments/gone.pdf")
    assert result.content is None
    assert result.verdict.availability is Availability.NOT_DELIVERED


def test_a_file_whose_bytes_changed_is_refused_as_corrupt(archive: Path) -> None:
    # Same size, different content: only the hash can tell.
    (archive / "FBL3N_1885" / "attachments" / "invoice.pdf").write_bytes(
        PDF.replace(b"delivered", b"tampered!")
    )
    result = _resolve(archive, "FBL3N_1885/attachments/invoice.pdf")
    assert result.content is None
    assert result.verdict.availability is Availability.CORRUPT


def test_a_file_of_the_wrong_size_is_refused_without_reading_it(archive: Path) -> None:
    result = _resolve(archive, "FBL3N_1885/attachments/invoice.pdf", recorded_size=len(PDF) + 1)
    assert result.verdict.availability is Availability.CORRUPT
    assert result.content is None


def test_a_file_with_nothing_recorded_to_verify_against_is_not_served(archive: Path) -> None:
    result = _resolve(archive, "FBL3N_1885/attachments/invoice.pdf", recorded_sha256=None)
    assert result.content is None
    assert result.verdict.availability is Availability.CORRUPT


def test_a_recorded_size_beyond_the_bound_is_refused(archive: Path) -> None:
    result = _resolve(
        archive, "FBL3N_1885/attachments/invoice.pdf", recorded_size=MAX_SERVED_BYTES + 1
    )
    assert result.content is None


def test_an_unproven_source_is_not_served(archive: Path) -> None:
    result = _resolve(
        archive, "FBL3N_1885/attachments/invoice.pdf", source_identity_verified=False
    )
    assert result.content is None
    assert result.verdict.reason_code == "ATTACHMENT_SOURCE_UNIDENTIFIED"
