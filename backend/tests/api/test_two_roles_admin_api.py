"""Owner 2026-12-09: an administrator manages users and reads the log; a
normal user uses the application and sees all data. Nothing else.

These run against the development store (no pool), so an ADMINISTRATOR
passes the role gate and then meets DB_001 - which proves the gate let them
through - while a normal user is refused with AUTHZ_001 before any database
work. Both directions, on every admin route.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.store import DEV_PASSWORD

ADMIN_ROUTES = (
    ("GET", "/api/v1/admin/users", None),
    ("POST", "/api/v1/admin/users",
     {"username": "x", "display_name": "X", "password": "a-long-password-1"}),
    ("POST", "/api/v1/admin/users/u-1/password", {"password": "a-long-password-1"}),
    ("POST", "/api/v1/admin/users/u-1/activation", {"is_active": False}),
    ("GET", "/api/v1/admin/log", None),
)

RETIRED = (
    ("GET", "/api/v1/admin/groups"),
    ("GET", "/api/v1/admin/scope-vocabulary"),
    ("GET", "/api/v1/admin/actions"),
    ("GET", "/api/v1/admin/audit"),
    ("GET", "/api/v1/admin/imports"),
    ("GET", "/api/v1/admin/users/u-1/effective-permissions"),
)


def _client(username: str) -> TestClient:
    client = TestClient(create_app())
    r = client.post("/api/v1/auth/login",
                    json={"username": username, "password": DEV_PASSWORD})
    assert r.status_code == 200, r.text
    return client


def _call(client: TestClient, method: str, path: str, body: object) -> object:
    headers = {"X-CSRF-Token": client.cookies.get("sap_csrf") or ""}
    if method == "GET":
        return client.get(path)
    return client.post(path, json=body, headers=headers)


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_ROUTES)
def test_a_normal_user_is_refused_every_admin_route(method, path, body) -> None:
    r = _call(_client("archive_viewer"), method, path, body)
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "AUTHZ_001"


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_ROUTES)
def test_an_administrator_passes_the_role_gate(method, path, body) -> None:
    r = _call(_client("archive_admin"), method, path, body)
    # Past the gate, the development app has no database to reach: a
    # DATABASE error, never an authorization refusal.
    assert r.json()["code"] == "DB_001", r.text


@pytest.mark.parametrize(("method", "path"), RETIRED)
def test_retired_admin_routes_are_gone(method, path) -> None:
    r = _client("archive_admin").get(path)
    assert r.status_code == 404, (path, r.status_code)
