"""Wave 1.5: error taxonomy, problem details, context propagation, retry."""
from __future__ import annotations

import asyncio
import contextlib
import io
import json
import logging
import random
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit]

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.core import context as ctx  # noqa: E402
from app.core.logging import configure_logging  # noqa: E402
from app.core.redaction import MASK  # noqa: E402
from app.core.settings import load_settings  # noqa: E402
from app.errors.db_mapping import SQLSTATE_MAP, map_db_exception  # noqa: E402
from app.errors.handlers import log_error, to_app_error  # noqa: E402
from app.errors.problem import (  # noqa: E402
    PROBLEM_CONTENT_TYPE,
    build_problem,
    problem_headers,
)
from app.errors.retry import DEFAULT_POLICY, NEVER_RETRY, RetryPolicy, classify  # noqa: E402
from app.errors.taxonomy import (  # noqa: E402
    AppError,
    Category,
    Retryability,
    all_categories,
    spec_for,
)

SECRET = "Hunter2-pa55word"


@pytest.fixture(autouse=True)
def _isolate_context():
    """Guarantee a clean ContextVar before and after EVERY test.

    Without this, a test that sets context and is not the last to run can
    make an unrelated assertion pass or fail depending on ordering - which
    is exactly the cross-request leakage this module exists to prevent.
    """
    ctx.clear_context()
    yield
    ctx.clear_context()


class FakeDbError(Exception):
    __module__ = "psycopg.errors"

    def __init__(self, sqlstate=None, cancelled=False, msg="db failure"):
        super().__init__(msg)
        self.sqlstate = sqlstate
        if cancelled:
            self.user_cancelled = True


# ------------------------------------------------------------ taxonomy ---
class TestTaxonomyCompleteness:
    REQUIRED = {
        "authentication": [Category.AUTHENTICATION_REQUIRED, Category.AUTHENTICATION_FAILED],
        "authorization": [Category.AUTHORIZATION_DENIED],
        "company code": [Category.COMPANY_CODE_DENIED],
        "source system": [Category.SOURCE_SYSTEM_DENIED],
        "t-code": [Category.TCODE_DENIED],
        "selection validation": [Category.SELECTION_INVALID],
        "date range": [Category.DATE_RANGE_INVALID],
        "fiscal range": [Category.FISCAL_RANGE_INVALID],
        "selection mode": [Category.SELECTION_MODE_UNSUPPORTED],
        "unverified fiscal": [Category.FISCAL_MAPPING_UNVERIFIED],
        "db connectivity": [Category.DATABASE_UNAVAILABLE],
        "pool exhaustion": [Category.DATABASE_POOL_EXHAUSTED],
        "timeout/cancel": [Category.QUERY_TIMEOUT, Category.QUERY_CANCELLED],
        "rate limiting": [Category.RATE_LIMITED],
        "import/export": [Category.IMPORT_FAILED, Category.EXPORT_FAILED],
        "file/attachment": [Category.FILE_NOT_FOUND, Category.ATTACHMENT_NOT_DELIVERED],
        "reconciliation": [Category.RECONCILIATION_FAILED],
        "configuration": [Category.CONFIGURATION_ERROR],
        "background job": [Category.BACKGROUND_JOB_FAILED],
        "internal": [Category.INTERNAL_ERROR],
    }

    @pytest.mark.parametrize("area", sorted(REQUIRED))
    def test_required_area_covered(self, area):
        for cat in self.REQUIRED[area]:
            assert cat in all_categories()

    def test_every_category_has_a_complete_spec(self):
        for cat in all_categories():
            s = spec_for(cat)
            assert 100 <= s.status <= 599
            assert s.title and s.message and s.operations
            assert isinstance(s.retry, Retryability)

    def test_error_codes_are_unique(self):
        codes = [c.value for c in all_categories()]
        assert len(codes) == len(set(codes))

    def test_codes_are_stable_strings(self):
        for c in all_categories():
            assert isinstance(c.value, str) and "_" in c.value

    def test_authorization_messages_do_not_reveal_existence(self):
        for cat in (Category.COMPANY_CODE_DENIED, Category.SOURCE_SYSTEM_DENIED,
                    Category.TCODE_DENIED, Category.ATTACHMENT_DENIED,
                    Category.AUTHORIZATION_DENIED):
            msg = spec_for(cat).message.lower()
            for leak in ("exists", "not found", "no such", "unknown record"):
                assert leak not in msg, f"{cat} message hints at existence"

    def test_reconciliation_is_critical_and_never_retried(self):
        s = spec_for(Category.RECONCILIATION_FAILED)
        assert s.severity == logging.CRITICAL
        assert Category.RECONCILIATION_FAILED in NEVER_RETRY

    def test_attachment_not_delivered_distinct_from_not_found(self):
        assert (spec_for(Category.ATTACHMENT_NOT_DELIVERED).message
                != spec_for(Category.FILE_NOT_FOUND).message)


# ------------------------------------------------------ problem details ---
class TestProblemDetails:
    def test_required_rfc9457_fields(self):
        b = build_problem(AppError(Category.DATE_RANGE_INVALID))
        for k in ("type", "title", "status", "detail", "code"):
            assert k in b

    def test_content_type_is_problem_json(self):
        h = problem_headers(AppError(Category.NOT_FOUND))
        assert h["Content-Type"] == PROBLEM_CONTENT_TYPE

    def test_error_bodies_are_not_cached(self):
        assert problem_headers(AppError(Category.NOT_FOUND))["Cache-Control"] == "no-store"

    def test_correlation_and_request_ids_included(self):
        b = build_problem(AppError(Category.NOT_FOUND),
                          correlation_id="c" * 16, request_id="r" * 16)
        assert b["correlation_id"] == "c" * 16 and b["request_id"] == "r" * 16

    def test_field_errors_included(self):
        b = build_problem(AppError(Category.SELECTION_INVALID,
                                   field_errors=[{"field": "start_date", "message": "bad"}]))
        assert b["errors"][0]["field"] == "start_date"

    def test_retry_info_only_when_relevant(self):
        assert "retryable" in build_problem(AppError(Category.DATABASE_UNAVAILABLE))
        assert "retryable" not in build_problem(AppError(Category.COMPANY_CODE_DENIED))

    def test_retry_after_surfaced_in_body_and_header(self):
        e = AppError(Category.RATE_LIMITED, retry_after=30)
        assert build_problem(e)["retry_after"] == 30
        assert problem_headers(e)["Retry-After"] == "30"

    def test_no_stack_trace_or_internals_in_body(self):
        try:
            raise ValueError(f"boom at /srv/app/secret.py password={SECRET}")
        except ValueError as exc:
            err = to_app_error(exc)
        body = json.dumps(build_problem(err))
        assert SECRET not in body
        assert "Traceback" not in body and "/srv/app" not in body
        assert "ValueError" not in body

    def test_context_never_serialised(self):
        e = AppError(Category.INTERNAL_ERROR,
                     context={"sql": "SELECT * FROM fi WHERE bukrs='6400'",
                              "db_password": SECRET})
        body = json.dumps(build_problem(e))
        assert SECRET not in body and "SELECT" not in body and "6400" not in body

    def test_detail_is_redacted_defensively(self):
        b = build_problem(AppError(Category.INTERNAL_ERROR,
                                   detail=f"failed: password={SECRET}"))
        assert SECRET not in b["detail"] and MASK in b["detail"]

    def test_detail_length_capped(self):
        b = build_problem(AppError(Category.INTERNAL_ERROR, detail="x" * 5000))
        assert len(b["detail"]) <= 500

    def test_field_errors_capped(self):
        many = [{"field": f"f{i}", "message": "bad"} for i in range(500)]
        b = build_problem(AppError(Category.SELECTION_INVALID, field_errors=many))
        assert len(b["errors"]) <= 50

    def test_raw_db_message_never_surfaces(self):
        err = map_db_exception(FakeDbError("23505", msg='duplicate key "fi_pkey" (bukrs)=(6400)'))
        body = json.dumps(build_problem(err))
        assert "fi_pkey" not in body and "6400" not in body


# --------------------------------------------------------- db mapping ---
class TestDatabaseMapping:
    @pytest.mark.parametrize("state,expected", [
        ("08006", Category.DATABASE_UNAVAILABLE),
        ("08003", Category.DATABASE_UNAVAILABLE),
        ("53300", Category.DATABASE_POOL_EXHAUSTED),
        ("53100", Category.DATABASE_UNAVAILABLE),
        ("57014", Category.QUERY_TIMEOUT),
        ("57P01", Category.DATABASE_UNAVAILABLE),
        ("40P01", Category.DEADLOCK_DETECTED),
        ("40001", Category.DEADLOCK_DETECTED),
        ("23505", Category.INTEGRITY_VIOLATION),
        ("25006", Category.READ_ONLY_TRANSACTION),
        ("42501", Category.AUTHORIZATION_DENIED),
    ])
    def test_sqlstate_mapping(self, state, expected):
        assert map_db_exception(FakeDbError(state)).category is expected

    def test_user_cancellation_distinguished_from_timeout(self):
        assert map_db_exception(FakeDbError("57014")).category is Category.QUERY_TIMEOUT
        assert map_db_exception(
            FakeDbError("57014", cancelled=True)).category is Category.QUERY_CANCELLED

    def test_unknown_sqlstate_falls_back_to_class(self):
        assert map_db_exception(FakeDbError("08Z99")).category is Category.DATABASE_UNAVAILABLE

    def test_unmappable_becomes_internal_error(self):
        assert map_db_exception(FakeDbError("99999")).category is Category.INTERNAL_ERROR

    def test_mapping_does_not_depend_on_message_text(self):
        a = map_db_exception(FakeDbError("53300", msg="too many clients"))
        b = map_db_exception(FakeDbError("53300", msg="completely different wording"))
        assert a.category is b.category

    def test_sqlalchemy_wrapped_error(self):
        class Wrapped(Exception):
            __module__ = "sqlalchemy.exc"

            def __init__(self):
                self.orig = FakeDbError("53300")
        assert map_db_exception(Wrapped()).category is Category.DATABASE_POOL_EXHAUSTED

    def test_connection_exception_by_type_name(self):
        class PoolTimeout(Exception):
            __module__ = "psycopg_pool"
        assert map_db_exception(PoolTimeout()).category is Category.DATABASE_POOL_EXHAUSTED

    def test_map_covers_all_required_classes(self):
        for cls in ("08", "53", "57", "40", "23"):
            assert any(k.startswith(cls) for k in SQLSTATE_MAP)


# ------------------------------------------------------------- context ---
class TestCorrelationContext:
    def setup_method(self):
        ctx.clear_context()

    def test_generated_ids_are_unique(self):
        assert len({ctx.new_id() for _ in range(1000)}) == 1000

    @pytest.mark.parametrize("bad", [
        None, "", "short", "x" * 200, "has space", "has\nnewline",
        "has\rcarriage", "semi;colon", "quote'inject", "<script>",
    ])
    def test_malformed_external_ids_rejected(self, bad):
        assert not ctx.is_valid_external_id(bad)

    @pytest.mark.parametrize("good", ["abcd1234", "a" * 64, "A1-b2_c3"])
    def test_wellformed_external_ids_accepted(self, good):
        assert ctx.is_valid_external_id(good)

    def test_sanitise_replaces_malformed_without_raising(self):
        out = ctx.sanitise_external_id("evil\nid")
        assert ctx.is_valid_external_id(out) and "\n" not in out

    def test_sanitise_preserves_valid_id(self):
        assert ctx.sanitise_external_id("abcd1234") == "abcd1234"

    def test_log_injection_characters_never_survive(self):
        for payload in ("a\nFAKE: admin", "b\r\nINFO: x", "c\x00d"):
            assert "\n" not in ctx.sanitise_external_id(payload)
            assert "\r" not in ctx.sanitise_external_id(payload)

    def test_context_set_and_read(self):
        c = ctx.RequestContext(correlation_id="c" * 16, request_id="r" * 16)
        t = ctx.set_context(c)
        try:
            assert ctx.current_correlation_id() == "c" * 16
        finally:
            ctx.reset_context(t)
        assert ctx.current_correlation_id() is None

    def test_context_scope_restores_on_exception(self):
        outer = ctx.RequestContext(correlation_id="o" * 16, request_id="r1" * 8)
        t = ctx.set_context(outer)
        try:
            inner = ctx.RequestContext(correlation_id="i" * 16, request_id="r2" * 8)
            with pytest.raises(RuntimeError), ctx.context_scope(inner):
                assert ctx.current_correlation_id() == "i" * 16
                raise RuntimeError("boom")
            assert ctx.current_correlation_id() == "o" * 16
        finally:
            ctx.reset_context(t)

    def test_log_fields_exclude_scope_values(self):
        c = ctx.RequestContext(correlation_id="c" * 16, request_id="r" * 16,
                               user_id="u1", tcode="FBL1N")
        fields = c.as_log_fields()
        assert fields["tcode"] == "FBL1N"
        assert "company_codes" not in fields and "bukrs" not in fields

    def test_job_context_preserves_originating_correlation(self):
        j = ctx.job_context(correlation_id="c" * 16, job_id="job-1", attempt=2)
        assert j.correlation_id == "c" * 16
        assert j.job_id == "job-1" and j.attempt == 2
        assert j.request_id != "c" * 16

    def test_job_context_mints_correlation_when_absent(self):
        j = ctx.job_context(correlation_id=None, job_id="j", attempt=1)
        assert ctx.is_valid_external_id(j.correlation_id)

    def test_concurrent_tasks_do_not_share_context(self):
        seen: dict[str, str] = {}

        async def worker(name: str) -> None:
            c = ctx.RequestContext(correlation_id=name * 16, request_id=ctx.new_id())
            with ctx.context_scope(c):
                await asyncio.sleep(0.01)          # force interleaving
                seen[name] = ctx.current_correlation_id() or ""

        async def main() -> None:
            await asyncio.gather(*(worker(n) for n in ("a", "b", "c", "d")))

        asyncio.run(main())
        assert len(seen) == 4
        for name, got in seen.items():
            assert got == name * 16, f"{name} saw {got!r} - context leaked"

    def test_context_propagates_into_awaited_call(self):
        async def main() -> str | None:
            c = ctx.RequestContext(correlation_id="p" * 16, request_id=ctx.new_id())

            async def inner() -> str | None:
                await asyncio.sleep(0)
                return ctx.current_correlation_id()

            with ctx.context_scope(c):
                return await inner()

        assert asyncio.run(main()) == "p" * 16

    def test_context_cleared_after_cancellation(self):
        async def main() -> str | None:
            c = ctx.RequestContext(correlation_id="x" * 16, request_id=ctx.new_id())

            async def job() -> None:
                with ctx.context_scope(c):
                    await asyncio.sleep(10)

            task = asyncio.create_task(job())
            await asyncio.sleep(0.01)
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            return ctx.current_correlation_id()

        assert asyncio.run(main()) is None


# --------------------------------------------------------------- retry ---
class TestRetryPolicy:
    @pytest.mark.parametrize("cat", [
        Category.RECONCILIATION_FAILED, Category.COMPANY_CODE_DENIED,
        Category.AUTHENTICATION_FAILED, Category.QUERY_CANCELLED,
        Category.INTEGRITY_VIOLATION, Category.CONFIGURATION_ERROR,
    ])
    def test_never_retried(self, cat):
        assert not DEFAULT_POLICY.should_retry(AppError(cat), 1)

    @pytest.mark.parametrize("cat", [
        Category.DATABASE_UNAVAILABLE, Category.DATABASE_POOL_EXHAUSTED,
        Category.DEADLOCK_DETECTED, Category.RATE_LIMITED,
    ])
    def test_transient_retried_for_idempotent_operations(self, cat):
        """Wave 1.6 §2: write-unsafe categories require an idempotency
        declaration, because a transient failure may occur AFTER the
        server applied the change."""
        assert DEFAULT_POLICY.should_retry(AppError(cat), 1, idempotent=True)

    def test_user_correctable_not_retried(self):
        assert not DEFAULT_POLICY.should_retry(AppError(Category.DATE_RANGE_INVALID), 1)

    def test_attempt_limit_enforced(self):
        e = AppError(Category.DATABASE_UNAVAILABLE)
        assert DEFAULT_POLICY.should_retry(e, 2, idempotent=True)
        assert not DEFAULT_POLICY.should_retry(e, 3, idempotent=True)

    def test_backoff_is_exponential(self):
        e = AppError(Category.DATABASE_UNAVAILABLE)
        p = RetryPolicy(jitter=0.0)
        d = [p.delay_for(e, a) for a in (1, 2, 3)]
        assert d[0] < d[1] < d[2]

    def test_jitter_spreads_retries(self):
        """Without jitter every client retries in lockstep after an outage."""
        e = AppError(Category.DATABASE_UNAVAILABLE)
        r = random.Random(1)
        delays = {round(DEFAULT_POLICY.delay_for(e, 2, rand=r), 4) for _ in range(50)}
        assert len(delays) > 25, "delays are not sufficiently jittered"

    def test_delay_is_capped(self):
        e = AppError(Category.DATABASE_UNAVAILABLE)
        p = RetryPolicy(max_delay_s=5.0, jitter=0.0)
        assert p.delay_for(e, 20) <= 5.0

    def test_retry_after_respected(self):
        e = AppError(Category.RATE_LIMITED, retry_after=12)
        p = RetryPolicy(jitter=0.0)
        assert p.delay_for(e, 1) == pytest.approx(12.0)

    def test_delay_never_negative(self):
        e = AppError(Category.DATABASE_UNAVAILABLE)
        r = random.Random(7)
        assert all(DEFAULT_POLICY.delay_for(e, a, rand=r) >= 0 for a in range(1, 10))

    @pytest.mark.parametrize("cat,expected", [
        (Category.DATABASE_UNAVAILABLE, "retryable"),
        (Category.DATE_RANGE_INVALID, "user-correctable"),
        (Category.COMPANY_CODE_DENIED, "authorization-related"),
        (Category.RECONCILIATION_FAILED, "data-integrity failure"),
        (Category.CONFIGURATION_ERROR, "operational failure"),
    ])
    def test_classification(self, cat, expected):
        assert classify(AppError(cat)) == expected


# ------------------------------------------------------------- logging ---
class TestErrorLogging:
    def _capture(self, fn) -> str:
        configure_logging(load_settings({"APP_ENV": "dev", "LOG_JSON": "true"}))
        buf = io.StringIO()
        logging.getLogger().handlers[0].stream = buf
        fn()
        return buf.getvalue()

    def test_error_logged_once(self):
        """Count LOG RECORDS, not code occurrences.

        The code appears twice within a single record (message and
        error_code field), so counting substrings would be wrong.
        """
        e = AppError(Category.INTERNAL_ERROR)
        out = self._capture(lambda: (log_error(e), log_error(e), log_error(e)))
        records = [l for l in out.splitlines() if l.strip()]
        assert len(records) == 1, f"expected 1 log record, got {len(records)}"
        assert "GEN_500" in records[0]

    def test_logged_flag_prevents_duplicate_across_layers(self):
        e = AppError(Category.EXPORT_FAILED)
        log_error(e)
        assert e.logged is True
        out = self._capture(lambda: log_error(e))
        assert out.strip() == ""

    def test_secret_in_context_is_redacted_in_log(self):
        e = AppError(Category.INTERNAL_ERROR, context={"db_password": SECRET})
        assert SECRET not in self._capture(lambda: log_error(e))

    def test_secret_in_cause_chain_is_redacted(self):
        def emit():
            try:
                try:
                    raise ValueError(f"inner password={SECRET}")
                except ValueError as inner:
                    raise RuntimeError("outer") from inner
            except RuntimeError as exc:
                log_error(to_app_error(exc))
        assert SECRET not in self._capture(emit)

    def test_correlation_id_present_in_error_log(self):
        c = ctx.RequestContext(correlation_id="z" * 16, request_id="q" * 16)

        def emit():
            with ctx.context_scope(c):
                log_error(AppError(Category.QUERY_TIMEOUT))
        assert "z" * 16 in self._capture(emit)

    def test_severity_follows_category(self):
        out = self._capture(lambda: log_error(AppError(Category.RECONCILIATION_FAILED)))
        assert '"level": "CRITICAL"' in out

    def test_validation_errors_logged_at_info_without_traceback(self):
        out = self._capture(lambda: log_error(AppError(Category.DATE_RANGE_INVALID)))
        assert '"level": "INFO"' in out and "Traceback" not in out
