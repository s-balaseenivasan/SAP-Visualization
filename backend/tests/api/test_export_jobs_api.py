"""API-level tests for asynchronous export job submission, polling, cancel, and download."""
from __future__ import annotations

import io
import sys
import time
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.api.main import create_app  # noqa: E402
from app.auth.store import DEV_PASSWORD  # noqa: E402
from app.core.settings import load_settings  # noqa: E402

pytestmark = [pytest.mark.api, pytest.mark.security]


class _FakeCursor:
    def __init__(self, row_count: int) -> None:
        self._row_count = row_count

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, sql: str, params: object = None) -> None:
        self._last_sql = sql

    def fetchall(self) -> list[tuple]:
        return [("INR", self._row_count, Decimal("100.00"))]

    def fetchone(self) -> tuple | None:
        return None


class _FakeConn:
    def __init__(self, row_count: int) -> None:
        self._row_count = row_count

    def __enter__(self) -> _FakeConn:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._row_count)

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None


class _FakePool:
    def __init__(self, row_count: int) -> None:
        self._row_count = row_count

    def connection(self) -> _FakeConn:
        return _FakeConn(self._row_count)


def _login(client: TestClient, username: str) -> None:
    r = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": DEV_PASSWORD},
    )
    assert r.status_code == 200, r.text


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("sap_csrf") or ""}


@pytest.fixture
def patched_app(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    total_rows = 120
    monkeypatch.setattr(
        "app.api.v1.retrieval_routes.SYNCHRONOUS_EXPORT_MAX_ROWS", 50
    )
    monkeypatch.setattr(
        "app.api.v1.retrieval_routes.apply_session_scope", lambda _cur, _scope: None
    )
    monkeypatch.setattr(
        "app.api.v1.retrieval_routes._require_published_version",
        lambda _cur, _ds: "ver-1",
    )
    monkeypatch.setattr(
        "app.api.v1.retrieval_routes._require_wide_rows",
        lambda _cur, _prep, _ver: None,
    )
    monkeypatch.setattr(
        "app.api.v1.retrieval_routes._attachment_summary",
        lambda _cur, _prep, _ver: {},
    )
    monkeypatch.setattr(
        "app.api.v1.retrieval_routes._require_attachment_evidence",
        lambda *_args: None,
    )

    class _DummyQuery:
        sql = "SELECT 'INR', 120, 0"
        params: dict[str, object] = {}

    monkeypatch.setattr(
        "app.api.v1.retrieval_routes._totals_query",
        lambda *_args, **_kwargs: _DummyQuery(),
    )

    def _fake_stream(_cur, _cfg, _criteria, _prepared, *, output_fields, **_kwargs):
        for i in range(total_rows):
            row = {
                "company_code": "6400",
                "accounting_document_number": f"{1900000000 + i:010d}",
                "posting_date": date(2020, 1, 15),
                "amount_company_currency": Decimal("10.00"),
                "transaction_currency_code": "INR",
                "source_currency_code": "INR",
            }
            yield {f: row.get(f, "") for f in output_fields}

    monkeypatch.setattr("app.api.v1.retrieval_routes._stream_every_row", _fake_stream)

    app = create_app(load_settings({"APP_ENV": "local"}), pool=None)
    app.state.container.pool = _FakePool(total_rows)
    return TestClient(app)


def _poll(client: TestClient, job_id: str) -> dict:
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        r = client.get(f"/api/v1/export-jobs/{job_id}")
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        if data["status"] in ("completed", "failed", "cancelled"):
            return data
        time.sleep(0.02)
    raise AssertionError("export job did not finish in time")


class TestAsyncExportEndpoints:
    def test_unauthenticated_requests_are_refused(self, patched_app: TestClient) -> None:
        assert patched_app.get("/api/v1/export-jobs/abc").status_code == 401
        assert patched_app.get("/api/v1/export-jobs/abc/download").status_code == 401
        assert patched_app.post("/api/v1/export-jobs/abc/cancel").status_code == 401

    def test_large_preview_succeeds_and_async_excel_downloads(
        self, patched_app: TestClient
    ) -> None:
        _login(patched_app, "archive_analyst")
        body = {
            "mode": "A",
            "start_date": "2019-01-01",
            "end_date": "2020-12-31",
            "columns": [
                "company_code",
                "accounting_document_number",
                "posting_date",
                "amount_company_currency",
            ],
        }
        preview = patched_app.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/export",
            json=body,
            headers=_csrf(patched_app),
        )
        assert preview.status_code == 200, preview.text
        pdata = preview.json()["data"]
        assert pdata["row_count"] == 120
        assert pdata["async_required"] is True
        assert pdata["synchronous_max_rows"] == 50

        started = patched_app.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/export",
            json={**body, "acknowledge_format": True},
            headers=_csrf(patched_app),
        )
        assert started.status_code == 202, started.text
        job = started.json()["data"]
        assert started.json()["meta"]["async_job"] is True

        done = _poll(patched_app, job["job_id"])
        assert done["status"] == "completed"
        assert done["rows_written"] == 120

        dl = patched_app.get(f"/api/v1/export-jobs/{job['job_id']}/download")
        assert dl.status_code == 200, dl.text
        assert dl.headers["X-Export-Row-Count"] == "120"
        assert dl.headers["Content-Disposition"].startswith("attachment;")
        wb = openpyxl.load_workbook(io.BytesIO(dl.content))
        assert wb["FBL1N"].max_row - 1 == 120
        wb.close()

    def test_large_csv_export_delivers_zip_archive(
        self, patched_app: TestClient
    ) -> None:
        _login(patched_app, "archive_analyst")
        started = patched_app.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/export",
            json={
                "mode": "A",
                "start_date": "2019-01-01",
                "end_date": "2020-12-31",
                "format": "csv",
                "acknowledge_format": True,
                "columns": ["company_code", "accounting_document_number"],
            },
            headers=_csrf(patched_app),
        )
        assert started.status_code == 202, started.text
        job_id = started.json()["data"]["job_id"]
        done = _poll(patched_app, job_id)
        assert done["status"] == "completed"

        dl = patched_app.get(f"/api/v1/export-jobs/{job_id}/download")
        assert dl.status_code == 200
        assert dl.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
            csvs = [n for n in zf.namelist() if n.endswith(".csv")]
            assert len(csvs) == 1
            assert "manifest.txt" in zf.namelist()

    def test_owner_isolation_csrf_and_permission_checks(
        self, patched_app: TestClient
    ) -> None:
        _login(patched_app, "archive_analyst")
        started = patched_app.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/export",
            json={
                "mode": "A",
                "start_date": "2019-01-01",
                "end_date": "2020-12-31",
                "acknowledge_format": True,
            },
            headers=_csrf(patched_app),
        )
        assert started.status_code == 202
        job_id = started.json()["data"]["job_id"]
        _poll(patched_app, job_id)

        # Missing CSRF on cancel -> 401.
        assert patched_app.post(f"/api/v1/export-jobs/{job_id}/cancel").status_code == 401

        # Unknown job id -> 404.
        assert patched_app.get("/api/v1/export-jobs/does-not-exist").status_code == 404

        # Another active user cannot access another user's job -> 404.
        _login(patched_app, "archive_viewer")
        assert patched_app.get(f"/api/v1/export-jobs/{job_id}").status_code == 404
        assert patched_app.get(f"/api/v1/export-jobs/{job_id}/download").status_code == 404
        assert (
            patched_app.post(
                f"/api/v1/export-jobs/{job_id}/cancel",
                headers=_csrf(patched_app),
            ).status_code
            == 404
        )
