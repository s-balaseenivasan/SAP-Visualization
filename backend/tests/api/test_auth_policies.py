"""Tests enforcing must_change_password and local_auth_require_mfa (ADR-018)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.models import Role, UserAccount
from app.auth.passwords import hash_password
from app.auth.store import DEV_PASSWORD, InMemoryUserStore
from app.core.settings import Environment, load_settings

pytestmark = [pytest.mark.api, pytest.mark.security]


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("sap_csrf") or ""}


class TestMustChangePasswordPolicy:
    def test_user_with_must_change_password_cannot_access_archive_until_changed(
        self,
    ) -> None:
        app = create_app(load_settings({"APP_ENV": "local"}), pool=None)
        app.state.container.auth._users = InMemoryUserStore([
            UserAccount(
                user_id="44444444-4444-4444-4444-444444444444",
                username="temp_user",
                password_hash=hash_password(DEV_PASSWORD),
                display_name="Temp User",
                roles=(Role.USER,),
                must_change_password=True,
            ),
        ])
        client = TestClient(app)

        login = client.post(
            "/api/v1/auth/login",
            json={"username": "temp_user", "password": DEV_PASSWORD},
        )
        assert login.status_code == 200, login.text
        assert login.json()["data"]["must_change_password"] is True

        # Allowed: /auth/me
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["data"]["must_change_password"] is True

        # Refused: archive endpoints
        cat = client.get("/api/v1/catalogue")
        assert cat.status_code == 403
        assert cat.json()["code"] == "AUTHZ_001"

        # Change password -> refuses reusing current password
        same = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": DEV_PASSWORD, "new_password": DEV_PASSWORD},
            headers=_csrf(client),
        )
        assert same.status_code == 400
        assert same.json()["code"] == "SEL_001"

        # Change password -> succeeds with valid new password
        new_pw = "BrandNewStrongPass-2026!"
        changed = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": DEV_PASSWORD, "new_password": new_pw},
            headers=_csrf(client),
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["data"]["must_change_password"] is False

        # Archive routes now succeed
        cat_after = client.get("/api/v1/catalogue")
        assert cat_after.status_code == 200


class TestLocalAuthRequireMfaPolicy:
    def test_production_with_local_auth_disabled_refuses_local_login(self) -> None:
        base = load_settings({"APP_ENV": "local"})
        sec = base.security.model_copy(
            update={"require_tls": False, "local_auth_enabled": False}
        )
        settings = base.model_copy(
            update={"environment": Environment.PRODUCTION, "security": sec}
        )
        app = create_app(settings, pool=None)
        app.state.container.auth._users = InMemoryUserStore([
            UserAccount(
                user_id="55555555-5555-5555-5555-555555555555",
                username="prod_user",
                password_hash=hash_password(DEV_PASSWORD),
                display_name="Prod User",
                roles=(Role.USER,),
            ),
        ])
        client = TestClient(app)
        r = client.post(
            "/api/v1/auth/login",
            json={"username": "prod_user", "password": DEV_PASSWORD},
        )
        assert r.status_code == 401
        assert r.json()["code"] == "AUTH_002"

    def test_local_auth_with_mfa_required_enforces_totp_enrollment_and_verify(
        self,
    ) -> None:
        from app.auth.mfa import generate_totp_code

        settings = load_settings({
            "APP_ENV": "local",
            "LOCAL_AUTH_ENABLED": "true",
            "LOCAL_AUTH_REQUIRE_MFA": "true",
            "ENTRA_TENANT_ID": "00000000-0000-0000-0000-000000000001",
        })
        app = create_app(settings, pool=None)
        client = TestClient(app)

        # Password login opens an MFA-pending session when MFA is required.
        login = client.post(
            "/api/v1/auth/login",
            json={"username": "archive_viewer", "password": DEV_PASSWORD},
        )
        assert login.status_code == 200, login.text
        data = login.json()["data"]
        assert data["mfa_required"] is True
        assert data["mfa_verified"] is False
        assert data["mfa_enrolled"] is False

        # Archive routes are refused until MFA is enrolled and verified.
        assert client.get("/api/v1/catalogue").status_code == 403

        # Enroll TOTP
        setup = client.post("/api/v1/auth/mfa/setup", headers=_csrf(client))
        assert setup.status_code == 200, setup.text
        secret = setup.json()["data"]["secret"]
        assert setup.json()["data"]["otpauth_uri"].startswith("otpauth://totp/")

        # Confirm with a wrong code fails
        bad_confirm = client.post(
            "/api/v1/auth/mfa/confirm",
            json={"totp_code": "000000"},
            headers=_csrf(client),
        )
        assert bad_confirm.status_code == 401

        # Confirm with valid TOTP code marks session mfa_verified=True
        code = generate_totp_code(secret)
        confirm = client.post(
            "/api/v1/auth/mfa/confirm",
            json={"totp_code": code},
            headers=_csrf(client),
        )
        assert confirm.status_code == 200, confirm.text
        assert confirm.json()["data"]["mfa_verified"] is True
        assert confirm.json()["data"]["mfa_enrolled"] is True

        # Archive route now works
        assert client.get("/api/v1/catalogue").status_code == 200

        # Subsequent login without totp_code returns mfa_required=True, mfa_enrolled=True
        client.post("/api/v1/auth/logout", headers=_csrf(client))
        login2 = client.post(
            "/api/v1/auth/login",
            json={"username": "archive_viewer", "password": DEV_PASSWORD},
        )
        assert login2.status_code == 200
        assert login2.json()["data"]["mfa_verified"] is False
        assert login2.json()["data"]["mfa_enrolled"] is True
        assert client.get("/api/v1/catalogue").status_code == 403

        # Verify via /auth/mfa/verify
        verify = client.post(
            "/api/v1/auth/mfa/verify",
            json={"totp_code": generate_totp_code(secret)},
            headers=_csrf(client),
        )
        assert verify.status_code == 200
        assert verify.json()["data"]["mfa_verified"] is True
        assert client.get("/api/v1/catalogue").status_code == 200

    def test_local_auth_without_mfa_signs_in_with_password_only(self) -> None:
        settings = load_settings({
            "APP_ENV": "production",
            "DB_PASSWORD": "test-only-db-password",
            "DB_SSLMODE": "require",
            "LOCAL_AUTH_ENABLED": "true",
            "LOCAL_AUTH_REQUIRE_MFA": "false",
        })
        app = create_app(settings, pool=None)
        app.state.container.auth._users = InMemoryUserStore([
            UserAccount(
                user_id="66666666-6666-6666-6666-666666666666",
                username="pw_only_user",
                password_hash=hash_password(DEV_PASSWORD),
                display_name="Password Only User",
                roles=(Role.USER,),
            ),
        ])
        client = TestClient(app, base_url="https://testserver")
        login = client.post(
            "/api/v1/auth/login",
            json={"username": "pw_only_user", "password": DEV_PASSWORD},
        )
        assert login.status_code == 200, login.text
        data = login.json()["data"]
        assert data["mfa_required"] is False
        assert data["mfa_verified"] is True
        assert client.get("/api/v1/catalogue").status_code == 200
