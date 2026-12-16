"""Regression tests for Phase 2 backend remediation tasks."""
from __future__ import annotations

import base64
import json
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.store import DEV_PASSWORD
from app.core.settings import load_settings
from app.errors.db_mapping import map_db_exception
from app.errors.taxonomy import Category

pytestmark = [pytest.mark.api, pytest.mark.security]


class _FakePgError(Exception):
    def __init__(self, sqlstate: str) -> None:
        self.sqlstate = sqlstate
        super().__init__(f"pg error {sqlstate}")


def _client(db_name: str = "sap_provision_test") -> TestClient:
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


def _encode_cursor(values: list[object]) -> str:
    raw = json.dumps(values).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


class TestSqlstateClass22Mapping:
    @pytest.mark.parametrize("state", ["22P02", "22007", "22003", "22012"])
    def test_class_22_maps_to_selection_invalid(self, state: str) -> None:
        err = map_db_exception(_FakePgError(state))
        assert err.category is Category.SELECTION_INVALID
        assert err.status == 400


class TestAdminUserIdUuidValidation:
    @pytest.mark.parametrize(
        ("suffix", "body"),
        [
            ("password", {"password": "ValidPassword123!"}),
            ("activation", {"is_active": False}),
        ],
    )
    def test_malformed_user_id_returns_400_when_pool_configured(
        self, suffix: str, body: dict,
    ) -> None:
        client = _client()
        client.app.state.container.pool = MagicMock()
        try:
            r = client.post(
                f"/api/v1/admin/users/not-a-uuid/{suffix}",
                json=body,
                headers=_csrf(client),
            )
        finally:
            client.app.state.container.pool = None
        assert r.status_code == 400, r.text
        assert r.json()["code"] == "SEL_001"


class TestSortAndCursorValidation:
    def test_descending_sort_with_cursor_refused_with_400(self) -> None:
        client = _client()
        cursor = _encode_cursor(["2024-01-01", "6400", "100", 2024, 1, 1])
        r = client.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
            json={
                "mode": "A",
                "start_date": "2024-01-01",
                "end_date": "2024-01-31",
                "sort": ["posting_date:desc"],
                "cursor": cursor,
            },
            headers=_csrf(client),
        )
        assert r.status_code == 400, r.text
        assert r.json()["code"] == "SEL_001"

    def test_cursor_arity_mismatch_returns_400_not_500(self) -> None:
        cur = MagicMock()
        # _require_published_version -> fetchone() returns ('v1',)
        cur.fetchone.return_value = ("v1",)
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value = cur
        pool = MagicMock()
        pool.connection.return_value.__enter__.return_value = conn

        client = _client()
        client.app.state.container.pool = pool
        try:
            r = client.post(
                "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
                json={
                    "mode": "A",
                    "start_date": "2024-01-01",
                    "end_date": "2024-01-31",
                    "cursor": _encode_cursor(["only-one-value"]),
                },
                headers=_csrf(client),
            )
        finally:
            client.app.state.container.pool = None
        assert r.status_code == 400, r.text
        assert r.json()["code"] == "SEL_001"


class TestInputLengthLimits:
    def test_oversized_cursor_rejected_at_edge(self) -> None:
        client = _client()
        r = client.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
            json={
                "mode": "A",
                "start_date": "2024-01-01",
                "end_date": "2024-01-31",
                "cursor": "A" * 5000,
            },
            headers=_csrf(client),
        )
        assert r.status_code == 400
        assert r.json()["code"] == "SEL_001"

    def test_oversized_filter_value_rejected_at_edge(self) -> None:
        client = _client()
        r = client.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
            json={
                "mode": "A",
                "start_date": "2024-01-01",
                "end_date": "2024-01-31",
                "filters": [{"field": "vendor_code", "operator": "eq", "value": "x" * 2000}],
            },
            headers=_csrf(client),
        )
        assert r.status_code == 400
        assert r.json()["code"] == "SEL_001"

    def test_oversized_admin_search_query_rejected(self) -> None:
        client = _client()
        r = client.get("/api/v1/admin/users", params={"search": "a" * 300})
        assert r.status_code == 400
        assert r.json()["code"] == "SEL_001"
