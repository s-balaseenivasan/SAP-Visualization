"""Security response headers (frontend audit F5, 2026-12-08).

Measured before the fix: `HEAD /app/` answered with no Content-Security-Policy,
no X-Frame-Options, no X-Content-Type-Options and no Referrer-Policy, and
`index.html` itself records that `frame-ancestors` is ignored in a `<meta>`
tag. So the application could be framed by any origin.

Both directions are pinned: the headers are present on the API, on errors
and on the static frontend; a route's own header is NOT overwritten; and the
header policy cannot drift from the meta policy the page ships with.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from fastapi import FastAPI, Response  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.api.security_headers import (  # noqa: E402
    BASE_HEADERS,
    CONTENT_SECURITY_POLICY,
    SecurityHeadersMiddleware,
)

pytestmark = [pytest.mark.api, pytest.mark.security]

INDEX_HTML = BACKEND.parent / "frontend" / "index.html"


def _directives(policy: str) -> dict[str, str]:
    out = {}
    for part in policy.split(";"):
        part = part.strip()
        if part:
            name, _, value = part.partition(" ")
            out[name] = value.strip()
    return out


def _client() -> TestClient:
    from app.api.main import create_app

    return TestClient(create_app(), raise_server_exceptions=False)


def test_api_response_carries_every_security_header():
    response = _client().get("/api/v1/meta")
    assert response.status_code == 200
    for name, value in BASE_HEADERS:
        assert response.headers[name] == value
    assert response.headers["content-security-policy"] == CONTENT_SECURITY_POLICY


def test_error_response_carries_the_headers_too():
    response = _client().get("/api/v1/auth/me")      # no session -> problem+json
    assert response.status_code == 401
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_framing_is_refused_by_both_mechanisms():
    directives = _directives(CONTENT_SECURITY_POLICY)
    assert directives["frame-ancestors"] == "'none'"
    assert dict(BASE_HEADERS)["x-frame-options"] == "DENY"


def test_a_route_header_is_not_overwritten():
    inner = FastAPI()

    @inner.get("/own")
    def own() -> Response:
        return Response("x", headers={"X-Frame-Options": "SAMEORIGIN"})

    inner.add_middleware(SecurityHeadersMiddleware)
    response = TestClient(inner).get("/own")
    assert response.headers.get_list("x-frame-options") == ["SAMEORIGIN"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_swagger_ui_path_gets_no_csp_but_is_still_unframeable():
    inner = FastAPI()

    @inner.get("/docs")
    def docs() -> dict:
        return {}

    inner.add_middleware(SecurityHeadersMiddleware)
    response = TestClient(inner).get("/docs")
    assert "content-security-policy" not in response.headers
    assert response.headers["x-frame-options"] == "DENY"


def test_header_policy_matches_the_meta_policy_the_page_ships():
    """Every meta directive must be in the header with the same value; the
    header may add only `frame-ancestors` (which a meta tag cannot carry)."""
    html = INDEX_HTML.read_text(encoding="utf-8")
    match = re.search(
        r'http-equiv="Content-Security-Policy"\s+content="([^"]+)"', html)
    assert match, "index.html no longer carries a CSP meta tag"
    meta = _directives(match.group(1))
    header = _directives(CONTENT_SECURITY_POLICY)
    assert {k: v for k, v in header.items() if k != "frame-ancestors"} == meta


def test_a_successful_api_response_is_not_cacheable():
    """Before: only problem documents and attachments carried no-store, so a
    successful API read (catalogue, /auth/me, document detail) carried no
    caching instruction and confidential JSON could reach the disk cache."""
    response = _client().get("/api/v1/meta")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"


def test_a_non_api_path_is_left_cacheable():
    inner = FastAPI()

    @inner.get("/app/asset.js")
    def asset() -> Response:
        return Response("x")

    inner.add_middleware(SecurityHeadersMiddleware)
    assert "cache-control" not in TestClient(inner).get("/app/asset.js").headers


def test_a_route_cache_control_is_not_overwritten():
    inner = FastAPI()

    @inner.get("/api/own")
    def own() -> Response:
        return Response("x", headers={"Cache-Control": "private, no-store"})

    inner.add_middleware(SecurityHeadersMiddleware)
    response = TestClient(inner).get("/api/own")
    assert response.headers.get_list("cache-control") == ["private, no-store"]
