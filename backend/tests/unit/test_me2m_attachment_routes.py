"""ME2M attachments on screen: which objects a PO reaches, and the file route's refusals.

Owner 2026-12-09: "next me2m attachments screen"; firefox_2.exe withheld from download.
The real `attachment_file` runs with only authorization and the database faked.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, cast

import pytest

from app.api.v1 import retrieval_routes as rr
from app.contract.catalogue import CATALOGUE
from app.errors.taxonomy import AppError, Category


def test_link_keys_are_sap_link_table_keys() -> None:
    keys = rr.me2m_link_keys("42315089", "6400", {("1150140", "9004"), ("", "")}, {"P390361"})
    assert keys == sorted([
        ("BUS2012", "0042315089"),
        ("LFA1", "0001150140"),
        ("LFB1", "00011501406400"),
        ("LFM1", "00011501409004"),
        ("BUS1001006", "P390361"),
    ])


def test_a_vendor_without_purchasing_organization_has_no_lfm1_key() -> None:
    keys = rr.me2m_link_keys("1", "1885", {("207451", "")}, set())
    assert ("LFA1", "0000207451") in keys
    assert not any(t == "LFM1" for t, _k in keys)


class _Cursor:
    def __init__(self, row: tuple[Any, ...] | None) -> None:
        self.row = row
        self.sql: list[str] = []

    def execute(self, sql: Any, params: Any = None) -> None:
        self.sql.append(str(sql))

    def fetchone(self) -> tuple[Any, ...] | None:
        return self.row


class _Pool:
    def __init__(self, cursor: _Cursor) -> None:
        self.cur = cursor

    @contextmanager
    def connection(self) -> Any:
        cur = self.cur

        class _Conn:
            @contextmanager
            def cursor(self) -> Any:
                yield cur

        yield _Conn()


def _call(monkeypatch: pytest.MonkeyPatch, row: tuple[Any, ...] | None) -> tuple[Any, list[Any]]:
    import app.auth.authorization as authz

    served: list[Any] = []
    monkeypatch.setattr(authz, "authorize_attachment", lambda user: None)
    monkeypatch.setattr(rr, "_require_entry", lambda auth, k: CATALOGUE["ME2M@6400"])
    monkeypatch.setattr(rr, "apply_session_scope", lambda cur, scope: None)
    monkeypatch.setattr(rr, "scope_for_dataset", lambda user, t: None)
    monkeypatch.setattr(rr, "_require_published_version", lambda cur, d: "v1")
    monkeypatch.setattr(rr, "_serve_attachment", lambda *a: served.append(a) or "SERVED")

    class _Settings:
        archive_data_root = "store"

    class _C:
        settings = _Settings()
        pool = _Pool(_Cursor(row))

    auth = cast(Any, type("A", (), {"user": None})())
    try:
        return rr.attachment_file("ME2M@6400", 7, auth, cast(Any, _C())), served
    except AppError as exc:
        return exc, served


def test_a_withheld_file_is_refused_before_it_is_touched(monkeypatch: pytest.MonkeyPatch) -> None:
    got, served = _call(monkeypatch, (
        "downloaded", "ME2M_6400/BUS2012_42315089/firefox_2.exe", 674720, "a" * 64,
        "ATT1", "sf-1", True))
    assert isinstance(got, AppError) and got.category is Category.FILE_WITHHELD
    assert served == []


def test_a_not_delivered_entry_is_answered_as_such(monkeypatch: pytest.MonkeyPatch) -> None:
    got, served = _call(monkeypatch, ("not_downloaded", None, None, None, "ATT1", "sf-1", False))
    assert isinstance(got, AppError) and got.category is Category.ATTACHMENT_NOT_DELIVERED
    assert served == []


def test_an_unknown_attachment_is_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    got, _served = _call(monkeypatch, None)
    assert isinstance(got, AppError) and got.category is Category.FILE_NOT_FOUND


@pytest.mark.parametrize("status", ["downloaded", "note_text_saved"])
def test_a_delivered_file_is_served_from_its_store_path(
    monkeypatch: pytest.MonkeyPatch, status: str,
) -> None:
    got, served = _call(monkeypatch, (
        status, "ME2M_6400/BUS2012_1/a.msg", 10, "b" * 64, "ATT1", "sf-1", False))
    assert got == "SERVED"
    assert served[0][3:6] == ("ME2M_6400/BUS2012_1/a.msg", 10, "b" * 64)


def test_withheld_has_its_own_code() -> None:
    assert Category.FILE_WITHHELD.value == "FILE_004"
