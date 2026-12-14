"""PDF export through the real route: preview, download and refusal.

Uses the same fake pool as `test_export_jobs_api.py` so the route, the
authorization, the CSRF check and the format decision all run for real.
"""
from __future__ import annotations

import io

import pypdf
import pytest
from fastapi.testclient import TestClient

from tests.api.test_export_jobs_api import _csrf, _login, patched_app  # noqa: F401

pytestmark = [pytest.mark.api]

URL = "/api/v1/reports/FBL1N@6400-SYNTHETIC/export"
BODY = {
    "mode": "A",
    "start_date": "2019-01-01",
    "end_date": "2020-12-31",
    "format": "pdf",
    "columns": ["company_code", "accounting_document_number", "posting_date"],
}


@pytest.fixture
def pdf_app(patched_app: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:  # noqa: F811
    # The shared fixture lowers the background threshold to 50 rows to
    # exercise jobs; a PDF (<= 5,000 rows) always runs interactively, so
    # restore the real threshold here.
    monkeypatch.setattr("app.api.v1.retrieval_routes.SYNCHRONOUS_EXPORT_MAX_ROWS", 100_000)
    return patched_app


def test_pdf_preview_then_download(pdf_app: TestClient) -> None:
    _login(pdf_app, "archive_analyst")
    preview = pdf_app.post(URL, json=BODY, headers=_csrf(pdf_app))
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert data["format"] == "pdf"
    assert "PDF document" in data["notice"]

    done = pdf_app.post(URL, json={**BODY, "acknowledge_format": True}, headers=_csrf(pdf_app))
    assert done.status_code == 200, done.text
    assert done.headers["content-type"] == "application/pdf"
    assert done.headers["X-Export-Format"] == "pdf"
    assert done.headers["X-Export-Row-Count"] == "120"
    assert done.headers["Content-Disposition"].endswith('.pdf"')
    pages = [p.extract_text() for p in pypdf.PdfReader(io.BytesIO(done.content)).pages]
    body = "\n".join(pages[1:])
    assert "1900000000" in body and "1900000119" in body
    assert "SYNTHETIC DEVELOPMENT DATA" in pages[0]


def test_pdf_over_the_limit_is_refused_at_preview(
    pdf_app: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.export.format_decision.PDF_MAX_ROWS", 100)
    _login(pdf_app, "archive_analyst")
    r = pdf_app.post(URL, json=BODY, headers=_csrf(pdf_app))
    assert r.status_code == 400, r.text
    problem = r.json()
    assert problem["code"] == "EXP_002"
    assert "Excel or CSV" in problem["detail"]
