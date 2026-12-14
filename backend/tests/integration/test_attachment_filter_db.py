"""The attachment filter (revision 0035), over HTTP and in the database.

Every expected figure is MEASURED here from `sap_provision_test` by an
independent query - never copied from the evidence report - so the tests
stay true if the evidence is re-imported for a new version.

Needs the evidence imported:
    cd backend && python ../scripts/provision_attachment_evidence.py
"""
from __future__ import annotations

from decimal import Decimal

import pytest

pytestmark = [
    pytest.mark.integration, pytest.mark.database, pytest.mark.api,
    # Publishes the FBL1N fixture version the no-evidence test needs.
    pytest.mark.usefixtures("seeded"),
]

psycopg = pytest.importorskip("psycopg")

from app.columns.registry_seed import SYNTHETIC_DATASET_ID  # noqa: E402
from tests.integration.test_retrieval_api_db import (  # noqa: E402
    DSN,
    _analyst,
    _csrf,
    _published_real,
    seeded,  # noqa: F401 - a fixture, used by name
)

FULL = {"mode": "A", "start_date": "2009-07-01", "end_date": "2024-03-31"}
STATES = {
    "available": "FILE_AVAILABLE",
    "not_delivered": "NOT_DELIVERED",
    "none_found": "NONE_FOUND",
    "unknown": "UNKNOWN",
}


def _evidence_version(dataset_id: str) -> str:
    version, _n, _t = _published_real(dataset_id)
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM financial_accounting.document_attachment_state "
            "WHERE line_item_version_id = %s",
            (version,),
        )
        if cur.fetchone()[0] == 0:
            pytest.skip(
                f"no attachment evidence for {dataset_id} {version}; run "
                "scripts/provision_attachment_evidence.py"
            )
    return version


def _measured(version: str, state: str) -> tuple[int, Decimal]:
    """Line items, and their LKR total, whose DOCUMENT is in `state`."""
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT count(*), coalesce(sum(li.amount_company_currency), 0) "
            "FROM financial_accounting.line_item li JOIN financial_accounting.document_attachment_state s "
            "  ON s.line_item_version_id = li.dataset_version_id "
            " AND s.company_code = li.company_code "
            " AND s.accounting_document_number = li.accounting_document_number "
            " AND s.fiscal_year = li.fiscal_year "
            "WHERE li.dataset_version_id = %s AND s.attachment_state = %s",
            (version, state),
        )
        n, total = cur.fetchone()
    return int(n), Decimal(total)


def _execute(c, key: str, **extra):
    return c.post(
        f"/api/v1/reports/{key}/execute",
        json={**FULL, "page_size": 50, **extra}, headers=_csrf(c),
    )


def _row_count(body) -> int:
    return sum(t["row_count"] for t in body["meta"]["totals"])


class TestTheFilterIsExact:
    def test_each_state_returns_exactly_its_documents_line_items(self) -> None:
        """Grid and totals both agree with an independent join (I8)."""
        version = _evidence_version("FBL3N_1885")
        with _analyst() as c:
            for api, state in STATES.items():
                want_n, want_total = _measured(version, state)
                r = _execute(c, "FBL3N@1885", attachments=[api])
                assert r.status_code == 200, r.text
                body = r.json()
                totals = body["meta"]["totals"]
                if want_n == 0:
                    assert totals == []
                    continue
                assert totals == [{
                    "currency": "LKR", "row_count": want_n,
                    "total": f"{want_total:.2f}",
                }], api
                assert len(body["data"]) == min(50, want_n), api

    def test_the_four_states_partition_the_whole_dataset(self) -> None:
        """No line item is lost or counted twice, to the row and the cent."""
        _evidence_version("FBL3N_1885")
        _v, n, total = _published_real("FBL3N_1885")
        rows, money = 0, Decimal("0")
        with _analyst() as c:
            for api in STATES:
                body = _execute(c, "FBL3N@1885", attachments=[api]).json()
                for t in body["meta"]["totals"]:
                    rows += t["row_count"]
                    money += Decimal(t["total"])
        assert (rows, money) == (n, total)

    def test_not_delivered_is_never_counted_as_available(self) -> None:
        """Owner decision 3: 'recorded, not delivered' stays separate."""
        version = _evidence_version("FBL3N_1885")
        with _analyst() as c:
            available = _row_count(
                _execute(c, "FBL3N@1885", attachments=["available"]).json()
            )
            both = _row_count(_execute(
                c, "FBL3N@1885", attachments=["available", "not_delivered"]
            ).json())
        assert available == _measured(version, "FILE_AVAILABLE")[0]
        assert both == available + _measured(version, "NOT_DELIVERED")[0]
        assert both > available

    def test_the_export_counts_the_filtered_set(self) -> None:
        version = _evidence_version("FBL3N_1885")
        with _analyst() as c:
            r = c.post(
                "/api/v1/reports/FBL3N@1885/export",
                json={**FULL, "attachments": ["available"]}, headers=_csrf(c),
            )
        assert r.status_code == 200, r.text
        assert r.json()["data"]["row_count"] == _measured(version, "FILE_AVAILABLE")[0]

    def test_the_exported_FILE_holds_exactly_the_filtered_rows(self) -> None:
        """The notice's count is computed by one query and the file's rows
        by another; a mutation that dropped the filter from the row stream
        alone passed every other test here. So the workbook is read."""
        import io

        from openpyxl import load_workbook

        version = _evidence_version("FBL3N_1885")
        sizes = {api: _measured(version, s)[0] for api, s in STATES.items()}
        api = min((a for a in sizes if sizes[a]), key=lambda a: sizes[a])
        with _analyst() as c:
            r = c.post(
                "/api/v1/reports/FBL3N@1885/export",
                json={**FULL, "attachments": [api], "acknowledge_format": True},
                headers=_csrf(c),
            )
        assert r.status_code == 200, r.text
        book = load_workbook(io.BytesIO(r.content), read_only=True)
        data_rows = sum(1 for _ in book.worksheets[0].iter_rows()) - 1
        manifest = {
            row[0]: row[1] for row in book["Manifest"].iter_rows(values_only=True)
        }
        assert data_rows == sizes[api]
        assert f"attachments={api}" in str(manifest["Filters applied"])


class TestTheSummaryTellsTheTruth:
    def test_document_counts_and_their_basis(self) -> None:
        version = _evidence_version("FBL3N_1885")
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT attachment_state, count(*) FROM "
                "financial_accounting.document_attachment_state WHERE line_item_version_id "
                "= %s GROUP BY 1",
                (version,),
            )
            want = dict(cur.fetchall())
        with _analyst() as c:
            summary = _execute(c, "FBL3N@1885", page_size=1).json()["meta"]["attachments"]
        assert summary["offered"] is True
        assert summary["unit"] == "documents"
        assert summary["documents"] == {
            api: int(want.get(state, 0)) for api, state in STATES.items()
        }
        # The owner's condition on RUN_LOG: the basis is in the payload.
        bases = {(e["state"], e["basis"]) for e in summary["evidence"]}
        assert ("none_found", "RUN_LOG") in bases
        assert all(e["meaning"] for e in summary["evidence"])

    def test_a_dataset_with_no_evidence_is_not_offered_and_refuses(self) -> None:
        """Nothing was delivered for FBL1N, so 'none found' would be false.

        Driven through `FBL1N@6400-SYNTHETIC`, not `FBL1N@6400`. The
        real 6400 key refuses with `SEL_001` (Q20 pending) since
        2026-12-06, and that refusal arrives BEFORE any attachment
        summary - so this test would have asserted the Q20 message's
        shape while reporting that it had checked the attachment
        filter.

        The substitute preserves the exact condition, measured rather
        than assumed:

        * `financial_accounting.document_attachment` holds **0** FBL1N
          rows and `document_attachment_state` holds **0** - so there
          is genuinely no evidence for this T-Code, in either table.
        * `archive_analyst` IS granted `SYNTH-DEV/6400/FBL1N`
          (VIEW + EXECUTE_REPORT + VIEW_TOTALS + EXPORT_EXCEL), so the
          request reaches the attachment logic rather than `AUTHZ_004`.

        ⚠ `FBL1N@1885` was rejected as the substitute: `archive_analyst`
        holds 1885 for **FBL3N/FBL5N only** (§9 per-T-Code narrowing),
        so it would answer `AUTHZ_004`. `FBL5N@1885` was rejected too -
        it has **753** `document_attachment_state` rows, so it is not a
        no-evidence dataset.
        """
        key = "FBL1N@6400-SYNTHETIC"
        with _analyst() as c:
            body = _execute(
                c, key, start_date="2019-01-01", end_date="2019-12-31",
                page_size=1,
            ).json()
            assert body["meta"]["attachments"]["offered"] is False
            assert "not delivered" in body["meta"]["attachments"]["note"]
            r = _execute(
                c, key, start_date="2019-01-01", end_date="2019-12-31",
                attachments=["none_found"],
            )
        assert r.status_code == 400
        assert r.json()["code"] == "SEL_001"

    def test_an_unknown_value_is_a_client_error(self) -> None:
        _evidence_version("FBL3N_1885")
        with _analyst() as c:
            r = _execute(c, "FBL3N@1885", attachments=["with"])
        assert r.status_code == 400
        assert r.json()["code"] == "SEL_001"
        assert r.json()["retryable"] is False


YEAR_2023 = {"mode": "A", "start_date": "2023-01-01", "end_date": "2023-12-31"}


def _documents_in(version: str, start: str, end: str,
                  document_type: str | None = None) -> dict[str, int]:
    """Documents per API state with a line item in the window - measured
    from `line_item` by hand, never through the builder under test."""
    extra = "AND li.document_type = %(t)s " if document_type else ""
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT s.attachment_state, count(*) FROM "
            "financial_accounting.document_attachment_state s "
            "WHERE s.line_item_version_id = %(v)s AND EXISTS ("
            " SELECT 1 FROM financial_accounting.line_item li"
            " WHERE li.dataset_version_id = %(v)s"
            " AND li.company_code = s.company_code"
            " AND li.accounting_document_number = s.accounting_document_number"
            " AND li.fiscal_year = s.fiscal_year"
            " AND li.posting_date BETWEEN %(a)s AND %(b)s " + extra + ") "
            "GROUP BY 1",
            {"v": version, "a": start, "b": end, "t": document_type},
        )
        got = dict(cur.fetchall())
    return {api: int(got.get(state, 0)) for api, state in STATES.items()}


class TestTheCountsFollowTheSelection:
    """Owner, 2026-12-07: *"particular period data filter that time count
    not change still old count show"*. Measured before the fix on
    production: FBL1N@1885 over 2019 offered "With attachment 286" while
    all 286 documents were posted 2022-2024, and the grid came back empty.
    """

    def test_a_narrower_period_counts_only_its_own_documents(self) -> None:
        version = _evidence_version("FBL3N_1885")
        want = _documents_in(version, "2023-01-01", "2023-12-31")
        whole = _documents_in(version, FULL["start_date"], FULL["end_date"])
        # The precondition that makes this test mean anything: the year
        # holds FEWER documents than the dataset in some state.
        assert want != whole
        with _analyst() as c:
            summary = _execute(c, "FBL3N@1885", page_size=1, **YEAR_2023
                               ).json()["meta"]["attachments"]
        assert summary["counted_over"] == "selection"
        assert summary["documents"] == want
        assert summary["dataset_documents"] == sum(whole.values())
        # Every state the dataset carries is still listed, at 0 if absent,
        # so the evidence list does not change shape with the dates.
        assert {e["state"] for e in summary["evidence"]} >= {
            api for api, n in whole.items() if n
        }

    def test_the_count_beside_a_choice_is_what_choosing_it_returns(self) -> None:
        """Every page of the chosen set, read through the real cursor."""
        _evidence_version("FBL3N_1885")
        with _analyst() as c:
            summary = _execute(c, "FBL3N@1885", page_size=1, **YEAR_2023
                               ).json()["meta"]["attachments"]
            for api in ("available", "not_delivered"):
                docs: set[tuple[str, int]] = set()
                cursor = None
                while True:
                    body = _execute(c, "FBL3N@1885", page_size=1000,
                                    attachments=[api], cursor=cursor,
                                    **YEAR_2023).json()
                    for r in body["data"]:
                        docs.add((r.get("accounting_document_number")
                                  or r["document_number"], r["fiscal_year"]))
                    cursor = body["meta"]["pagination"]["next_cursor"]
                    if cursor is None:
                        break
                assert len(docs) == summary["documents"][api], api

    def test_the_attachment_choice_does_not_change_its_own_counts(self) -> None:
        _evidence_version("FBL3N_1885")
        with _analyst() as c:
            plain = _execute(c, "FBL3N@1885", page_size=1, **YEAR_2023
                             ).json()["meta"]["attachments"]["documents"]
            chosen = _execute(c, "FBL3N@1885", page_size=1,
                              attachments=["none_found"], **YEAR_2023
                              ).json()["meta"]["attachments"]["documents"]
        # "With" must still say what choosing it would give, not 0
        # because "Without" is in force.
        assert chosen == plain

    def test_column_filters_narrow_the_counts(self) -> None:
        version = _evidence_version("FBL3N_1885")
        want = _documents_in(version, "2023-01-01", "2023-12-31", "WA")
        assert sum(want.values()) < sum(
            _documents_in(version, "2023-01-01", "2023-12-31").values()
        )
        with _analyst() as c:
            r = _execute(c, "FBL3N@1885", page_size=1, **YEAR_2023, filters=[
                {"field": "document_type", "operator": "eq", "value": "WA"}
            ])
        assert r.status_code == 200, r.text
        assert r.json()["meta"]["attachments"]["documents"] == want


class TestTheEvidenceTablesAreProtected:
    """Row security in BOTH directions, no write path for runtime roles,
    and the 0030 fence - each on a separate connection."""

    def _as_app(self, cur, companies: str) -> None:
        cur.execute("SET LOCAL ROLE sap_app")
        cur.execute(
            "SELECT set_config('app.company_codes', %s, true), "
            "set_config('app.source_systems', 'SAP-ECC', true)",
            (companies,),
        )

    def test_rls_hides_1885_evidence_from_a_6400_scope(self) -> None:
        version = _evidence_version("FBL3N_1885")
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM financial_accounting.document_attachment_state "
                "WHERE line_item_version_id = %s", (version,),
            )
            everything = cur.fetchone()[0]
            self._as_app(cur, "6400")
            cur.execute("SELECT count(*) FROM financial_accounting.document_attachment_state")
            assert cur.fetchone()[0] == 0
            cur.execute("SELECT count(*) FROM financial_accounting.document_attachment")
            assert cur.fetchone()[0] == 0
            conn.rollback()
            self._as_app(cur, "1885")
            cur.execute(
                "SELECT count(*) FROM financial_accounting.document_attachment_state "
                "WHERE line_item_version_id = %s", (version,),
            )
            assert cur.fetchone()[0] == everything > 0

    @pytest.mark.parametrize("role,statement", [
        ("sap_app", "UPDATE financial_accounting.document_attachment_state SET attachment_count = 0"),
        ("sap_app", "DELETE FROM financial_accounting.document_attachment"),
        ("sap_worker", "DELETE FROM financial_accounting.document_attachment_state"),
        ("sap_worker", "UPDATE financial_accounting.document_attachment SET sap_message = 'x'"),
    ])
    def test_no_runtime_role_can_change_evidence(self, role, statement) -> None:
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(f"SET LOCAL ROLE {role}")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute(statement)

    def test_an_undeclared_write_is_refused_by_the_fence(self) -> None:
        _evidence_version("FBL3N_1885")
        with (
            psycopg.connect(DSN) as conn,
            conn.cursor() as cur,
            pytest.raises(psycopg.errors.RestrictViolation),
        ):
            cur.execute(
                "INSERT INTO financial_accounting.document_attachment_state (t_code, "
                "source_system, company_code, accounting_document_number, "
                "fiscal_year, line_item_version_id, attachment_state, "
                "evidence_basis, evidence_scope, attachment_count, "
                "import_run_id, source_file_id, evidence_version) "
                "SELECT t_code, source_system, company_code, '9999999999', "
                "fiscal_year, line_item_version_id, 'NONE_FOUND', "
                "evidence_basis, evidence_scope, 0, import_run_id, "
                "source_file_id, evidence_version "
                "FROM financial_accounting.document_attachment_state LIMIT 1"
            )


class TestTheTotalsBasisIsNamed:
    def test_the_basis_names_the_summed_amount_and_a_filterable_currency(self) -> None:
        """R-68: the cards must say WHICH amount they total, and isolating a
        currency must be the ordinary column filter."""
        _evidence_version("FBL3N_1885")
        with _analyst() as c:
            body = _execute(c, "FBL3N@1885", page_size=1).json()
            basis = body["meta"]["totals_basis"]
            assert basis == {
                "amount_field": "amount_company_currency",
                "amount_label": "Amount in Company Currency",
                "currency_field": "company_currency_code",
                "currency_label": "Company Currency",
            }
            # Isolating the one currency through that field agrees with the
            # unfiltered totals, to the row and the cent.
            whole = body["meta"]["totals"]
            only = _execute(c, "FBL3N@1885", page_size=1, filters=[{
                "field": basis["currency_field"], "operator": "eq",
                "value": whole[0]["currency"],
            }]).json()["meta"]["totals"]
        assert only == [whole[0]]


class TestTheFilteredPlanDoesNotLeak:
    def test_the_hash_join_setting_ends_with_the_request(self) -> None:
        """`_plan_for_attachment_filter` is transaction-local. A pooled
        connection that kept `enable_nestloop = off` would change the plans
        of every later request it served."""
        import psycopg_pool
        from fastapi.testclient import TestClient

        from app.api.main import create_app
        from app.auth.store import DEV_PASSWORD
        from app.core.settings import load_settings
        from app.db.session import reset_pooled_connection
        from tests.integration.runtime_dsn import runtime_dsn

        _evidence_version("FBL3N_1885")
        pool = psycopg_pool.ConnectionPool(
            conninfo=runtime_dsn(), min_size=1, max_size=1, open=True,
            reset=reset_pooled_connection,
        )
        try:
            with TestClient(create_app(load_settings({"APP_ENV": "local"}), pool=pool)) as c:
                c.post("/api/v1/auth/login",
                       json={"username": "archive_analyst", "password": DEV_PASSWORD})
                r = _execute(c, "FBL3N@1885", attachments=["none_found"], page_size=1)
                assert r.status_code == 200, r.text
            # max_size=1: this IS the connection that served the request.
            with pool.connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT current_setting('enable_nestloop')")
                assert cur.fetchone()[0] == "on"
        finally:
            pool.close()


def _document(c, key: str, company: str, number: str, year: int):
    return c.get(
        f"/api/v1/reports/{key}/document",
        params={"company_code": company, "document_number": number, "fiscal_year": year},
    )


class TestTheDocumentDetail:
    def _one(self, state: str) -> tuple[str, int]:
        version = _evidence_version("FBL3N_1885")
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT accounting_document_number, fiscal_year FROM "
                "financial_accounting.document_attachment_state WHERE line_item_version_id = %s "
                "AND attachment_state = %s ORDER BY 1, 2 LIMIT 1",
                (version, state),
            )
            number, year = cur.fetchone()
        return number, int(year)

    def test_provenance_is_read_from_the_published_version(self) -> None:
        version, _n, _t = _published_real("FBL3N_1885")
        number, year = self._one("NOT_DELIVERED")
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT li.import_run_id, count(*), c.relative_path, c.content_sha256 "
                "FROM financial_accounting.line_item li JOIN sap_config.import_run_claim c "
                "USING (import_run_id) WHERE li.dataset_version_id = %s "
                "AND li.company_code = '1885' AND li.accounting_document_number = %s "
                "AND li.fiscal_year = %s GROUP BY 1, 3, 4",
                (version, number, year),
            )
            run, lines, path, sha = cur.fetchone()
        with _analyst() as c:
            r = _document(c, "FBL3N@1885", "1885", number, year)
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        assert data["document"]["line_items"] == lines
        assert data["provenance"]["dataset_version_id"] == version
        [source] = data["provenance"]["sources"]
        assert (source["import_run_id"], source["relative_path"],
                source["content_sha256"]) == (run, path, sha)

    def test_not_delivered_is_reported_as_such_with_its_files(self) -> None:
        number, year = self._one("NOT_DELIVERED")
        with _analyst() as c:
            att = _document(c, "FBL3N@1885", "1885", number, year).json()["data"]["attachments"]
        assert att["recorded"] is True
        assert att["state"] == "not_delivered"
        assert att["files"]
        assert {f["availability"] for f in att["files"]} == {"NOT_DELIVERED"}
        assert all(f["size_bytes"] is None for f in att["files"])

    def test_unknown_has_no_count_never_zero(self) -> None:
        number, year = self._one("UNKNOWN")
        with _analyst() as c:
            att = _document(c, "FBL3N@1885", "1885", number, year).json()["data"]["attachments"]
        assert (att["state"], att["count"]) == ("unknown", None)

    def test_a_dataset_without_evidence_says_so(self) -> None:
        """Keyed on the SYNTHETIC dataset id, which is what the fixture
        publishes under.

        The guard read `dataset_id = 'FBL1N_6400'` - the REAL dataset's
        id - because the fixture used to publish under it. Once the
        fixture got its own identity, that guard found nothing and the
        test SKIPPED: a skip in place of a pass measures nothing, and it
        was reported as *"FBL1N fixture version not published"* while
        the fixture version was published all along, under its own id.
        """
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT dv.dataset_version_id FROM sap_config.dataset_version dv "
                "WHERE dv.dataset_id = %s AND dv.state = 'PUBLISHED'",
                (SYNTHETIC_DATASET_ID,),
            )
            if cur.fetchone() is None:
                pytest.fail(
                    f"no published version for {SYNTHETIC_DATASET_ID}; run "
                    "scripts/provision_demonstration.py. This used to "
                    "skip, which hid the real-vs-synthetic id mix-up."
                )
            cur.execute(
                "SELECT accounting_document_number, fiscal_year FROM "
                "sap_synthetic.fbl1n_line_item_synthetic ORDER BY 1 LIMIT 1"
            )
            number, year = cur.fetchone()
        with _analyst() as c:
            r = _document(
                c, "FBL1N@6400-SYNTHETIC", "6400", number, int(year)
            )
        assert r.status_code == 200, r.text
        att = r.json()["data"]["attachments"]
        assert att["recorded"] is False
        assert "not delivered" in att["note"]
        assert "state" not in att

    @pytest.mark.parametrize("company,number,status,code", [
        ("6400", "5100002540", 404, "GEN_001"),   # another company's document
        ("1885", "9999999999", 404, "GEN_001"),   # absent
        ("1885", "x';--", 400, "SEL_001"),        # malformed, a correctable error
    ])
    def test_refusals(self, company, number, status, code) -> None:
        _evidence_version("FBL3N_1885")
        with _analyst() as c:
            r = _document(c, "FBL3N@1885", company, number, 2022)
        assert (r.status_code, r.json()["code"]) == (status, code)
        # Never an invitation to retry a request that cannot succeed.
        assert r.json().get("retryable") is not True

    def test_a_user_without_the_pair_is_refused_before_any_read(self) -> None:
        """archive_viewer holds 6400/FBL1N only: 1885/FBL3N was never granted."""
        number, year = self._one("NOT_DELIVERED")
        from tests.integration.test_retrieval_api_db import _login

        with _analyst() as c:
            _login(c, "archive_viewer")
            r = _document(c, "FBL3N@1885", "1885", number, year)
        assert r.status_code == 403
        assert "data" not in r.json()
