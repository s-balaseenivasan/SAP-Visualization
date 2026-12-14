"""Retrieval over HTTP, against a real PostgreSQL database.

These tests exist because the retrieval path cannot be proven without a
database. A mocked connection would have happily accepted the
`gl_account` / `gl_account_code` mismatch that only surfaced when real
SQL hit a real table, and it would prove nothing at all about RLS - the
control the whole authorisation model rests on.

They run against `sap_provision_test`, which is disposable. The suite
refuses to touch `sap_bench`.
"""
from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.database, pytest.mark.api]

TEST_DB = "sap_provision_test"
DSN = f"host=127.0.0.1 user=postgres dbname={TEST_DB}"
"""The ADMIN connection: fixtures, measurement, negative controls.

Deliberately NOT the application pool. §3 requires provisioning
and runtime connections to be separate, and until they were, the
API tests ran against a superuser pool where RLS was inert - which
is how the 777.00 INR leak passed 2,437 tests.
"""

psycopg = pytest.importorskip("psycopg")
psycopg_pool = pytest.importorskip("psycopg_pool")


def _db_available() -> bool:
    try:
        with psycopg.connect(DSN, connect_timeout=5) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT to_regclass("
                "'sap_synthetic.fbl1n_line_item_synthetic')"
            )
            return cur.fetchone()[0] is not None
    except Exception:
        return False


pytest.mark.skipif(
    not _db_available(),
    reason="PostgreSQL or the synthetic pilot table is not available",
)

if not _db_available():  # pragma: no cover - environment dependent
    pytest.skip(
        "PostgreSQL or the synthetic pilot table is not available",
        allow_module_level=True,
    )

from fastapi.testclient import TestClient  # noqa: E402

from app.api.main import create_app  # noqa: E402
from app.auth.store import DEV_PASSWORD  # noqa: E402
from app.core.settings import load_settings  # noqa: E402
from app.db.session import (  # noqa: E402
    reset_pooled_connection,
)
from app.synthetic.fbl1n import generate  # noqa: E402
from app.synthetic.load import load  # noqa: E402
from tests.integration.published_fixture import (  # noqa: E402
    ensure_published_fixture_version,
    reset_published_fixture,
)
from tests.integration.runtime_dsn import runtime_dsn  # noqa: E402

ROWS = 400


@pytest.fixture(scope="module")
def seeded() -> None:
    """Load a deterministic fixture set once for the module."""
    with psycopg.connect(DSN) as conn:
        with conn.cursor() as cur:
            # `app/synthetic/load.py` INSERTs directly and carries no
            # provenance columns - it predates revision `0020`, which
            # added them. Revision `0030` fences the fact table on
            # `import_run_id`, so these rows are refused with *"carries
            # no import run id, so it cannot be fenced"*.
            #
            # That refusal is correct for a WORKER: a business row that
            # cannot be tied to a run cannot be reconciled. It is not
            # the subject of this suite, which tests RETRIEVAL -
            # pagination, totals, export naming, RLS scope. So the
            # fixture declares the bypass, scoped to this seeding
            # session only.
            #
            # Ownership itself is covered by `test_fenced_loading_db.py`
            # and `test_process_recovery_db.py`, which create real
            # claims and set no bypass.
            cur.execute("SET app.fencing_bypass = 'migration'")
            cur.execute("TRUNCATE sap_synthetic.fbl1n_line_item_synthetic")
        conn.commit()
        reset_published_fixture(conn)
        load(conn, database=TEST_DB, rows=generate(count=ROWS, seed=424242))
        # Retrieval is scoped to the PUBLISHED dataset version, so the
        # fixture needs a real registered-and-published one. Seeded rows
        # with no version are correctly invisible - these suites now
        # exercise that predicate rather than bypassing it.
        ensure_published_fixture_version(conn, row_count=ROWS)


@pytest.fixture
def client(seeded: None) -> TestClient:
    settings = load_settings({"APP_ENV": "local"})
    pool = psycopg_pool.ConnectionPool(
        conninfo=runtime_dsn(), min_size=1, max_size=3, open=True,
        # The SAME reset production uses. Without it a scoped
        # role outlives the request, and these suites would
        # pass while the real app leaked session state.
        reset=reset_pooled_connection,
    )
    app = create_app(settings, pool=pool)
    with TestClient(app) as c:
        c.post(
            "/api/v1/auth/login",
            json={"username": "archive_viewer", "password": DEV_PASSWORD},
        )
        yield c
    pool.close()


def _execute(client: TestClient, **criteria):
    body = {
        "mode": "A",
        "start_date": "2015-04-01",
        "end_date": "2023-03-31",
        "page_size": 10,
    }
    body.update(criteria)
    return client.post(
        "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
        json=body,
        headers={"X-CSRF-Token": client.cookies.get("sap_csrf") or ""},
    )


class TestTheQueryActuallyRuns:
    def test_rows_are_returned(self, client: TestClient) -> None:
        r = _execute(client)
        assert r.status_code == 200, r.text
        assert r.json()["data"]

    def test_every_row_uses_english_business_names(
        self, client: TestClient
    ) -> None:
        from app.columns.validation import SAP_TECHNICAL_FIELD_NAMES

        row = _execute(client).json()["data"][0]
        for key in row:
            assert key.lower() not in SAP_TECHNICAL_FIELD_NAMES

    def test_no_vendor_column_is_returned(self, client: TestClient) -> None:
        """Q20 end to end, in the actual query result."""
        row = _execute(client).json()["data"][0]
        assert not any("vendor" in k for k in row)
        assert not any("lifnr" in k.lower() for k in row)

    def test_the_result_is_marked_synthetic(self, client: TestClient) -> None:
        meta = _execute(client).json()["meta"]
        assert meta["synthetic"] is True
        assert meta["data_source"] == "SYNTHETIC_FIXTURE"

    def test_amounts_cross_the_api_as_strings(
        self, client: TestClient
    ) -> None:
        """A JSON number is a double and would round 23-digit money."""
        row = _execute(client).json()["data"][0]
        assert isinstance(row["amount_company_currency"], str)
        assert isinstance(row["amount_transaction_currency"], str)

    def test_dates_cross_the_api_as_iso(self, client: TestClient) -> None:
        row = _execute(client).json()["data"][0]
        assert len(row["posting_date"]) == 10
        assert row["posting_date"][4] == "-"


class TestTotalsAreNeverBlended:
    def test_totals_are_reported_per_currency(
        self, client: TestClient
    ) -> None:
        totals = _execute(client).json()["meta"]["totals"]
        currencies = [t["currency"] for t in totals]
        assert len(currencies) == len(set(currencies))
        assert len(currencies) > 1, "the fixture must span several currencies"

    def test_totals_cover_the_whole_set_not_the_page(
        self, client: TestClient
    ) -> None:
        """Invariant I7: a total that only covered the page would be a
        different number for every page of the same report."""
        body = _execute(client, page_size=5).json()
        counted = sum(t["row_count"] for t in body["meta"]["totals"])
        assert counted > len(body["data"])

    def test_the_payload_refuses_a_grand_total(
        self, client: TestClient
    ) -> None:
        meta = _execute(client).json()["meta"]
        assert "grand_total" not in meta
        assert "total" not in meta
        note = meta["totals_note"].lower()
        assert "per currency" in note
        assert "never added" in note


class TestKeysetPagination:
    def test_the_second_page_does_not_repeat_the_first(
        self, client: TestClient
    ) -> None:
        first = _execute(client, page_size=5).json()
        cursor = first["meta"]["pagination"]["next_cursor"]
        assert cursor, "the fixture must be larger than one page"
        second = _execute(client, page_size=5, cursor=cursor).json()

        def ids(body):
            return {
                (r["company_code"], r["accounting_document_number"],
                 r["fiscal_year"], r["line_item_number"])
                for r in body["data"]
            }

        assert not (ids(first) & ids(second)), "pages overlap"

    def test_has_more_is_explicit_on_the_final_page(
        self, client: TestClient
    ) -> None:
        """Inferring "more pages" from a full page is wrong exactly once -
        on the last page - and that is the case users notice."""
        body = _execute(
            client, start_date="2015-04-01", end_date="2015-04-02",
            page_size=1000,
        ).json()
        assert body["meta"]["pagination"]["has_more"] is False
        assert body["meta"]["pagination"]["next_cursor"] is None

    def test_a_malformed_cursor_is_refused(self, client: TestClient) -> None:
        r = _execute(client, cursor="!!!not-base64!!!")
        assert r.status_code == 400
        assert r.json()["code"].startswith("SEL")


class TestSelectionValidation:
    def test_an_inverted_date_range_is_refused(
        self, client: TestClient
    ) -> None:
        r = _execute(client, start_date="2020-12-31", end_date="2020-01-01")
        assert r.status_code == 400
        assert r.json()["code"] == "SEL_001"

    def test_an_unknown_mode_is_refused(self, client: TestClient) -> None:
        r = _execute(client, mode="Z")
        assert r.status_code in (400, 422)

    def test_an_unknown_sort_column_is_refused(
        self, client: TestClient
    ) -> None:
        r = _execute(client, sort=["drop_table:asc"])
        assert r.status_code == 400

    def test_a_sap_field_name_is_not_a_valid_sort_column(
        self, client: TestClient
    ) -> None:
        """Q17 at the query boundary."""
        r = _execute(client, sort=["budat:asc"])
        assert r.status_code == 400

    def test_a_page_size_above_the_limit_is_refused(
        self, client: TestClient
    ) -> None:
        r = _execute(client, page_size=5000)
        assert r.status_code in (400, 422)


class TestFiscalSelection:
    """SAP posting-period selection is REFUSED for the synthetic
    fixture, and that is the requirement (R-48).

    These two tests asserted `200` and read `fiscal_year` /
    `fiscal_period` out of the rows, against the real FBL1N@6400 whose
    Oct-Sep calendar and FY2017 nine-month stub were verified over
    1,392,252 rows. They passed only because the synthetic fixture had
    inherited the REAL dataset's selection config - including
    `sap_period_filtering_enabled=True`.

    A fixture has no verified fiscal semantics, so that flag was wrong
    on it: `test_only_profiled_datasets_enable_sap_period_filtering`
    caught it the moment the fixture got its own config. Enabling the
    flag again to make these two pass would be fitting the standard to
    the test.

    The FY2017 stub itself is not left unguarded - it is pinned by 38
    passing tests in `tests/unit/test_fiscal_transitions.py`, including
    the exact boundary (2017-09-30 -> FY2017/P9, 2017-10-01 ->
    FY2018/P1). What these two now pin is the refusal, which nothing
    else covered: an unprofiled dataset must say so rather than filter
    on semantics it has not verified.
    """

    def _fiscal(self, client: TestClient, **crit: int):
        body = {"mode": "B", "page_size": 200}
        body.update(crit)
        return client.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
            json=body,
            headers={"X-CSRF-Token": client.cookies.get("sap_csrf") or ""},
        )

    def test_an_unprofiled_dataset_refuses_sap_period_filtering(
        self, client: TestClient
    ) -> None:
        r = self._fiscal(
            client, fy_from=2019, period_from=1, fy_to=2019, period_to=12
        )
        assert r.status_code == 400, r.text
        assert r.json()["code"] == "SEL_001"

    def test_the_refusal_names_the_dataset_and_offers_the_alternative(
        self, client: TestClient
    ) -> None:
        """A refusal that does not say what to use instead sends the
        user to correct criteria that were never the problem."""
        r = self._fiscal(
            client, fy_from=2017, period_from=1, fy_to=2017, period_to=12
        )
        assert r.status_code == 400, r.text
        detail = r.json()["detail"]
        assert "FBL1N_6400_SYNTHETIC" in detail
        assert "Date Range" in detail
        # Not a generic "criteria are not valid".
        assert "pending validation" in detail
        assert r.json()["retryable"] is False

    def test_a_date_range_on_the_same_dataset_still_works(
        self, client: TestClient
    ) -> None:
        """The refusal is specific to SAP period semantics, not a
        blanket refusal of the dataset - otherwise the alternative the
        message offers would not exist."""
        r = _execute(client)
        assert r.status_code == 200, r.text
        assert r.json()["data"]


class TestAnUnmappedReportSaysWhy:
    """KE5Z@6400 is granted and catalogued but has no approved source
    mapping, so execution is refused. The refusal must say THAT, not the
    category's generic "criteria are not valid" - which sent the user to
    correct criteria that were never the problem. (This used FBL3N@1885
    over HTTP until the owner approved FBL3N/FBL5N on 2026-12-06. No
    database account holds KE5Z, so the in-memory analyst - which does -
    drives `_prepare` directly: the refusal is raised there, before any
    query.)"""

    def test_the_refusal_names_the_missing_mapping(self) -> None:
        from types import SimpleNamespace

        from app.api.v1.retrieval_routes import ExecuteRequest, _prepare
        from app.auth.store import development_users
        from app.errors.taxonomy import AppError

        user = development_users().find_by_username("archive_analyst")
        assert user is not None
        auth = SimpleNamespace(user=user, session=None)
        with pytest.raises(AppError) as caught:
            _prepare(
                auth,  # type: ignore[arg-type]
                "KE5Z@6400",
                ExecuteRequest(mode="A", start_date=None, end_date=None),
            )
        body = caught.value
        assert body.code == "SEL_001"
        assert "no approved source mapping" in (body.detail or "")
        assert "criteria are not valid" not in (body.detail or "")


@contextlib.contextmanager
def _analyst() -> Iterator[TestClient]:
    settings = load_settings({"APP_ENV": "local"})
    pool = psycopg_pool.ConnectionPool(
        conninfo=runtime_dsn(), min_size=1, max_size=3, open=True,
        reset=reset_pooled_connection,
    )
    try:
        app = create_app(settings, pool=pool)
        with TestClient(app) as c:
            c.post(
                "/api/v1/auth/login",
                json={"username": "archive_analyst", "password": DEV_PASSWORD},
            )
            yield c
    finally:
        pool.close()


def _csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.cookies.get("sap_csrf") or ""}


def _published_real(dataset_id: str) -> tuple[str, int, Decimal]:
    """The published version of a real FI dataset, with its count and LKR
    total MEASURED from the table - never copied from a report."""
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT v.dataset_version_id FROM sap_config.dataset_version v"
            "  JOIN sap_config.dataset d ON d.dataset_id = v.dataset_id"
            " WHERE v.dataset_id = %s AND v.state = 'PUBLISHED'"
            "   AND d.business_table = 'financial_accounting.line_item'",
            (dataset_id,),
        )
        row = cur.fetchone()
        if row is None:
            pytest.skip(
                f"{dataset_id} has no published version here; run "
                "scripts/provision_real_fi.py"
            )
        cur.execute(
            "SELECT count(*), sum(amount_company_currency)"
            "  FROM financial_accounting.line_item WHERE dataset_version_id = %s",
            (row[0],),
        )
        n, total = cur.fetchone()
    return str(row[0]), int(n), Decimal(total)


FULL_FBL3N = {"mode": "A", "start_date": "2010-04-01",
              "end_date": "2024-03-31"}


class TestApprovedRealReportsExecute:
    """FBL3N@1885 and FBL5N@1885 execute against the PUBLISHED version of
    `financial_accounting.line_item`, owner-approved 2026-12-06.

    The table also holds the untouched TRIAL loads of both files, so the
    totals assertions are what prove version scoping: without the
    published-version predicate FBL3N would report 253,748 rows and twice
    the LKR total."""

    def test_totals_cover_exactly_the_published_version(
        self, seeded: None
    ) -> None:
        _v, n, total = _published_real("FBL3N_1885")
        with _analyst() as c:
            r = c.post(
                "/api/v1/reports/FBL3N@1885/execute",
                json={**FULL_FBL3N, "page_size": 5}, headers=_csrf(c),
            )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["meta"]["synthetic"] is False
        assert body["meta"]["data_source"] == "REAL_APPROVED"
        assert body["meta"]["totals"] == [
            {"currency": "LKR", "row_count": n, "total": f"{total:.2f}"}
        ]
        assert len(body["data"]) == 5

    def test_columns_are_business_names_and_rows_carry_them(
        self, seeded: None
    ) -> None:
        with _analyst() as c:
            r = c.post(
                "/api/v1/reports/FBL5N@1885/execute",
                json={"mode": "A", "start_date": "2009-07-01",
                      "end_date": "2024-03-31", "page_size": 3},
                headers=_csrf(c),
            )
        assert r.status_code == 200, r.text
        body = r.json()
        names = [f["field"] for f in body["meta"]["columns"]]
        assert "reference_document_number" in names
        assert "reference" not in names, "the physical name is not exposed"
        for sap in ("XBLNR", "BELNR", "BUKRS", "DMSHB", "HKONT", "xblnr"):
            assert sap not in names
        assert set(body["data"][0]) >= set(names)

    def test_a_gl_filter_narrows_grid_and_totals_alike(
        self, seeded: None
    ) -> None:
        version, _n, _t = _published_real("FBL3N_1885")
        accounts = ["31003000", "40093001"]
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*), sum(amount_company_currency)"
                "  FROM financial_accounting.line_item WHERE dataset_version_id = %s"
                "   AND gl_account_code = ANY(%s)",
                (version, accounts),
            )
            want_n, want_total = cur.fetchone()
        with _analyst() as c:
            r = c.post(
                "/api/v1/reports/FBL3N@1885/execute",
                json={**FULL_FBL3N, "page_size": 50, "filters": [
                    {"field": "gl_account_code", "operator": "in",
                     "value": accounts}]},
                headers=_csrf(c),
            )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["meta"]["totals"] == [{
            "currency": "LKR", "row_count": int(want_n),
            "total": f"{Decimal(want_total):.2f}",
        }]
        assert {row["gl_account_code"] for row in body["data"]} <= set(accounts)

    def test_pages_follow_without_repeating_a_row(self, seeded: None) -> None:
        with _analyst() as c:
            first = c.post(
                "/api/v1/reports/FBL3N@1885/execute",
                json={**FULL_FBL3N, "page_size": 25}, headers=_csrf(c),
            ).json()
            cursor = first["meta"]["pagination"]["next_cursor"]
            assert cursor
            second = c.post(
                "/api/v1/reports/FBL3N@1885/execute",
                json={**FULL_FBL3N, "page_size": 25, "cursor": cursor},
                headers=_csrf(c),
            ).json()
        ids = [r["fact_id"] for r in first["data"] + second["data"]]
        assert len(ids) == 50
        assert len(set(ids)) == 50

    def test_a_fiscal_year_filter_is_accepted_now_that_it_is_profiled(
        self, seeded: None
    ) -> None:
        """R-48 lifted for FBL3N@1885, measured 2026-12-07.

        ⚠ THIS ASSERTED `400 SEL_001` WITH "R-48" IN THE DETAIL, and the
        refusal it pinned was correct until this dataset's fiscal calendar
        was measured over all 126,874 rows (0 unexplained, 0 NULL periods,
        FY2017 a nine-month stub ending 2017-09-30 in company 1885's own
        postings). See
        `docs/reports/fiscal-profile-company-1885-2026-12-07.md`.

        The refusal is NOT deleted - it moved to
        `test_a_fiscal_year_filter_is_still_refused_where_unprofiled`
        below, which points at a dataset that is genuinely still gated. A
        lifted gate must not take the proof that gating works with it.

        What is asserted here is that the filter is honoured, not merely
        tolerated: the row count must be LOWER than the unfiltered count
        and must match the database. A filter that returns 200 and
        silently ignores its own predicate is the worse defect, because
        the screen then reports a total over rows nobody asked for.
        """
        one_year = [{"field": "fiscal_year", "operator": "in", "value": [2019]}]
        with _analyst() as c:
            filtered = c.post(
                "/api/v1/reports/FBL3N@1885/execute",
                json={**FULL_FBL3N, "filters": one_year}, headers=_csrf(c),
            )
            unfiltered = c.post(
                "/api/v1/reports/FBL3N@1885/execute",
                json=dict(FULL_FBL3N), headers=_csrf(c),
            )
        assert filtered.status_code == 200, filtered.text
        got = filtered.json()["meta"]["totals"][0]["row_count"]
        whole = unfiltered.json()["meta"]["totals"][0]["row_count"]
        assert 0 < got < whole, (
            f"a fiscal year filter returned {got} of {whole} rows; it must "
            "narrow the result, not pass it through"
        )
        # Measured against THIS dataset's published version. `_measured`
        # is hardcoded to FBL5N_1885 (and defined below this point), so
        # reusing it here would silently compare an FBL3N answer against
        # an FBL5N count.
        version, _n, _t = _published_real("FBL3N_1885")
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM financial_accounting.line_item"
                " WHERE dataset_version_id = %s AND fiscal_year = %s",
                (version, 2019),
            )
            row = cur.fetchone()
        assert row is not None
        assert got == int(row[0]), (
            f"the API returned {got} rows for FY2019 but the published "
            f"FBL3N version holds {row[0]}"
        )

    def test_a_fiscal_year_filter_is_still_refused_where_unprofiled(
        self, seeded: None
    ) -> None:
        """R-48's refusal, kept after the gate was lifted for company 1885.

        The subject is the synthetic fixture, which is gated BY DESIGN: a
        fixture has no fiscal semantics to verify, and `registry.py`
        records that copying FBL1N@6400's verified calendar onto it was
        caught by the R-48 unit test. So this subject cannot be profiled
        out from under the test the way FBL3N@1885 just was.
        """
        with _analyst() as c:
            r = c.post(
                "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
                json={
                    "mode": "A",
                    "start_date": "2019-01-01",
                    "end_date": "2019-12-31",
                    "filters": [
                        {"field": "fiscal_year", "operator": "in",
                         "value": [2019]}
                    ],
                },
                headers=_csrf(c),
            )
        assert r.status_code == 400, r.text
        assert r.json()["code"] == "SEL_001"
        assert "R-48" in r.json()["detail"]

    def test_the_export_count_is_the_published_version(
        self, seeded: None
    ) -> None:
        """The export count was not version-scoped before 2026-12-06. With
        the trial rows present it would declare twice the rows."""
        _v, n, _t = _published_real("FBL5N_1885")
        body = {"mode": "A", "start_date": "2009-07-01",
                "end_date": "2024-03-31"}
        with _analyst() as c:
            notice = c.post(
                "/api/v1/reports/FBL5N@1885/export", json=body,
                headers=_csrf(c),
            )
            assert notice.status_code == 200, notice.text
            assert notice.json()["meta"]["synthetic"] is False
            assert notice.json()["data"]["row_count"] == n
            done = c.post(
                "/api/v1/reports/FBL5N@1885/export",
                json={**body, "acknowledge_format": True}, headers=_csrf(c),
            )
        assert done.status_code == 200, done.text
        assert done.headers["X-Export-Row-Count"] == str(n)
        assert done.headers["X-Export-Synthetic"] == "false"


class TestAuthorizationAtTheQueryBoundary:
    def test_an_ungranted_tcode_is_refused_before_any_query(
        self, client: TestClient
    ) -> None:
        r = client.post(
            "/api/v1/reports/ME2N@6400/execute",
            json={"mode": "A", "start_date": "2019-01-01",
                  "end_date": "2019-12-31"},
            headers={"X-CSRF-Token": client.cookies.get("sap_csrf") or ""},
        )
        assert r.status_code == 403
        assert r.json()["code"] == "AUTHZ_004"

    def test_execution_requires_a_csrf_token(
        self, client: TestClient
    ) -> None:
        r = client.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
            json={"mode": "A", "start_date": "2019-01-01",
                  "end_date": "2019-12-31"},
        )
        assert r.status_code == 401

    def test_execution_requires_a_session(self, seeded: None) -> None:
        settings = load_settings({"APP_ENV": "local"})
        pool = psycopg_pool.ConnectionPool(
            conninfo=runtime_dsn(), min_size=1, max_size=2, open=True
        )
        try:
            with TestClient(create_app(settings, pool=pool)) as anon:
                r = anon.post(
                    "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
                    json={"mode": "A", "start_date": "2019-01-01",
                          "end_date": "2019-12-31"},
                )
                assert r.status_code == 401
        finally:
            pool.close()


class TestRowLevelSecurityIsEnforcedByTheDatabase:
    def test_a_scope_outside_the_users_grant_returns_nothing(self) -> None:
        """RLS, verified directly rather than through the API.

        The route always scopes to the signed-in user's grants, so this
        proves the DATABASE enforces the policy - the property the whole
        authorisation model rests on. If this ever passes with rows, the
        policy is not doing its job and no application check can save it.
        """
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute("SET ROLE sap_app")
            cur.execute(
                "SELECT set_config('app.company_codes', %s, false)",
                ("9999",),
            )
            cur.execute(
                "SELECT set_config('app.source_systems', %s, false)",
                ("SYNTH-DEV",),
            )
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic"
            )
            assert cur.fetchone()[0] == 0

    def test_an_unset_scope_sees_nothing(self) -> None:
        """Fail-closed: a forgotten scope must yield zero rows, never all."""
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute("SET ROLE sap_app")
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic"
            )
            assert cur.fetchone()[0] == 0

    def test_the_correct_scope_does_see_rows(self) -> None:
        """The negative tests above would also pass if the table were
        empty or the role could not read it at all."""
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute("SET ROLE sap_app")
            cur.execute(
                "SELECT set_config('app.company_codes', %s, false)",
                ("6400",),
            )
            cur.execute(
                "SELECT set_config('app.source_systems', %s, false)",
                ("SYNTH-DEV",),
            )
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic"
            )
            assert cur.fetchone()[0] > 0

    def test_the_policy_is_forced_so_the_owner_is_not_exempt(self) -> None:
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT relrowsecurity, relforcerowsecurity "
                "FROM pg_class WHERE oid = "
                "'sap_synthetic.fbl1n_line_item_synthetic'::regclass"
            )
            enabled, forced = cur.fetchone()
            assert enabled is True
            assert forced is True


class TestProtectedDatabaseIsUntouched:
    def test_sap_bench_is_not_this_database(self) -> None:
        assert TEST_DB != "sap_bench"
        assert "sap_bench" not in DSN

    def test_sap_bench_has_no_synthetic_schema(self) -> None:
        if os.environ.get("SKIP_BENCH_CHECK"):  # pragma: no cover
            pytest.skip("bench check disabled")
        with (
            psycopg.connect(
                "host=127.0.0.1 user=postgres dbname=sap_bench"
            ) as conn,
            conn.cursor() as cur,
        ):
            cur.execute(
                "SELECT count(*) FROM pg_namespace "
                "WHERE nspname IN ('sap_synthetic','sap_auth')"
            )
            assert cur.fetchone()[0] == 0


def _login(client: TestClient, username: str) -> None:
    client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": DEV_PASSWORD},
    )


def _export(
    client: TestClient, *, key: str = "FBL1N@6400-SYNTHETIC", **body
):
    """Defaults to the SYNTHETIC key, because that is the dataset these
    tests publish and export.

    It was `FBL1N@6400` - the REAL dataset - and passed only because
    the real dataset silently fell back to the synthetic table. Since
    2026-12-06 `FBL1N@6400` refuses with `SEL_001` (Q20 pending), so
    this default would have made eleven export tests assert the
    refusal's shape rather than the workbook's.
    """
    payload = {
        "mode": "A",
        "start_date": "2015-04-01",
        "end_date": "2023-03-31",
    }
    payload.update(body)
    return client.post(
        f"/api/v1/reports/{key}/export",
        json=payload,
        headers={"X-CSRF-Token": client.cookies.get("sap_csrf") or ""},
    )


class TestExportIsAuthorisedBeforeAnythingIsCounted:
    def test_a_viewer_without_export_permission_is_refused(
        self, client: TestClient
    ) -> None:
        """The default client is `archive_viewer`.

        It must learn nothing about the row count it would have got.
        """
        r = _export(client)
        assert r.status_code == 403
        assert r.json()["code"] == "AUTHZ_005"
        assert "row_count" not in r.text

    def test_an_ungranted_tcode_is_refused(self, client: TestClient) -> None:
        _login(client, "archive_analyst")
        r = _export(client, key="ME2N@6400")
        assert r.status_code == 403
        assert r.json()["code"] == "AUTHZ_004"

    def test_a_state_changing_export_needs_csrf(self, client: TestClient) -> None:
        _login(client, "archive_analyst")
        r = client.post(
            "/api/v1/reports/FBL1N@6400-SYNTHETIC/export",
            json={"mode": "A", "start_date": "2015-04-01", "end_date": "2023-03-31"},
        )
        assert r.status_code == 401


class TestTheUserIsToldTheFormatBeforeTheExportBegins:
    """Q21 §6 prohibits starting a partitioned export with no warning."""

    def test_the_first_call_returns_a_notice_and_no_file(
        self, client: TestClient
    ) -> None:
        _login(client, "archive_analyst")
        r = _export(client)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/json")
        body = r.json()
        assert body["meta"]["acknowledgement_required"] is True
        assert body["data"]["row_count"] == ROWS
        assert body["data"]["format"] == "xlsx"

    def test_the_notice_states_the_count_and_the_format(
        self, client: TestClient
    ) -> None:
        _login(client, "archive_analyst")
        notice = _export(client).json()["data"]["notice"]
        assert f"{ROWS:,} rows" in notice
        assert "Excel" in notice

    def test_an_acknowledged_call_returns_a_real_workbook(
        self, client: TestClient
    ) -> None:
        _login(client, "archive_analyst")
        r = _export(client, acknowledge_format=True)
        assert r.status_code == 200
        assert "spreadsheetml" in r.headers["content-type"]
        # A real xlsx is a ZIP container.
        assert r.content[:2] == b"PK"

    def test_the_delivered_counts_travel_with_the_file(
        self, client: TestClient
    ) -> None:
        """So the user can reconcile against the screen (§6)."""
        _login(client, "archive_analyst")
        r = _export(client, acknowledge_format=True)
        assert r.headers["X-Export-Row-Count"] == str(ROWS)
        assert r.headers["X-Export-Part-Count"] == "1"
        assert r.headers["X-Export-Synthetic"] == "true"

    def test_the_filename_is_offered_as_an_attachment(
        self, client: TestClient
    ) -> None:
        _login(client, "archive_analyst")
        disposition = _export(client, acknowledge_format=True).headers[
            "Content-Disposition"
        ]
        assert disposition.startswith("attachment;")
        assert ".xlsx" in disposition


class TestTheExportedFileObeysTheNamingStandard:
    def _workbook(self, client: TestClient):
        import io

        import openpyxl

        _login(client, "archive_analyst")
        r = _export(client, acknowledge_format=True)
        assert r.status_code == 200, r.text
        return openpyxl.load_workbook(io.BytesIO(r.content))

    def test_no_header_is_an_sap_technical_field_name(
        self, client: TestClient
    ) -> None:
        from app.columns.validation import SAP_TECHNICAL_FIELD_NAMES

        sheet = self._workbook(client)["FBL1N"]
        headers = [str(c.value) for c in sheet[1]]
        assert headers, "an empty header row would pass every assertion"
        for header in headers:
            squashed = "".join(ch for ch in header.lower() if ch.isalnum())
            assert squashed not in SAP_TECHNICAL_FIELD_NAMES, (
                f"exported header {header!r} is an SAP technical field name"
            )

    def test_no_vendor_column_is_exported(self, client: TestClient) -> None:
        """Q20: the vendor pair is unresolved, so it is not exposed."""
        sheet = self._workbook(client)["FBL1N"]
        for cell in sheet[1]:
            assert "vendor" not in str(cell.value).lower()

    def test_every_data_row_is_present(self, client: TestClient) -> None:
        sheet = self._workbook(client)["FBL1N"]
        assert sheet.max_row - 1 == ROWS

    def test_export_matches_the_visible_columns_and_order_across_pages(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import io

        from openpyxl import load_workbook

        _login(client, "archive_analyst")
        sample = _execute(client).json()["data"][0]
        filters = [{"field": "document_type", "operator": "eq", "value": sample["document_type"]}]
        sort = ["posting_date:asc"]
        expected = _execute(client, filters=filters, sort=sort, page_size=1000).json()
        assert len(expected["data"]) > 5

        monkeypatch.setattr("app.api.v1.retrieval_routes.MAX_PAGE_SIZE", 5)
        columns = ["accounting_document_number", "company_code"]
        response = _export(
            client, columns=columns, filters=filters, sort=sort,
            page_size=2, acknowledge_format=True,
        )
        assert response.status_code == 200, response.text
        with io.BytesIO(response.content) as payload:
            workbook = load_workbook(payload)
        rows = list(workbook["FBL1N"].values)
        assert rows[0] == ("Accounting Document", "Company Code")
        assert rows[1:] == [tuple(row[field] for field in columns) for row in expected["data"]]
        assert int(response.headers["X-Export-Row-Count"]) == len(rows) - 1

    @pytest.mark.parametrize("columns", [[], ["vendor_code"], ["company_code", "company_code"]])
    def test_export_rejects_invalid_column_lists(self, client: TestClient, columns: list[str]) -> None:
        _login(client, "archive_analyst")
        response = _export(client, columns=columns, acknowledge_format=True)
        assert response.status_code in (400, 422)

    def test_dates_are_written_in_display_format(
        self, client: TestClient
    ) -> None:
        import re

        sheet = self._workbook(client)["FBL1N"]
        headers = [str(c.value) for c in sheet[1]]
        index = headers.index("Posting Date")
        value = str(sheet[2][index].value)
        assert re.fullmatch(r"\d{2}-\d{2}-\d{4}", value), value

    def test_identifiers_keep_their_leading_zeros(
        self, client: TestClient
    ) -> None:
        """A reformatted identifier matches nothing on re-query."""
        sheet = self._workbook(client)["FBL1N"]
        headers = [str(c.value) for c in sheet[1]]
        index = headers.index("G/L Account")
        values = [str(sheet[r][index].value) for r in range(2, 12)]
        assert any(v.startswith("0") for v in values), values
        assert all("E+" not in v for v in values)

    def test_the_manifest_records_the_blocked_vendor_column(
        self, client: TestClient
    ) -> None:
        """§5 requires "columns omitted, and why"."""
        sheet = self._workbook(client)["Manifest"]
        text = "\n".join(
            str(v) for row in sheet.iter_rows(values_only=True) for v in row
        )
        assert "vendor_code" in text
        assert "Q20" in text

    def test_the_manifest_records_the_filters_verbatim(
        self, client: TestClient
    ) -> None:
        sheet = self._workbook(client)["Manifest"]
        text = "\n".join(
            str(v) for row in sheet.iter_rows(values_only=True) for v in row
        )
        assert "2015-04-01" in text
        assert "2023-03-31" in text

    def test_the_manifest_marks_the_data_as_synthetic(
        self, client: TestClient
    ) -> None:
        sheet = self._workbook(client)["Manifest"]
        text = "\n".join(
            str(v) for row in sheet.iter_rows(values_only=True) for v in row
        ).upper()
        assert "SYNTHETIC" in text


class TestTotalsDescribeTheRowsTheGridShows:
    """Invariant I8, added because it was broken.

    `filters` was added to `build_select` without being added to
    `build_totals`. Measured against `sap_provision_test` on 2026-12-05:
    under `transaction_currency_code = 'INR'` the grid returned **101**
    rows while the totals panel reported **400** across FOUR currencies,
    three of which had no row on screen.

    On a financial report that is not a cosmetic defect - it is a false
    statement of totals, and worse than reporting no totals at all.
    These tests pin both halves: the count agrees, and no currency
    appears in the totals that does not appear in the rows.
    """

    FILTER = [{
        "field": "transaction_currency_code",
        "operator": "eq",
        "value": "INR",
    }]

    def test_the_total_row_count_equals_the_filtered_row_count(
        self, client: TestClient
    ) -> None:
        unfiltered = _execute(client, page_size=1000).json()
        filtered = _execute(
            client, page_size=1000, filters=self.FILTER
        ).json()

        rows = len(filtered["data"])
        totals = sum(t["row_count"] for t in filtered["meta"]["totals"])
        assert rows > 0, "a vacuous filter would make this prove nothing"
        assert rows < sum(
            t["row_count"] for t in unfiltered["meta"]["totals"]
        ), "the filter must actually exclude rows, or the test is vacuous"
        assert totals == rows, (
            f"totals cover {totals} rows but the grid shows {rows}: the "
            "totals do not describe the filtered set"
        )

    def test_no_currency_is_totalled_that_has_no_rows(
        self, client: TestClient
    ) -> None:
        body = _execute(client, page_size=1000, filters=self.FILTER).json()
        in_rows = {r["transaction_currency_code"] for r in body["data"]}
        in_totals = {t["currency"] for t in body["meta"]["totals"]}
        assert in_totals == in_rows, (
            f"totals report {sorted(in_totals)} but the rows contain "
            f"{sorted(in_rows)}"
        )

    def test_the_filtered_sum_is_not_the_unfiltered_sum(
        self, client: TestClient
    ) -> None:
        """The sharpest form: the MONEY has to change.

        A count could coincide; a per-currency sum over a strict subset
        cannot equal the whole unless the excluded rows sum to zero.
        """
        from decimal import Decimal

        def inr(payload: dict) -> Decimal | None:
            for t in payload["meta"]["totals"]:
                if t["currency"] == "INR":
                    return Decimal(t["total"])
            return None

        unfiltered = _execute(client, page_size=1000).json()
        filtered = _execute(
            client, page_size=1000, filters=self.FILTER
        ).json()
        # The INR total itself is unchanged by an INR filter - that is
        # correct and is the point: filtering must not alter the INR
        # figure, only remove the other currencies' rows from the panel.
        assert inr(filtered) == inr(unfiltered)
        assert len(filtered["meta"]["totals"]) == 1
        assert len(unfiltered["meta"]["totals"]) > 1


FULL_FBL5N = {"mode": "A", "start_date": "2009-07-01",
              "end_date": "2024-03-31"}


def _fbl5n(c: TestClient, filters: list[dict[str, Any]]) -> Any:
    return c.post(
        "/api/v1/reports/FBL5N@1885/execute",
        json={**FULL_FBL5N, "page_size": 5, "filters": filters},
        headers=_csrf(c),
    )


def _measured(where: str, params: tuple[Any, ...]) -> int:
    """Rows of the PUBLISHED FBL5N version matching `where` - from the
    table, never copied from a probe."""
    version, _n, _t = _published_real("FBL5N_1885")
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM financial_accounting.line_item"  # noqa: S608 - test-local literal predicates
            f" WHERE dataset_version_id = %s AND {where}",
            (version, *params),
        )
        row = cur.fetchone()
    assert row is not None
    return int(row[0])


def _rows(body: dict[str, Any]) -> int:
    return sum(t["row_count"] for t in body["meta"]["totals"])


class TestColumnFilterValuesAreTypedByTheColumn:
    """Results-grid column filters (step 2, 2026-12-06).

    Before typed coercion the value was bound exactly as JSON delivered
    it. Each test below pins one defect MEASURED against the live API.
    """

    def test_a_non_number_on_an_amount_is_a_400_not_a_retryable_500(
        self, seeded: None
    ) -> None:
        """Measured: 500 GEN_500 `retryable: true` for `gt "abc"`."""
        with _analyst() as c:
            r = _fbl5n(c, [{"field": "amount_company_currency",
                            "operator": "gt", "value": "abc"}])
        assert r.status_code == 400, r.text
        assert r.json()["code"] == "SEL_001"
        assert r.json()["retryable"] is False

    def test_a_display_format_date_is_refused_not_read_by_datestyle(
        self, seeded: None
    ) -> None:
        """Measured: `"04-08-2015"` answered 200 and matched 4 August
        under DateStyle DMY - the meaning depended on a server setting."""
        with _analyst() as c:
            refused = _fbl5n(c, [{"field": "posting_date", "operator": "eq",
                                  "value": "04-08-2015"}])
            iso = _fbl5n(c, [{"field": "posting_date", "operator": "eq",
                              "value": "2015-08-04"}])
        assert refused.status_code == 400, refused.text
        assert "YYYY-MM-DD" in refused.json()["detail"]
        assert iso.status_code == 200, iso.text
        want = _measured("posting_date = %s", (date(2015, 8, 4),))
        assert want > 0
        assert _rows(iso.json()) == want

    def test_an_impossible_calendar_date_is_refused(
        self, seeded: None
    ) -> None:
        with _analyst() as c:
            r = _fbl5n(c, [{"field": "posting_date", "operator": "eq",
                            "value": "2015-02-30"}])
        assert r.status_code == 400, r.text

    def test_an_amount_float_is_refused_and_a_string_is_exact(
        self, seeded: None
    ) -> None:
        """Money is Decimal, never float."""
        with _analyst() as c:
            as_float = _fbl5n(c, [{"field": "amount_company_currency",
                                   "operator": "gt", "value": 1000.5}])
            as_text = _fbl5n(c, [{"field": "amount_company_currency",
                                  "operator": "gt", "value": "1000.50"}])
        assert as_float.status_code == 400, as_float.text
        assert "string" in as_float.json()["detail"]
        assert as_text.status_code == 200, as_text.text
        want = _measured("amount_company_currency > %s", (Decimal("1000.50"),))
        assert want > 0
        assert _rows(as_text.json()) == want

    def test_text_contains_is_case_insensitive_and_literal(
        self, seeded: None
    ) -> None:
        with _analyst() as c:
            lower = _fbl5n(c, [{"field": "document_type",
                                "operator": "contains", "value": "dz"}])
        assert lower.status_code == 200, lower.text
        want = _measured("document_type ILIKE %s", ("%dz%",))
        assert want > 0
        assert _rows(lower.json()) == want

    def test_empty_contains_and_a_number_on_text_are_refused(
        self, seeded: None
    ) -> None:
        with _analyst() as c:
            empty = _fbl5n(c, [{"field": "document_type",
                                "operator": "contains", "value": "  "}])
            number = _fbl5n(c, [{"field": "document_type",
                                 "operator": "eq", "value": 5}])
        assert empty.status_code == 400, empty.text
        assert number.status_code == 400, number.text

    def test_the_export_applies_the_same_column_filters(
        self, seeded: None
    ) -> None:
        """The file must hold what the screen shows."""
        flt = [{"field": "document_type", "operator": "eq", "value": "DZ"}]
        with _analyst() as c:
            notice = c.post(
                "/api/v1/reports/FBL5N@1885/export",
                json={**FULL_FBL5N, "filters": flt}, headers=_csrf(c),
            )
        assert notice.status_code == 200, notice.text
        want = _measured("document_type = %s", ("DZ",))
        assert 0 < want < _published_real("FBL5N_1885")[1]
        assert notice.json()["data"]["row_count"] == want


class TestFilterableTellsTheTruth:
    """`filterable` was True for every column while the server refused a
    fiscal filter for FBL3N/FBL5N (R-48) - measured 2026-12-06.

    ⚠ THE DEFECT WAS THE DISAGREEMENT, NOT THE VALUE. `filterable` and
    what `execute` accepts must be one decision; measured 2026-12-06 they
    were two, and the flag said yes where the server said no. On
    2026-12-07 R-48 was lifted for company 1885's three FI datasets, so
    the agreement now has to hold in the opposite direction - the flag
    must say yes because the server does. The pair of tests below asserts
    it from both ends, which is what makes the flag meaningful rather
    than merely consistent with itself.
    """

    def test_fiscal_columns_are_filterable_now_that_they_are_profiled(
        self, seeded: None
    ) -> None:
        """FBL5N@1885 was profiled 2026-12-07 (830 rows, 0 unexplained).

        This asserted `is False` for both fiscal columns while the gate
        was down. Inverted rather than deleted, because the requirement is
        unchanged: the flag must match what `execute` does. The companion
        `test_every_advertised_filter_is_accepted` then proves the
        server honours every column this marks filterable, so the two
        cannot drift apart again.
        """
        with _analyst() as c:
            r = _fbl5n(c, [])
            listed = c.get("/api/v1/catalogue/FBL5N@1885/columns")
        assert r.status_code == 200, r.text
        for fields in (r.json()["meta"]["columns"],
                       listed.json()["data"]["fields"]):
            flags = {f["field"]: f["filterable"] for f in fields}
            assert flags["fiscal_year"] is True
            assert flags["fiscal_period"] is True
            assert flags["posting_date"] is True
            assert flags["amount_company_currency"] is True

    def test_fiscal_columns_stay_unfilterable_where_still_gated(
        self, seeded: None
    ) -> None:
        """The flag must still say NO where the server still refuses.

        Without this, lifting the gate for three datasets would leave
        nothing asserting that `filterable` can ever be False for a
        fiscal column - and a flag that is always True is not a flag.
        The synthetic fixture is gated by design (R-48: a fixture has no
        fiscal semantics to verify), so it cannot be profiled away.
        """
        with _analyst() as c:
            listed = c.get(
                "/api/v1/catalogue/FBL1N@6400-SYNTHETIC/columns"
            )
        assert listed.status_code == 200, listed.text
        flags = {
            f["field"]: f["filterable"]
            for f in listed.json()["data"]["fields"]
        }
        assert flags["fiscal_year"] is False
        assert flags["fiscal_period"] is False
        assert flags["posting_date"] is True

    def test_every_advertised_filter_is_accepted(
        self, seeded: None
    ) -> None:
        """Both directions: what is marked filterable must not be refused,
        or the flag is as wrong as before, in the other direction."""
        with _analyst() as c:
            columns = _fbl5n(c, []).json()["meta"]["columns"]
            for f in columns:
                if not f["filterable"]:
                    continue
                r = _fbl5n(c, [{"field": f["field"],
                                "operator": "is_not_null"}])
                assert r.status_code == 200, (f["field"], r.text)


class TestSortedResultsPageCompletely:
    """Measured 2026-12-06: page 2 of ANY sorted result answered 500
    (`cursor arity does not match ordering arity`) - the cursor carried the
    sort columns alone. Fixing that exposed the next defect in line: a row
    comparison is NULL when a sort value is NULL, so sorting on a column
    with empty values (FBL5N Clearing Document: 56 of 830) would skip rows
    without an error. Each case pages the WHOLE result and must return
    every published row exactly once, in order, NULLs last."""

    @pytest.mark.parametrize("sort", [
        ["posting_date:asc"],
        ["clearing_document_number:asc"],
        ["document_type:asc", "clearing_document_number:asc"],
    ])
    def test_every_row_once_in_order(
        self, seeded: None, sort: list[str]
    ) -> None:
        _v, total, _t = _published_real("FBL5N_1885")
        rows: list[dict[str, Any]] = []
        cursor = None
        with _analyst() as c:
            for _ in range(100):
                r = c.post(
                    "/api/v1/reports/FBL5N@1885/execute",
                    json={**FULL_FBL5N, "page_size": 37, "sort": sort,
                          "cursor": cursor},
                    headers=_csrf(c),
                )
                assert r.status_code == 200, r.text
                body = r.json()
                rows += body["data"]
                cursor = body["meta"]["pagination"]["next_cursor"]
                if not body["meta"]["pagination"]["has_more"]:
                    break
        ids = [row["fact_id"] for row in rows]
        assert len(ids) == total
        assert len(set(ids)) == total
        fields = [s.split(":")[0] for s in sort]

        def key(row: dict[str, Any]) -> tuple[Any, ...]:
            # ASC NULLS LAST, as PostgreSQL orders it.
            return tuple((row[f] is None, row[f] or "") for f in fields)

        keys = [key(row) for row in rows]
        assert keys == sorted(keys)
        if "clearing_document_number" in fields:
            empties = [row for row in rows if row["clearing_document_number"] is None]
            assert len(empties) > 0, "the case must exercise NULLs to mean anything"


class TestAsynchronousExportJobs:
    """Selections exceeding SYNCHRONOUS_EXPORT_MAX_ROWS run asynchronously
    instead of failing with EXP_002, preserving Q21 notice, RLS scope,
    snapshot consistency, and permission checks."""

    def _poll_until_done(self, client: TestClient, job_id: str) -> dict[str, Any]:
        import time

        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            r = client.get(f"/api/v1/export-jobs/{job_id}")
            assert r.status_code == 200, r.text
            data = r.json()["data"]
            if data["status"] in ("completed", "failed", "cancelled"):
                return data
            time.sleep(0.05)
        raise AssertionError(f"export job {job_id} did not complete within 15s")

    def test_large_selection_previews_and_completes_excel_asynchronously(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import io

        import openpyxl

        monkeypatch.setattr(
            "app.api.v1.retrieval_routes.SYNCHRONOUS_EXPORT_MAX_ROWS", 100
        )
        _login(client, "archive_analyst")

        preview = _export(client)
        assert preview.status_code == 200, preview.text
        preview_data = preview.json()["data"]
        assert preview_data["row_count"] == ROWS
        assert preview_data["async_required"] is True
        assert preview_data["synchronous_max_rows"] == 100

        accepted = _export(client, acknowledge_format=True)
        assert accepted.status_code == 202, accepted.text
        job = accepted.json()["data"]
        assert accepted.json()["meta"]["async_job"] is True
        assert job["row_count"] == ROWS

        done = self._poll_until_done(client, job["job_id"])
        assert done["status"] == "completed", done
        assert done["rows_written"] == ROWS

        downloaded = client.get(f"/api/v1/export-jobs/{job['job_id']}/download")
        assert downloaded.status_code == 200, downloaded.text
        assert downloaded.headers["X-Export-Row-Count"] == str(ROWS)
        assert downloaded.headers["X-Export-Part-Count"] == "1"
        assert "spreadsheetml" in downloaded.headers["content-type"]

        wb = openpyxl.load_workbook(io.BytesIO(downloaded.content))
        assert wb["FBL1N"].max_row - 1 == ROWS
        assert "Manifest" in wb.sheetnames
        wb.close()

    def test_large_csv_archive_completes_asynchronously(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import io
        import zipfile

        monkeypatch.setattr(
            "app.api.v1.retrieval_routes.SYNCHRONOUS_EXPORT_MAX_ROWS", 100
        )
        _login(client, "archive_analyst")

        accepted = _export(client, format="csv", acknowledge_format=True)
        assert accepted.status_code == 202, accepted.text
        job_id = accepted.json()["data"]["job_id"]

        done = self._poll_until_done(client, job_id)
        assert done["status"] == "completed", done

        downloaded = client.get(f"/api/v1/export-jobs/{job_id}/download")
        assert downloaded.status_code == 200, downloaded.text
        assert downloaded.headers["content-type"] == "application/zip"
        assert downloaded.headers["X-Export-Row-Count"] == str(ROWS)
        with zipfile.ZipFile(io.BytesIO(downloaded.content)) as archive:
            csvs = [n for n in archive.namelist() if n.endswith(".csv")]
            assert len(csvs) == 1
            assert "manifest.txt" in archive.namelist()
            lines = archive.read(csvs[0]).decode("utf-8-sig").strip().split("\r\n")
            assert len(lines) - 1 == ROWS

    def test_export_job_routes_enforce_auth_csrf_and_ownership(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "app.api.v1.retrieval_routes.SYNCHRONOUS_EXPORT_MAX_ROWS", 100
        )
        _login(client, "archive_analyst")
        accepted = _export(client, acknowledge_format=True)
        assert accepted.status_code == 202, accepted.text
        job_id = accepted.json()["data"]["job_id"]
        self._poll_until_done(client, job_id)

        # Missing CSRF on cancel is refused.
        no_csrf = client.post(f"/api/v1/export-jobs/{job_id}/cancel")
        assert no_csrf.status_code == 401

        # Unknown job id returns 404.
        missing = client.get("/api/v1/export-jobs/does-not-exist")
        assert missing.status_code == 404
        assert missing.json()["code"] == "GEN_001"

        # Another user cannot read or download someone else's job (404).
        _login(client, "archive_viewer")
        other_get = client.get(f"/api/v1/export-jobs/{job_id}")
        assert other_get.status_code == 404
        other_dl = client.get(f"/api/v1/export-jobs/{job_id}/download")
        assert other_dl.status_code == 404

