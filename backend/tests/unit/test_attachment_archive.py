from __future__ import annotations

import csv
import hashlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.api.deps import AppContainer, Authenticated
from app.api.v1 import attachment_routes
from app.attachments.archive_index import read_archive_index
from app.attachments.record_filter import record_attachment_filter
from app.attachments.record_links import matching_files
from app.auth.models import UserAccount
from app.errors.taxonomy import AppError, Category


def _make_index(root: Path, rows: list[tuple[str, str, str]]) -> None:
    with (root / "_index.tsv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(("t_code", "relative_path", "size_bytes", "sha256"))
        writer.writerows((folder, name, 1, digest) for folder, name, digest in rows)


@pytest.mark.parametrize("name", ["../other.pdf", "C:/other.pdf", "/other.pdf", "x/../other.pdf"])
def test_archive_index_cannot_point_outside_the_collection(tmp_path: Path, name: str) -> None:
    _make_index(tmp_path, [("ME2M_6400", name, "a" * 64)])
    with pytest.raises(ValueError, match="Invalid attachment index path"):
        read_archive_index(tmp_path)


def test_invoice_links_use_the_complete_sap_object_key(tmp_path: Path) -> None:
    _make_index(tmp_path, [
        ("KSB1_6400", "BUS2081_51029893872022/invoice.pdf", "a" * 64),
        ("KSB1_6400", "BUS2081_51029893872023/different-year.pdf", "b" * 64),
        ("KSB1_6400", "BUS2017_51029893872022/material-document.pdf", "c" * 64),
        ("KSB1_1885", "BUS2081_51029893872022/different-company.pdf", "d" * 64),
    ])
    row = {
        "originating_document_number": "5102989387",
        "reference_transaction_code": "RMRP",
        "reference_fiscal_year": 2022,
        "reference_company_code": "6400",
    }
    files = read_archive_index(tmp_path)
    assert [file.title for file in matching_files("KSB1_6400", "6400", row, files)] == ["invoice.pdf"]
    assert matching_files("KSB1_6400", "6400", row | {"reference_fiscal_year": None}, files) == []


def test_with_attachment_filter_binds_only_the_keys_of_present_openable_files(tmp_path: Path) -> None:
    _make_index(tmp_path, [
        ("ME80FN_6400", "BUS2012_10/present.pdf", "a" * 64),
        ("ME80FN_6400", "BUS2012_20/missing.pdf", "b" * 64),
        ("ME80FN_6400", "BUS2012_30/withheld.exe", "c" * 64),
    ])
    for name in ("BUS2012_10/present.pdf", "BUS2012_30/withheld.exe"):
        path = tmp_path / "ME80FN_6400" / name
        path.parent.mkdir(parents=True)
        path.write_bytes(b"a")
    query = record_attachment_filter(tmp_path, "ME80FN_6400", "materials_management.me80fn_report", "6400", set())
    assert list(query.params.values()) == [["10"]]
    assert "purchasing_document_number" in query.sql


def test_file_open_requires_a_link_to_the_requested_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    withheld = "a" * 64
    checksum = hashlib.sha256(b"a").hexdigest()
    _make_index(tmp_path, [
        ("ME80FN_6400", "BUS2012_10/purchase-order.pdf", checksum),
        ("ME80FN_6400", "BUS2012_10/program.exe", withheld),
        ("ME80FN_6400", "BUS2012_10/renamed.pdf", withheld),
        ("ME80FN_6400", "BUS2012_15/other.pdf", "c" * 64),
    ])

    target = tmp_path / "ME80FN_6400" / "BUS2012_10" / "purchase-order.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"a")
    files = {file.title: file for file in read_archive_index(tmp_path).values()}
    linked = [file for file in files.values() if file.reference == "BUS2012_10"]
    monkeypatch.setattr(attachment_routes, "_record_files", lambda _key, record, *_: (linked if record == 7 else [], {withheld}))
    c = cast(AppContainer, SimpleNamespace(settings=SimpleNamespace(archive_data_root=tmp_path)))
    user = Authenticated(UserAccount("id", "archive", "", "Archive"), cast(Any, None))
    key = "ME80FN@6400"
    summary = attachment_routes.row_attachments(key, 7, user, c)["data"]
    assert {file["title"] for file in summary} == {"purchase-order.pdf", "program.exe", "renamed.pdf"}
    assert {file["title"] for file in summary if file["withheld"]} == {"program.exe", "renamed.pdf"}
    for filename, record_id, reason in (
        ("renamed.pdf", 7, Category.FILE_WITHHELD),
        ("other.pdf", 7, Category.FILE_NOT_FOUND),
        ("purchase-order.pdf", 8, Category.FILE_NOT_FOUND),
    ):
        with pytest.raises(AppError) as error:
            attachment_routes.row_attachment(key, record_id, files[filename].attachment_id, user, c)
        assert error.value.category is reason
    response = attachment_routes.row_attachment(key, 7, files["purchase-order.pdf"].attachment_id, user, c)
    assert response.body == b"a"
