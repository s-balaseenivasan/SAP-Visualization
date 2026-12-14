"""Request-level behaviour of the authentication endpoints.

These are `api`-marked rather than unit tests on purpose: cookie flags,
CSRF enforcement and the problem+json shape are request-context
behaviour, and R-56/R-57 record that testing them at unit level proves
nothing about what the server actually sends.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.store import DEV_PASSWORD
from app.core.settings import load_settings

VIEWER = "archive_viewer"
ANALYST = "archive_analyst"
ADMIN = "archive_admin"


@pytest.fixture
def client() -> TestClient:
    settings = load_settings({"APP_ENV": "local"})
    # No pool: every route here is reachable without PostgreSQL, and a
    # test that silently needed a database would fail for the wrong reason.
    return TestClient(create_app(settings, pool=None))


def _login(client: TestClient, username: str = VIEWER, password: str | None = None):
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password or DEV_PASSWORD},
    )


def _csrf(client: TestClient) -> str:
    return client.cookies.get("sap_csrf") or ""


pytestmark = pytest.mark.api


class TestLogin:
    def test_valid_credentials_return_the_user(self, client: TestClient) -> None:
        r = _login(client)
        assert r.status_code == 200
        body = r.json()
        assert body["data"]["username"] == VIEWER
        assert body["data"]["role"] == "user"
        assert body["data"]["is_admin"] is False
        assert body["meta"]["contract_version"]

    def test_the_response_never_contains_the_password_hash(
        self, client: TestClient
    ) -> None:
        text = _login(client).text
        assert "argon2" not in text.lower()
        assert "password_hash" not in text
        assert DEV_PASSWORD not in text

    def test_a_wrong_password_is_rejected(self, client: TestClient) -> None:
        r = _login(client, password="not-the-password")
        assert r.status_code == 401
        assert r.json()["code"] == "AUTH_002"

    def test_an_unknown_user_is_indistinguishable_from_a_wrong_password(
        self, client: TestClient
    ) -> None:
        """A different code or message here would enumerate usernames."""
        unknown = _login(client, username="no_such_person")
        wrong = _login(client, password="wrong")
        assert unknown.status_code == wrong.status_code == 401
        assert unknown.json()["code"] == wrong.json()["code"]
        assert unknown.json()["detail"] == wrong.json()["detail"]

    def test_the_error_body_is_problem_json(self, client: TestClient) -> None:
        r = _login(client, password="wrong")
        body = r.json()
        for required in ("type", "title", "status", "detail", "code"):
            assert required in body

    def test_an_oversized_password_is_rejected_at_the_edge(
        self, client: TestClient
    ) -> None:
        """Bounded before Argon2 sees it: a 10 MB password is a DoS.

        400 rather than FastAPI's default 422: this application maps
        every request-validation failure onto its own taxonomy so the
        client has ONE error contract. Asserting the project's mapping
        rather than the framework's default is the point.
        """
        r = client.post(
            "/api/v1/auth/login",
            json={"username": VIEWER, "password": "x" * 5000},
        )
        assert r.status_code == 400
        assert r.json()["code"] == "SEL_001"


class TestSessionCookies:
    def test_the_session_cookie_is_httponly(self, client: TestClient) -> None:
        r = _login(client)
        header = "".join(
            v for k, v in r.headers.items() if k.lower() == "set-cookie"
        )
        raw = r.headers.get_list("set-cookie")
        session = next(c for c in raw if c.startswith("sap_session="))
        assert "HttpOnly" in session
        assert "Path=/" in session
        assert "SameSite" in session
        del header

    def test_the_csrf_cookie_is_readable_by_the_page(
        self, client: TestClient
    ) -> None:
        """Double-submit requires the page to read and echo it."""
        r = _login(client)
        csrf = next(
            c for c in r.headers.get_list("set-cookie")
            if c.startswith("sap_csrf=")
        )
        assert "HttpOnly" not in csrf

    def test_cookies_are_cleared_on_logout(self, client: TestClient) -> None:
        _login(client)
        r = client.post(
            "/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)}
        )
        assert r.status_code == 200
        assert client.cookies.get("sap_session") in (None, "")


class TestCurrentUser:
    def test_without_a_session_it_refuses(self, client: TestClient) -> None:
        r = client.get("/api/v1/auth/me")
        assert r.status_code == 401
        assert r.json()["code"] == "AUTH_001"

    def test_with_a_session_it_returns_the_account(
        self, client: TestClient
    ) -> None:
        _login(client, ANALYST)
        r = client.get("/api/v1/auth/me")
        assert r.status_code == 200
        assert r.json()["data"]["username"] == ANALYST

    def test_it_reports_the_role_and_nothing_about_grants(
        self, client: TestClient
    ) -> None:
        """Revision 0064: two roles, no per-user scope. The UI is told the
        role only; there are no grant lists left to drift from the server."""
        _login(client, ANALYST)
        data = client.get("/api/v1/auth/me").json()["data"]
        assert data["role"] == "user"
        assert data["is_admin"] is False
        for retired in ("roles", "permissions", "company_codes",
                        "source_systems", "t_codes"):
            assert retired not in data

    def test_an_administrator_is_reported_as_one(
        self, client: TestClient
    ) -> None:
        _login(client, "archive_admin")
        data = client.get("/api/v1/auth/me").json()["data"]
        assert data["role"] == "administrator"
        assert data["is_admin"] is True

    def test_it_reports_the_idle_window_the_server_enforces(
        self, client: TestClient
    ) -> None:
        """The frontend warns before the idle timeout fires, so it must be
        told the SAME window the session manager applies - not a copy of
        the default, which would drift the moment the setting changes."""
        login_data = _login(client).json()["data"]
        me_data = client.get("/api/v1/auth/me").json()["data"]
        expected = int(
            client.app.state.container.auth.sessions.idle_timeout.total_seconds()
        )
        assert login_data["idle_timeout_seconds"] == expected
        assert me_data["idle_timeout_seconds"] == expected
        assert expected > 0

    def test_a_revoked_session_stops_working(self, client: TestClient) -> None:
        _login(client)
        client.post(
            "/api/v1/auth/logout", headers={"X-CSRF-Token": _csrf(client)}
        )
        assert client.get("/api/v1/auth/me").status_code == 401


class TestCsrf:
    def test_a_state_changing_request_without_a_token_is_refused(
        self, client: TestClient
    ) -> None:
        _login(client)
        r = client.post("/api/v1/auth/logout")
        assert r.status_code == 401

    def test_a_mismatched_token_is_refused(self, client: TestClient) -> None:
        _login(client)
        r = client.post(
            "/api/v1/auth/logout", headers={"X-CSRF-Token": "not-the-token"}
        )
        assert r.status_code == 401

    def test_a_safe_method_needs_no_token(self, client: TestClient) -> None:
        _login(client)
        assert client.get("/api/v1/auth/me").status_code == 200

    def test_login_itself_needs_no_token(self, client: TestClient) -> None:
        """There is no session to protect yet; requiring one would make
        the first sign-in impossible."""
        assert _login(client).status_code == 200


class TestRateLimiting:
    def test_repeated_failures_eventually_lock_the_account(
        self, client: TestClient
    ) -> None:
        codes = [
            _login(client, password=f"wrong-{i}").json()["code"]
            for i in range(12)
        ]
        assert "RATE_001" in codes, (
            f"no rate limit triggered after 12 failures: {set(codes)}"
        )

    def test_the_lockout_response_carries_retry_guidance(
        self, client: TestClient
    ) -> None:
        last = None
        for i in range(12):
            r = _login(client, password=f"wrong-{i}")
            if r.json().get("code") == "RATE_001":
                last = r
                break
        assert last is not None
        assert "retry_after" in last.json() or "Retry-After" in last.headers


class TestContractSurface:
    def test_the_contract_version_is_served(self, client: TestClient) -> None:
        r = client.get("/api/v1/contract")
        assert r.status_code == 200
        assert r.json()["data"]["version"]

    def test_every_success_response_uses_the_envelope(
        self, client: TestClient
    ) -> None:
        _login(client, ANALYST)
        for path in ("/api/v1/auth/me", "/api/v1/catalogue", "/api/v1/contract"):
            body = client.get(path).json()
            assert "data" in body, path
            assert "meta" in body, path


class TestBindParameterRewriting:
    """`:name` -> `%(name)s` must not eat PostgreSQL's `::` cast.

    Regression guard for a real defect: the first version of the rewrite
    turned `fiscal_year::int` into `fiscal_year:%(int)s`, corrupting
    every fiscal-mode query. It was invisible to unit tests with a mocked
    cursor and only surfaced against real SQL.
    """

    def test_a_cast_is_preserved(self) -> None:
        from app.api.v1.retrieval_routes import _to_pyformat

        out = _to_pyformat("(a::int * 100) + b::int BETWEEN :lo AND :hi")
        assert "::int" in out
        assert "%(int)s" not in out
        assert out.count("%(") == 2

    def test_plain_parameters_are_rewritten(self) -> None:
        from app.api.v1.retrieval_routes import _to_pyformat

        assert _to_pyformat("x = :start_date") == "x = %(start_date)s"

    def test_a_triple_colon_is_not_a_parameter(self) -> None:
        from app.api.v1.retrieval_routes import _to_pyformat

        assert "%(" not in _to_pyformat("a::text::varchar")
