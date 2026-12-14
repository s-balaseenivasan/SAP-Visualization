"""API-level tests for the centralised exception handlers.

Covers app/errors/handlers.py, which previously sat at 43% because it was
only exercised indirectly.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

pytestmark = [pytest.mark.api, pytest.mark.integration]

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from app.errors.handlers import (  # noqa: E402
    CorrelationMiddleware,
    is_database_exception,
    register_exception_handlers,
    to_app_error,
)
from app.errors.taxonomy import AppError, Category  # noqa: E402

SECRET = "Hunter2-pa55word"


class PgErr(Exception):
    __module__ = "psycopg.errors"

    def __init__(self, sqlstate: str) -> None:
        self.sqlstate = sqlstate
        super().__init__(f"driver text bukrs='6400' password={SECRET}")


class Payload(BaseModel):
    count: int


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.add_middleware(CorrelationMiddleware)
    register_exception_handlers(app)

    @app.get("/ok")
    def ok(): return {"rows": [], "total": 0}

    @app.get("/app-error")
    def app_error(): raise AppError(Category.TCODE_DENIED)

    @app.get("/field-errors")
    def field_errors():
        raise AppError(Category.DATE_RANGE_INVALID,
                       field_errors=[{"field": "start_date", "message": "too late"}])

    @app.post("/post-only")
    def post_only(): return {"ok": True}

    @app.get("/http-401")
    def h401(): raise HTTPException(status_code=401)

    @app.get("/http-403")
    def h403(): raise HTTPException(status_code=403)

    @app.get("/http-429")
    def h429(): raise HTTPException(status_code=429)

    @app.get("/http-418")
    def h418(): raise HTTPException(status_code=418)

    @app.get("/db/{state}")
    def db(state: str): raise PgErr(state)

    @app.get("/unexpected")
    def unexpected(): raise ValueError(f"leak {SECRET} at /srv/app/x.py")

    @app.post("/validate")
    def validate(p: Payload): return {"count": p.count}

    @app.get("/doc/{doc_id}")
    def doc(doc_id: str): raise AppError(Category.NOT_FOUND)

    return TestClient(app, raise_server_exceptions=False)


class TestSuccessPaths:
    def test_empty_result_is_200(self, client):
        r = client.get("/ok")
        assert r.status_code == 200 and r.json()["rows"] == []

    def test_success_carries_request_id(self, client):
        assert "x-request-id" in client.get("/ok").headers


class TestAppErrorHandler:
    def test_status_and_code(self, client):
        r = client.get("/app-error")
        assert r.status_code == 403 and r.json()["code"] == "AUTHZ_004"

    def test_problem_content_type(self, client):
        assert "application/problem+json" in client.get("/app-error").headers["content-type"]

    def test_field_errors_surfaced(self, client):
        body = client.get("/field-errors").json()
        assert body["errors"][0]["field"] == "start_date"

    def test_instance_is_sanitised(self, client):
        body = client.get("/doc/0100000213").json()
        assert "0100000213" not in body.get("instance", "")


class TestHttpExceptionMapping:
    @pytest.mark.parametrize("path,status,code", [
        ("/http-401", 401, "AUTH_001"),
        ("/http-403", 403, "AUTHZ_001"),
        ("/http-429", 429, "RATE_001"),
        ("/http-418", 500, "GEN_500"),
    ])
    def test_mapping(self, client, path, status, code):
        r = client.get(path)
        assert r.status_code == status and r.json()["code"] == code


class TestValidationHandler:
    def test_validation_becomes_sel_001(self, client):
        r = client.post("/validate", json={"count": "not-a-number"})
        assert r.status_code == 400 and r.json()["code"] == "SEL_001"

    def test_validation_reports_field(self, client):
        body = client.post("/validate", json={"count": "x"}).json()
        assert any("count" in e["field"] for e in body["errors"])

    def test_missing_body_handled(self, client):
        assert client.post("/validate", json={}).status_code == 400


class TestDatabaseHandler:
    @pytest.mark.parametrize("state,status,code", [
        ("53300", 503, "DB_002"),
        ("08006", 503, "DB_001"),
        ("57014", 504, "DB_003"),
        ("40P01", 409, "DB_005"),
        ("23505", 409, "DB_007"),
    ])
    def test_sqlstate_surfaces_correctly(self, client, state, status, code):
        r = client.get(f"/db/{state}")
        assert r.status_code == status and r.json()["code"] == code

    def test_driver_text_never_leaks(self, client):
        body = client.get("/db/53300").text
        assert SECRET not in body and "6400" not in body and "driver text" not in body


class TestUnexpectedHandler:
    def test_becomes_gen_500(self, client):
        r = client.get("/unexpected")
        assert r.status_code == 500 and r.json()["code"] == "GEN_500"

    def test_no_internals_leak(self, client):
        body = client.get("/unexpected").text
        for leak in (SECRET, "/srv/app", "ValueError", "Traceback"):
            assert leak not in body

    def test_support_reference_present(self, client):
        body = client.get("/unexpected").json()
        assert body.get("correlation_id") and body.get("request_id")


class TestCorrelationHeaders:
    def test_valid_correlation_echoed(self, client):
        r = client.get("/ok", headers={"X-Correlation-ID": "abcd1234efgh5678"})
        assert r.headers["x-correlation-id"] == "abcd1234efgh5678"

    @pytest.mark.parametrize("bad", ["short", "x" * 300, "bad\nvalue", "has space"])
    def test_malformed_correlation_replaced(self, client, bad):
        r = client.get("/ok", headers={"X-Correlation-ID": bad})
        got = r.headers["x-correlation-id"]
        assert got != bad and len(got) == 32

    def test_request_id_not_client_controllable(self, client):
        r = client.get("/ok", headers={"X-Request-ID": "client-supplied-value"})
        assert r.headers["x-request-id"] != "client-supplied-value"


class TestHelpers:
    def test_is_database_exception(self):
        assert is_database_exception(PgErr("08006"))
        assert not is_database_exception(ValueError())

    def test_to_app_error_passthrough(self):
        e = AppError(Category.EXPORT_DENIED)
        assert to_app_error(e) is e

    def test_to_app_error_configuration(self):
        class ConfigurationError(Exception):
            pass
        assert to_app_error(ConfigurationError()).code == "CFG_001"


class TestMethodMismatchIsNotAServerError:
    """A client mistake must never be reported as a retryable server fault.

    Measured 2026-12-06 against the running API: `GET` on the POST-only
    `/admin/users/{id}/groups` answered **500 GEN_500** with
    `retryable: true`, because 405 was absent from the status map in
    `_http` and the fallback was `INTERNAL_ERROR`. 404 was mapped, which
    is why the gap survived: a missing route behaved correctly while a
    wrong method did not.

    Both directions are pinned - the 4xx no longer claims GEN_500, AND a
    genuine server status still does.
    """

    def test_method_mismatch_is_not_reported_as_a_server_error(self, client):
        r = client.get("/post-only")
        body = r.json()
        assert body["code"] != "GEN_500", body
        assert r.status_code < 500, r.status_code

    def test_method_mismatch_does_not_ask_the_client_to_retry(self, client):
        # The actively harmful half: a retry of a method mismatch can
        # never succeed, so advertising one sends clients into a loop.
        body = client.get("/post-only").json()
        assert body.get("retryable") is not True, body

    def test_an_unmapped_server_status_is_still_internal(self, client):
        # The fallback must keep working for what it is actually for.
        from starlette.exceptions import HTTPException as SHE

        from app.errors.handlers import build_error_response  # noqa: F401

        app2 = FastAPI()
        register_exception_handlers(app2)

        @app2.get("/boom")
        def boom(): raise SHE(status_code=503)

        body = TestClient(app2, raise_server_exceptions=False).get("/boom").json()
        assert body["code"] == "GEN_500", body

