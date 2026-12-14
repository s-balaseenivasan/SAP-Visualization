"""Production must fail closed: HTTPS only, and never the development accounts.

Both controls were found missing on 2026-12-10:

* `security.require_tls` was validated true in production and read by
  nothing, so the app served plain HTTP;
* a production app with no database pool fell back to `development_users()`,
  whose password is in source control, so `archive_admin` could sign in.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.store import DEV_PASSWORD
from app.core.settings import Environment, load_settings

pytestmark = [pytest.mark.api, pytest.mark.security]


def _settings(env: Environment, *, require_tls: bool):
    base = load_settings({"APP_ENV": "local"})
    security = base.security.model_copy(update={"require_tls": require_tls})
    return base.model_copy(update={"environment": env, "security": security})


def _login(client: TestClient, username: str = "archive_admin"):
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": DEV_PASSWORD},
    )


class TestHttpsIsRequired:
    def test_plain_http_is_refused_with_the_reason(self) -> None:
        app = create_app(_settings(Environment.PRODUCTION, require_tls=True))
        r = TestClient(app, base_url="http://archive.example").get("/api/v1/meta")
        assert r.status_code == 400
        assert r.json()["code"] == "SEC_TLS_REQUIRED"
        assert "https" in r.json()["detail"].lower()

    def test_login_over_http_never_reaches_authentication(self) -> None:
        app = create_app(_settings(Environment.PRODUCTION, require_tls=True))
        r = _login(TestClient(app, base_url="http://archive.example"))
        assert r.status_code == 400
        assert r.json()["code"] == "SEC_TLS_REQUIRED"

    def test_https_is_served_and_carries_hsts(self) -> None:
        app = create_app(_settings(Environment.PRODUCTION, require_tls=True))
        r = TestClient(app, base_url="https://archive.example").get("/api/v1/meta")
        assert r.status_code == 200
        assert "max-age=" in r.headers["strict-transport-security"]

    def test_health_probes_work_over_http(self) -> None:
        app = create_app(_settings(Environment.PRODUCTION, require_tls=True))
        r = TestClient(app, base_url="http://10.0.0.5").get("/health/live")
        assert r.status_code == 200

    def test_development_is_unaffected(self) -> None:
        app = create_app(_settings(Environment.LOCAL, require_tls=False))
        r = TestClient(app).get("/api/v1/meta")
        assert r.status_code == 200
        assert "strict-transport-security" not in r.headers


class TestProductionNeverLoadsDevelopmentAccounts:
    @pytest.mark.parametrize("env", [Environment.PRODUCTION, Environment.STAGING])
    def test_no_pool_means_nobody_signs_in(self, env: Environment) -> None:
        app = create_app(_settings(env, require_tls=False), pool=None)
        client = TestClient(app)
        for username in ("archive_admin", "archive_analyst", "archive_viewer"):
            r = _login(client, username)
            assert r.status_code == 401, (username, r.text)

    def test_development_still_has_its_fixture_accounts(self) -> None:
        """The other direction: local work and the no-DB suites need them."""
        app = create_app(_settings(Environment.LOCAL, require_tls=False), pool=None)
        assert _login(TestClient(app)).status_code == 200
