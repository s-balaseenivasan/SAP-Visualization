"""ME2M attachment evidence (revision 0079): the importer's pure rules.

Owner 2026-12-09: import ME2M's attachment records and withhold the `firefox_2.exe`
file from download.
"""
from __future__ import annotations

import pytest

from app.importer.me2m_attachment_import import (
    Me2mAttachmentRefused,
    attachment_rows,
    withheld_reason,
)


def _row(**over: str) -> dict[str, str]:
    base = {
        "dataset_id": "ME2M_6400", "company_code": "6400", "object_category": "purchase order",
        "object_key": "0042315089", "sap_object_type": "BUS2012", "entry_number": "2",
        "attachment_status": "downloaded", "attachment_kind": "Attachment of Type MSG",
        "attachment_title": "t", "created_by_user": "U", "created_on_date": "2024-01-23",
        "attachment_relative_path": "6400/BUS2012_42315089/a.msg", "size_bytes": "10",
        "sha256": "a" * 64, "status_reason": "", "linked_item_count": "2",
        "linked_doc_count": "1", "linked_items_preview": "42315089/10; 42315089/20",
    }
    base.update(over)
    return base


def test_the_store_path_drops_the_company_folder_for_the_tcode_folder() -> None:
    (r,) = attachment_rows([_row()], "6400")
    assert r["archive_relative_path"] == "ME2M_6400/BUS2012_42315089/a.msg"
    assert r["download_withheld"] is False and r["download_withheld_reason"] is None


@pytest.mark.parametrize("name", ["firefox_2.exe", "X.EXE", "setup.msi", "run.bat"])
def test_an_executable_is_kept_but_withheld(name: str) -> None:
    (r,) = attachment_rows([_row(attachment_relative_path=f"6400/BUS2012_1/{name}")], "6400")
    assert r["download_withheld"] is True
    assert "never served" in r["download_withheld_reason"]


@pytest.mark.parametrize("name", ["a.msg", "b.pdf", "NOTE_LT_1.txt", "scan.JPG", "exe_notes.txt"])
def test_a_document_is_not_withheld(name: str) -> None:
    assert withheld_reason(f"ME2M_6400/BUS2012_1/{name}") is None


def test_not_delivered_rows_are_kept_without_a_file() -> None:
    (r,) = attachment_rows([_row(attachment_status="not_downloaded", attachment_relative_path="",
                                 sha256="", size_bytes="0", status_reason="private note")], "6400")
    assert r["archive_relative_path"] is None and r["size_bytes"] is None
    assert r["attachment_status"] == "not_downloaded"


def test_only_the_requested_company_and_manifest_order() -> None:
    rows = attachment_rows([_row(), _row(dataset_id="ME2M_1885", company_code="1885",
                                         attachment_relative_path="1885/X/b.msg"), _row()], "6400")
    assert [r["source_record_number"] for r in rows] == [1, 3]


@pytest.mark.parametrize("over", [
    {"attachment_status": "downloaded", "attachment_relative_path": ""},
    {"attachment_status": "listed"},
    {"attachment_relative_path": "1885/BUS2012_1/a.msg"},
    {"dataset_id": "ME2M_1885"},
])
def test_refuses_a_row_that_breaks_the_evidence_rules(over: dict[str, str]) -> None:
    with pytest.raises(Me2mAttachmentRefused):
        attachment_rows([_row(**over)], "6400")
