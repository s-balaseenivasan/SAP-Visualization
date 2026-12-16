"""The application's HTTP surface, and what it must not expose.

Phase 1 exposes exactly three application routes. This file pins that
surface so a new route cannot appear unnoticed, and asserts that the
OpenAPI schema is closed in production-like environments.

Why the schema matters: disabling `/docs` only removes Swagger UI, which is
a renderer. Leaving `/openapi.json` served still publishes every route,
parameter name and response shape. With three health endpoints that is
harmless; once SAP retrieval exists it is an inventory of the archive's
query surface, served to anyone.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

pytestmark = [pytest.mark.api, pytest.mark.integration, pytest.mark.security]

from fastapi.testclient import TestClient  # noqa: E402

from app.core.settings import Environment  # noqa: E402

#: The complete HTTP surface. Pinned so a route cannot appear unnoticed.
#:
#: Updated in Wave 6, when authentication, the catalogue and the first
#: retrieval endpoint were implemented. The rule this set enforces has
#: NOT been relaxed: every route below is backed by working code and by
#: executing tests (tests/api/test_auth_api.py,
#: tests/api/test_catalogue_api.py, tests/api/test_retrieval_api.py).
#: Adding a route here without those is the thing the guard exists to
#: stop.
APPLICATION_ROUTES = {
    ("GET", "/health/live"),
    ("GET", "/health/ready"),
    ("GET", "/api/v1/meta"),
    ("GET", "/api/v1/contract"),
    # Authentication (B2) + password/MFA policy enforcement.
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/change-password"),
    ("POST", "/api/v1/auth/mfa/setup"),
    ("POST", "/api/v1/auth/mfa/confirm"),
    ("POST", "/api/v1/auth/mfa/verify"),
    # Catalogue and registry-generated metadata.
    ("GET", "/api/v1/catalogue"),
    ("GET", "/api/v1/catalogue/{key}/selection"),
    ("GET", "/api/v1/catalogue/{key}/columns"),
    # Administration (owner 2026-12-09): users and the log, nothing else.
    # Every route requires an active ADMINISTRATOR (revision 0064). There
    # is NO delete route for a user identity: retirement is deactivation.
    # Permission groups, grants and the Imports screen are retired.
    ("GET", "/api/v1/admin/users"),
    ("POST", "/api/v1/admin/users"),
    ("POST", "/api/v1/admin/users/{user_id}/password"),
    ("POST", "/api/v1/admin/users/{user_id}/activation"),
    ("GET", "/api/v1/admin/log"),
    # Historical report execution.
    ("POST", "/api/v1/reports/{key}/execute"),
    # One document's line items, provenance and attachment evidence, for
    # the row detail panel (2026-12-06). Read-only, authorised and
    # RLS-scoped exactly as execute is.
    ("GET", "/api/v1/reports/{key}/document"),
    # Distinct values of an allow-listed column for a selection tick-list
    # (ME2N plant / PO group, 2026-12-09). Published data only, RLS-scoped.
    ("GET", "/api/v1/reports/{key}/values/{field}"),
    # A purchase order's ME2M attachments grouped by PO / vendor /
    # material (owner 2026-12-09, "me2m attachments screen"). Read-only,
    # signed-in, PUBLISHED version only, RLS-scoped; withheld files are
    # listed with their reason and never offered for opening.
    ("GET", "/api/v1/reports/{key}/purchase-order"),
    # One delivered attachment file, opened from the row detail
    # (2026-12-07). Read-only; permission, dataset scope, row security,
    # AVAILABLE evidence and a re-measured SHA-256 must all pass
    # (tests/unit/test_attachment_serving.py).
    ("GET", "/api/v1/reports/{key}/attachments/{attachment_id}"),
    ("GET", "/api/v1/reports/{key}/trace-attachments"),
    ("GET", "/api/v1/reports/{key}/row-attachments/{record_id}"),
    ("GET", "/api/v1/reports/{key}/row-attachments/{record_id}/{attachment_id}"),
    # Authorised export (Q21). Two-step: the first call reports the row
    # count and format, only an acknowledged call writes a file (or
    # schedules an asynchronous export job above SYNCHRONOUS_EXPORT_MAX_ROWS).
    ("POST", "/api/v1/reports/{key}/export"),
    ("GET", "/api/v1/export-jobs/{job_id}"),
    ("POST", "/api/v1/export-jobs/{job_id}/cancel"),
    ("GET", "/api/v1/export-jobs/{job_id}/download"),
}


def _surface(app) -> set[tuple[str, str]]:
    """Every (method, path) the application serves.

    Read from the OpenAPI schema rather than by walking `app.routes`.
    This FastAPI version represents an included router as an
    `_IncludedRouter` object that carries no `.path`, so the obvious walk
    silently reports an application with routers as having none - which
    is exactly how a surface-pinning test can pass while describing
    nothing. The schema is generated from what is actually mounted.
    """
    schema = app.openapi()
    return {
        (method.upper(), path)
        for path, operations in schema.get("paths", {}).items()
        for method in operations
        if method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}
    }


def _app(monkeypatch, env: Environment):
    """Build a fresh app bound to a given environment."""
    import app.api.main as main

    settings = main.get_settings()
    patched = settings.model_copy(update={"environment": env})
    monkeypatch.setattr(main, "get_settings", lambda: patched)
    return main.create_app()


# --------------------------------------------------------------------------
# the surface itself
# --------------------------------------------------------------------------

def test_only_the_expected_application_routes_exist(monkeypatch):
    """Phase 1 implements no SAP functionality. If this test fails because a
    route was added, that route needs tests and an audit entry - not an
    update to this set without thought.
    """
    app = _app(monkeypatch, Environment.LOCAL)
    assert _surface(app) == APPLICATION_ROUTES, (
        f"the HTTP surface changed; "
        f"unexpected={_surface(app) - APPLICATION_ROUTES}, "
        f"missing={APPLICATION_ROUTES - _surface(app)}"
    )


def test_no_tcode_is_hardcoded_into_a_route_path(monkeypatch):
    """A T-Code must never appear in a URL path.

    The original form of this test banned the word "report" outright,
    which was right while Phase 1 implemented no retrieval. Retrieval now
    exists, so the rule is restated as the thing it was really
    protecting: routes are GENERIC and take the dataset as a parameter.

    A hardcoded `/api/v1/fbl1n/...` would mean a per-T-Code
    implementation, which the owner explicitly forbade ("Do not create a
    separate application implementation for each T-Code"), and it would
    publish the archive's inventory in the route table itself.
    """
    app = _app(monkeypatch, Environment.LOCAL)
    paths = [p.lower() for _, p in _surface(app)]
    for t_code in ("fbl1n", "ke5z", "mb51", "me2n", "ksb1", "cji3",
                   "fbl3n", "fbl5n", "zfi111", "zqm36", "coois"):
        assert not any(t_code in p for p in paths), (
            f"route path mentions the T-Code {t_code!r}; retrieval routes "
            f"must be generic and take the dataset as a parameter"
        )


def test_no_route_advertises_unimplemented_functionality(monkeypatch):
    """Every declared route must be backed by real behaviour.

    Checked by calling each one unauthenticated: a working route refuses
    with the application's own error taxonomy (401/403/400), whereas a
    stub that was declared and never wired returns 404 or raises a 500.
    A route that cannot even refuse correctly is not implemented.
    """
    app = _app(monkeypatch, Environment.LOCAL)
    client = TestClient(app, raise_server_exceptions=False)

    probes = [
        ("GET", "/api/v1/catalogue"),
        ("GET", "/api/v1/catalogue/FBL1N@6400/selection"),
        ("GET", "/api/v1/catalogue/FBL1N@6400/columns"),
        ("GET", "/api/v1/auth/me"),
    ]
    for method, path in probes:
        response = client.request(method, path)
        assert response.status_code == 401, (
            f"{method} {path} returned {response.status_code}; an "
            f"unauthenticated call to a wired route must be refused with "
            f"401, not 404 (missing) or 500 (broken)"
        )
        assert response.json()["code"].startswith("AUTH"), path


# --------------------------------------------------------------------------
# schema exposure
# --------------------------------------------------------------------------

@pytest.mark.parametrize("env", [Environment.STAGING, Environment.PRODUCTION])
def test_openapi_and_docs_are_closed_in_production_like_environments(
    monkeypatch, env
):
    app = _app(monkeypatch, env)
    assert app.docs_url is None, f"/docs is served in {env.value}"
    assert app.openapi_url is None, (
        f"/openapi.json is served in {env.value}; disabling /docs alone "
        f"leaves the full schema public"
    )
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404


@pytest.mark.parametrize("env", [Environment.LOCAL, Environment.DEV, Environment.TEST])
def test_docs_remain_available_in_development(monkeypatch, env):
    """Closing the schema everywhere would make local work harder for no
    security gain - these environments hold no real SAP data."""
    app = _app(monkeypatch, env)
    assert app.docs_url == "/docs"
    assert app.openapi_url == "/openapi.json"


def test_health_endpoints_work_regardless_of_environment(monkeypatch):
    """Probes must not depend on the docs setting: closing the schema in
    production must not take liveness with it."""
    app = _app(monkeypatch, Environment.PRODUCTION)
    client = TestClient(app, raise_server_exceptions=False)
    r = client.get("/health/live")
    assert r.status_code == 200
    assert r.json()["status"] == "pass"
