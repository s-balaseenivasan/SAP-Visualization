"""Wave 1.6 §2: regression tests closing the Wave 1.5 verification gaps."""
from __future__ import annotations

import sys
from asyncio import CancelledError as _CancelledError
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.security]

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.core import context as ctx  # noqa: E402
from app.db.transaction import (  # noqa: E402
    ConnectionState,
    cancellable_query,
    transaction,
)
from app.errors.problem import build_problem, safe_instance  # noqa: E402
from app.errors.retry import (  # noqa: E402
    DEFAULT_POLICY,
    REQUIRES_IDEMPOTENCY,
    WRITE_UNSAFE,
)
from app.errors.taxonomy import AppError, Category  # noqa: E402

SECRET = "Hunter2-pa55word"


class FakeConn:
    def __init__(self, fail_rollback: bool = False) -> None:
        self.ops: list[str] = []
        self.fail_rollback = fail_rollback
        self.closed = False

    def commit(self) -> None:
        self.ops.append("commit")

    def rollback(self) -> None:
        if self.fail_rollback:
            raise RuntimeError("rollback failed")
        self.ops.append("rollback")

    def close(self) -> None:
        self.closed = True


class PgErr(Exception):
    __module__ = "psycopg.errors"

    def __init__(self, sqlstate: str) -> None:
        self.sqlstate = sqlstate
        super().__init__("driver text")


# ------------------------------------------- support reference (§2) ---
class TestSupportReference:
    def test_every_error_carries_correlation_and_request_id(self):
        for cat in (Category.INTERNAL_ERROR, Category.DATABASE_UNAVAILABLE,
                    Category.RECONCILIATION_FAILED, Category.COMPANY_CODE_DENIED):
            b = build_problem(AppError(cat), correlation_id="c" * 16,
                              request_id="r" * 16)
            assert b["correlation_id"] and b["request_id"]

    def test_unexpected_error_reference_is_usable(self):
        b = build_problem(AppError(Category.INTERNAL_ERROR),
                          correlation_id="abcd1234efgh5678", request_id="r" * 16)
        assert ctx.is_valid_external_id(b["correlation_id"])


# ------------------------------------------- instance sanitisation (§2) ---
class TestInstanceDoesNotLeak:
    @pytest.mark.parametrize("raw,must_not_contain", [
        ("/api/v1/document/0100000213/detail", "0100000213"),
        ("/api/v1/vendor/0000217872", "0000217872"),
        ("/api/v1/attachment/secret-key-abc/download", "secret-key-abc"),
        ("/api/v1/export/12345678", "12345678"),
        ("/api/v1/material/S12205I24", "S12205I24"),
    ])
    def test_identifiers_replaced(self, raw, must_not_contain):
        out = safe_instance(raw)
        assert must_not_contain not in out
        assert "{id}" in out

    def test_query_string_removed_entirely(self):
        out = safe_instance("/api/v1/tcode/FBL1N/execute?bukrs=6400&token=abc")
        assert "?" not in out and "6400" not in out and "abc" not in out

    def test_fragment_removed(self):
        assert "#" not in safe_instance("/api/v1/x#frag")

    def test_route_shape_preserved_for_diagnostics(self):
        assert safe_instance("/api/v1/tcode/FBL1N/execute") == "/api/v1/tcode/FBL1N/execute"

    def test_secret_in_path_redacted(self):
        assert SECRET not in safe_instance(f"/api/v1/x?password={SECRET}")

    def test_instance_length_capped(self):
        assert len(safe_instance("/a" * 500)) <= 200

    def test_body_uses_sanitised_instance(self):
        b = build_problem(AppError(Category.NOT_FOUND),
                          instance="/api/v1/document/0100000213/detail")
        assert "0100000213" not in b["instance"]


# ----------------------------------------------- retry semantics (§2) ---
class TestRetrySemantics:
    def test_gen500_not_retried_unless_idempotent(self):
        e = AppError(Category.INTERNAL_ERROR)
        assert not DEFAULT_POLICY.should_retry(e, 1)
        assert DEFAULT_POLICY.should_retry(e, 1, idempotent=True)

    def test_gen500_is_in_requires_idempotency(self):
        assert Category.INTERNAL_ERROR in REQUIRES_IDEMPOTENCY

    def test_write_unsafe_categories_need_idempotency(self):
        for cat in WRITE_UNSAFE:
            e = AppError(cat)
            if DEFAULT_POLICY.should_retry(e, 1, idempotent=True):
                assert not DEFAULT_POLICY.should_retry(e, 1), (
                    f"{cat} retried without an idempotency declaration")

    def test_reconciliation_never_retried_even_if_idempotent(self):
        assert not DEFAULT_POLICY.should_retry(
            AppError(Category.RECONCILIATION_FAILED), 1, idempotent=True)

    def test_authorization_never_retried_even_if_idempotent(self):
        for cat in (Category.COMPANY_CODE_DENIED, Category.TCODE_DENIED):
            assert not DEFAULT_POLICY.should_retry(AppError(cat), 1, idempotent=True)

    def test_rate_limit_retried_for_idempotent_operations(self):
        assert DEFAULT_POLICY.should_retry(
            AppError(Category.RATE_LIMITED), 1, idempotent=True)


# ------------------------------------- transaction / pool safety (§2) ---
class TestTransactionSafety:
    def test_commit_on_success(self):
        c, st = FakeConn(), ConnectionState()
        with transaction(c, state=st):
            pass
        assert c.ops == ["commit"] and st.committed and st.returned_clean

    def test_rollback_on_database_failure(self):
        c, st = FakeConn(), ConnectionState()
        with pytest.raises(AppError), transaction(c, state=st):
            raise PgErr("53300")
        assert c.ops == ["rollback"] and st.rolled_back and st.returned_clean

    def test_rollback_on_application_error(self):
        c, st = FakeConn(), ConnectionState()
        with pytest.raises(AppError), transaction(c, state=st):
            raise AppError(Category.SELECTION_INVALID)
        assert c.ops == ["rollback"] and st.returned_clean

    def test_rollback_on_arbitrary_exception(self):
        """A BaseException must still roll back, and must propagate unchanged.

        Asserting the exact type matters: a bare `raises(Exception)` would
        also pass if `transaction` wrapped KeyboardInterrupt in an AppError,
        which would make Ctrl-C look like a database fault.
        """
        c, st = FakeConn(), ConnectionState()
        with pytest.raises(KeyboardInterrupt), transaction(c, state=st):
            raise KeyboardInterrupt()
        assert c.ops == ["rollback"]
        assert st.rolled_back and st.returned_clean

    @pytest.mark.parametrize(
        "exc_type",
        [KeyboardInterrupt, SystemExit, _CancelledError],
        ids=["keyboard-interrupt", "system-exit", "cancelled"],
    )
    def test_control_flow_exceptions_are_never_mapped(self, exc_type):
        """Control-flow exceptions must propagate as themselves.

        `transaction` catches BaseException so rollback always runs, but
        `map_db_exception` returns GEN_500 as its catch-all. Passing a
        KeyboardInterrupt through it reported an operator's Ctrl-C - and a
        normal SystemExit shutdown - as "Unexpected error". Rollback must
        still happen in every case.
        """
        c, st = FakeConn(), ConnectionState()
        with pytest.raises(exc_type), transaction(c, state=st):
            raise exc_type()
        assert c.ops == ["rollback"], "rollback must run even for BaseException"
        assert st.returned_clean, "connection must be safe to return to the pool"

    def test_driver_error_translated_to_app_error(self):
        c = FakeConn()
        with pytest.raises(AppError) as exc, transaction(c):
            raise PgErr("08006")
        assert exc.value.code == "DB_001"

    def test_unrollbackable_connection_is_discarded(self):
        """When rollback itself fails, the rollback failure propagates.

        The original PgErr is *not* mapped to an AppError here: the rollback
        exception is raised from the `except` branch before mapping, because
        a connection too broken to roll back is a worse problem than the
        statement that failed on it.
        """
        c, st = FakeConn(fail_rollback=True), ConnectionState()
        with pytest.raises(RuntimeError, match="rollback failed"), transaction(c, state=st):
            raise PgErr("08006")
        assert c.closed, "a connection that cannot roll back must not be reused"
        assert not st.returned_clean
        assert not st.rolled_back

    def test_app_error_not_remapped(self):
        c = FakeConn()
        with pytest.raises(AppError) as exc, transaction(c):
            raise AppError(Category.TCODE_DENIED)
        assert exc.value.code == "AUTHZ_004"


# ------------------------------------------- 57014 disambiguation (§2) ---
class TestCancellationVersusTimeout:
    def test_untagged_57014_is_timeout(self):
        from app.errors.db_mapping import map_db_exception
        assert map_db_exception(PgErr("57014")).code == "DB_003"

    def test_cancellable_query_tags_user_cancellation(self):
        with pytest.raises(PgErr) as exc, cancellable_query(FakeConn()):
            raise PgErr("57014")
        assert getattr(exc.value, "user_cancelled", False) is True

    def test_tagged_57014_maps_to_cancelled(self):
        from app.errors.db_mapping import map_db_exception
        try:
            with cancellable_query(FakeConn()):
                raise PgErr("57014")
        except PgErr as exc:
            assert map_db_exception(exc).code == "DB_004"

    def test_other_sqlstates_not_tagged(self):
        with pytest.raises(PgErr) as exc, cancellable_query(FakeConn()):
            raise PgErr("53300")
        assert not getattr(exc.value, "user_cancelled", False)


# -------------------------------------------- job context isolation (§2) ---
class TestJobContextIsolation:
    def setup_method(self):
        ctx.clear_context()

    def teardown_method(self):
        ctx.clear_context()

    def test_job_preserves_originating_correlation(self):
        j = ctx.job_context(correlation_id="orig123456789abc", job_id="j1", attempt=1)
        assert j.correlation_id == "orig123456789abc"

    def test_job_and_attempt_ids_independent(self):
        a = ctx.job_context(correlation_id="c" * 16, job_id="j1", attempt=1)
        b = ctx.job_context(correlation_id="c" * 16, job_id="j1", attempt=2)
        assert a.attempt != b.attempt
        assert a.request_id != b.request_id
        assert a.correlation_id == b.correlation_id

    def test_worker_job_does_not_inherit_request_context(self):
        req = ctx.RequestContext(correlation_id="user1" + "a" * 11,
                                 request_id="r" * 16, user_id="user-1")
        with ctx.context_scope(req):
            job = ctx.job_context(correlation_id=ctx.current_correlation_id(),
                                  job_id="export-1", attempt=1)
        with ctx.context_scope(job):
            assert ctx.get_context().user_id is None, "job inherited user identity"
            assert ctx.get_context().job_id == "export-1"

    def test_sequential_jobs_do_not_leak(self):
        seen = []
        for i in range(5):
            j = ctx.job_context(correlation_id=f"corr{i:012d}", job_id=f"j{i}", attempt=1)
            with ctx.context_scope(j):
                seen.append(ctx.current_correlation_id())
        assert seen == [f"corr{i:012d}" for i in range(5)]
        assert ctx.current_correlation_id() is None
