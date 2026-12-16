"""Synthetic fixtures must be unreachable on retrieval and attachment routes
when the server serves the real archive (`historical_data`).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.store import DEV_PASSWORD
from app.core.settings import load_settings

pytestmark = [pytest.mark.api, pytest.mark.security]


def _client_for_db(db_name: str) -> TestClient:
    settings = load_settings({"APP_ENV": "local", "DB_NAME": db_name})
    client = TestClient(create_app(settings, pool=None))
    r = client.post(
        "/api/v1/auth/login",
        json={"username": "archive_admin", "password": DEV_PASSWORD},
    )
    assert r.status_code == 200, r.text
    return client


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("sap_csrf") or ""}


class TestSyntheticFixtureGate:
    @pytest.mark.parametrize(
        ("method", "path", "body"),
        [
            (
                "POST",
                "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
                {"mode": "A", "start_date": "2024-01-01", "end_date": "2024-01-31", "page_size": 10},
            ),
            (
                "POST",
                "/api/v1/reports/FBL1N@6400-SYNTHETIC/export",
                {"mode": "A", "start_date": "2024-01-01", "end_date": "2024-01-31", "format": "csv", "scope": "filtered"},
            ),
            ("GET", "/api/v1/reports/FBL1N@6400-SYNTHETIC/values/company_code", None),
            ("GET", "/api/v1/reports/FBL1N@6400-SYNTHETIC/row-attachments/1", None),
        ],
    )
    def test_synthetic_fixture_refused_when_serving_real_archive(
        self, method: str, path: str, body: dict | None,
    ) -> None:
        client = _client_for_db("historical_data")
        if method == "GET":
            r = client.get(path)
        else:
            r = client.post(path, json=body, headers=_csrf(client))
        assert r.status_code == 403, r.text
        assert r.json()["code"] == "AUTHZ_004"

    def test_synthetic_fixture_still_reachable_in_non_production_db(self) -> None:
        client = _client_for_db("sap_provision_test")
        r = client.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
            json={"mode": "A", "start_date": "2024-01-01", "end_date": "2024-01-31", "page_size": 10},
            headers=_csrf(client),
        )
        # No pool -> DB_001, NOT AUTHZ_004 (the fixture gate admitted it).
        assert r.status_code == 503, r.text
        assert r.json()["code"] == "DB_001"
