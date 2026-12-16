"""Regression tests for Phase 1 security remediation tasks 1.2 and 1.3."""
from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.rate_limit import LoginRateLimiter, RateLimitPolicy
from app.auth.store import DEV_PASSWORD
from app.core.settings import load_settings

pytestmark = [pytest.mark.api, pytest.mark.security]


def _client() -> TestClient:
    return TestClient(create_app(load_settings({"APP_ENV": "local"}), pool=None))


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("sap_csrf") or ""}


class TestRateLimiterNormalizationAndBounds:
    def test_case_and_whitespace_variants_share_lockout_bucket(
        self,
    ) -> None:
        client = _client()
        variants = [
            "Archive_Viewer",
            " archive_viewer ",
            "ARCHIVE_VIEWER",
            "archive_VIEWER",
            "archive_viewer",
        ]
        codes = [
            client.post(
                "/api/v1/auth/login",
                json={"username": name, "password": "wrong-password-1"},
            ).json()["code"]
            for name in variants
        ]
        assert codes[-1] == "RATE_001", codes
        # Follow-up attempt with canonical casing must also be blocked.
        r = client.post(
            "/api/v1/auth/login",
            json={"username": "archive_viewer", "password": DEV_PASSWORD},
        )
        assert r.status_code == 429
        assert r.json()["code"] == "RATE_001"

    def test_rate_limiter_bounds_tracked_keys(self) -> None:
        limiter = LoginRateLimiter(
            RateLimitPolicy(max_user_failures=5, max_ip_failures=50),
            max_tracked_keys=10,
        )
        now = datetime.now(UTC)
        for i in range(25):
            limiter.record_failure(f"user_{i}", f"10.0.0.{i}", now)
        assert len(limiter._users) <= 10
        assert len(limiter._ips) <= 10


class TestAdminPasswordResetClearsRateLimiter:
    def test_admin_reset_clears_in_memory_user_lockout(self) -> None:
        target_uid = "11111111-1111-1111-1111-111111111111"
        admin_uid = "33333333-3333-3333-3333-333333333333"

        cur = MagicMock()
        # user_summary -> UserRow tuple (10 cols)
        cur.fetchone.return_value = (
            target_uid, "archive_viewer", "Archive Viewer", None, None,
            True, None, None, False, False,
        )
        cur.rowcount = 1
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value = cur
        pool = MagicMock()
        pool.connection.return_value.__enter__.return_value = conn

        app = create_app(load_settings({"APP_ENV": "local"}), pool=None)
        client = TestClient(app)

        # Trip rate limit for archive_viewer.
        for i in range(5):
            client.post(
                "/api/v1/auth/login",
                json={"username": "archive_viewer", "password": f"bad-{i}"},
            )
        locked = client.post(
            "/api/v1/auth/login",
            json={"username": "archive_viewer", "password": DEV_PASSWORD},
        )
        assert locked.status_code == 429

        # Admin signs in and resets password while pool is wired for admin route.
        admin_login = client.post(
            "/api/v1/auth/login",
            json={"username": "archive_admin", "password": DEV_PASSWORD},
        )
        assert admin_login.status_code == 200
        assert admin_login.json()["data"]["user_id"] == admin_uid

        app.state.container.pool = pool
        try:
            reset_resp = client.post(
                f"/api/v1/admin/users/{target_uid}/password",
                json={"password": "NewValidPassword123!"},
                headers=_csrf(client),
            )
        finally:
            app.state.container.pool = None

        assert reset_resp.status_code == 200, reset_resp.text
        # In-memory lockout for archive_viewer must be cleared now.
        assert not app.state.container.auth._limiter.is_locked(
            "archive_viewer", datetime.now(UTC)
        )


class TestLogoutAuditAttribution:
    def test_logout_records_user_id_and_username(self) -> None:
        client = _client()
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "archive_viewer", "password": DEV_PASSWORD},
        )
        assert login_resp.status_code == 200

        out = client.post("/api/v1/auth/logout", headers=_csrf(client))
        assert out.status_code == 200

        events = client.app.state.container.auth.audit.events
        logout_event = events[-1]
        assert logout_event.event_type == "LOGOUT"
        assert logout_event.outcome == "SUCCESS"
        assert logout_event.user_id == "11111111-1111-1111-1111-111111111111"
        assert logout_event.username == "archive_viewer"
