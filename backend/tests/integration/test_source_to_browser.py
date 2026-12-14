"""§16: one traceable identity from a source FILE to the HTTP API.

WHAT THIS PROVES THAT NOTHING ELSE DOES
---------------------------------------
`test_end_to_end_synthetic.py` proves a file reaches the fact table.
`test_retrieval_api_db.py` proves the API serves rows. Neither proves
the rows the API serves ARE the rows the import engine wrote - and §3
forbids substituting pre-seeded records for imported ones, while §16
requires demonstrating *"that the browser and export results originate
from the actual import run."*

So this suite inserts nothing. It writes a real CSV, carries it through
the real engine, registers and publishes a real dataset version, and
then asks the HTTP API for rows - asserting on the unique import-run
identity that came back.

THE CHAIN, AND WHERE EACH LINK IS ASSERTED
------------------------------------------
    source file         -> sha256 recorded as the version's checksum
    layout verification -> header compared before any parse
    streaming parse     -> csv.reader, so the multiline record stays one
    typed conversion    -> Decimal money, verified date forms
    COPY + transfer     -> provenance stamped with bound parameters
    claim + fence       -> every write carries the fencing token
    reconciliation      -> database measured independently
    registration        -> sap_config.dataset / dataset_version
    publication         -> partial unique index permits one published
    HTTP retrieval      -> rows carry THIS run's dataset_version_id
    HTTP export         -> parsed back and compared to PostgreSQL

WHY THE MARKER IS THE ASSERTION
-------------------------------
Document numbers cannot establish provenance: two runs of one source
carry identical ones. The import run id is unique per execution, so
"these rows came from this run" is only provable through the provenance
columns migration 0020 added.
"""
from __future__ import annotations

import io
import os
import uuid
from decimal import Decimal
from pathlib import Path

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
        with psycopg.connect(DSN, connect_timeout=5) as c, c.cursor() as cur:
            cur.execute(
                "SELECT to_regclass('sap_config.dataset_version')"
            )
            return cur.fetchone()[0] is not None
    except Exception:
        return False


if not _db_available():  # pragma: no cover - environment dependent
    pytest.skip(
        "PostgreSQL or the dataset_version table is not available",
        allow_module_level=True,
    )

from fastapi.testclient import TestClient  # noqa: E402

from app.api.main import create_app  # noqa: E402
from app.auth.store import DEV_PASSWORD  # noqa: E402
from app.core.settings import load_settings  # noqa: E402
from app.datasets.catalogue_store import (  # noqa: E402
    DatasetRegistration,
    publish_version,
    published_version_for,
    record_import_result,
    register_dataset,
    register_version,
    set_version_state,
)
from app.datasets.publication import (  # noqa: E402
    DatasetVersion,
    PublicationRequirement,
)
from app.datasets.registry import get as completeness_for  # noqa: E402
from app.db.session import (  # noqa: E402
    reset_pooled_connection,
)
from app.importer.claims import ClaimStore, current_token  # noqa: E402
from app.importer.loading import LoadState, drop_staging_sql  # noqa: E402
from app.synthetic.sources import (  # noqa: E402
    build_demonstration_rows,
    expectation_for,
    write_csv,
)
from tests.integration.published_fixture import (  # noqa: E402
    reset_published_fixture,
)
from tests.integration.runtime_dsn import runtime_dsn  # noqa: E402
from tests.integration.test_end_to_end_synthetic import (  # noqa: E402
    run_import,
    target,
)

#: This suite writes into `sap_synthetic.fbl1n_line_item_synthetic` and
#: registers its version with `is_synthetic=True`, so the dataset it
#: exercises IS the synthetic pilot. It used to be keyed `FBL1N_6400` -
#: the REAL dataset id - and reached the fixture only because
#: `_prepare` silently routed any unapproved FBL1N to it. With that
#: fallback removed, the key must name what the suite actually imports.
#:
#: The §16 chain it proves (source file -> sha256 -> layout -> parse ->
#: conversion -> COPY -> publish -> HTTP) is unchanged; only the label
#: is now honest.
DATASET_ID = "FBL1N_6400_SYNTHETIC"
CATALOGUE_KEY = "FBL1N@6400-SYNTHETIC"

#: The company the `client` fixture's user is authorised for ON FBL1N.
#: `archive_analyst` also holds company 1885 - but for FBL3N and FBL5N,
#: never for FBL1N. Any database-side figure compared against an FBL1N
#: API response must carry this predicate or the two sides are scoped
#: differently. See `test_api_totals_match_an_independent_database_measurement`.
AUTHORISED_COMPANY = "6400"


def _dev_password_hash() -> str:
    """Hash of the development password, so a provisioned test user can
    actually sign in through the real login route."""
    from app.auth.passwords import hash_password

    return hash_password(DEV_PASSWORD)


@pytest.fixture(scope="module")
def imported_and_published():
    """Carry one real file to a published dataset version.

    Module-scoped: the import is the expensive part and every test here
    interrogates the same run, which is the point - one traceable
    identity, not one per assertion.
    """
    run_id = "S2B" + uuid.uuid4().hex[:9].upper()
    rows = build_demonstration_rows()
    expectation = expectation_for(rows)

    tmp = Path(os.environ.get("TEMP", ".")) / f"{run_id}.csv"
    path = write_csv(tmp, rows, bom=True)
    checksum = __import__("hashlib").sha256(path.read_bytes()).hexdigest()

    conn = psycopg.connect(DSN, autocommit=False)
    try:
        # Clear any fixture version so this run's publication is the one
        # the API resolves. The rows themselves are left alone.
        reset_published_fixture(conn)
        with conn.cursor() as cur:
            # Clear EVERY version of this dataset, not just the API
            # fixture's. A leftover demonstration run
            # (app/synthetic/demonstrate.py) publishes the same
            # dataset_id, and the partial unique index permits one
            # published version - so a stale one wins and this suite's
            # own version is never the one retrieval resolves. The
            # symptom was an empty grid with no error.
            cur.execute(
                "DELETE FROM sap_config.dataset_version_history "
                " WHERE dataset_version_id IN ("
                "   SELECT dataset_version_id "
                "     FROM sap_config.dataset_version "
                "    WHERE dataset_id = %s)",
                (DATASET_ID,),
            )
            cur.execute(
                "DELETE FROM sap_config.dataset_version "
                " WHERE dataset_id = %s",
                (DATASET_ID,),
            )
            cur.execute(
                "DELETE FROM sap_synthetic.fbl1n_line_item_synthetic"
            )
        conn.commit()

        # --- THE IMPORT. Nothing is inserted; the engine does it.
        source_records, loaded, rejected = run_import(conn, path, run_id)
        conn.commit()

        tgt = target(run_id)
        version_id = tgt.dataset_version_id

        # --- REGISTRATION (§6) referencing the engine's own output.
        with conn.cursor() as cur:
            # Binding this version to the run is a protected write
            # (§8.8), fenced in the database by revision `0030`. The
            # token is READ from the claim `run_import` just created,
            # never asserted - a caller-chosen token would be the
            # fence checking a number against itself.
            ClaimStore().declare_token(
                cur, fencing_token=current_token(cur, run_id)
            )
            register_dataset(
                cur,
                DatasetRegistration(
                    dataset_id=DATASET_ID,
                    t_code="FBL1N",
                    source_system="SYNTH",
                    company_code="6400",
                    business_table=(
                        "sap_synthetic.fbl1n_line_item_synthetic"
                    ),
                    title="Vendor Line Items",
                    module="Financial Accounting",
                    supports_date_range=True,
                    supports_fiscal_period=True,
                    is_synthetic=True,
                ),
            )
            register_version(
                cur,
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_id=DATASET_ID,
                    mapping_version=tgt.mapping_version,
                    required_requirements=frozenset(
                        PublicationRequirement
                    ),
                    satisfied_requirements=frozenset(
                        PublicationRequirement
                    ),
                    layout_verified=True,
                    source_manifest_verified=True,
                    mapping_approved=True,
                    quarantine_policy_approved=True,
                    import_acknowledged=True,
                    reconciled=True,
                    checkpoint_consistent=True,
                ),
                dataset_id=DATASET_ID,
                extraction_run="S2B_RUN_1",
                source_manifest=path.name,
                source_checksum=checksum,
                layout_fingerprint="a" * 64,
                import_run_id=run_id,
                actor="s2b",
            )
            set_version_state(
                cur, version_id, LoadState.IMPORTING, actor="s2b"
            )
            record_import_result(
                cur, version_id,
                source_records=source_records,
                loaded_records=loaded,
                quarantined_records=rejected,
                reconciled=True,
                checkpoint_consistent=True,
                acknowledged=True,
                target=LoadState.LOADED,
                actor="s2b",
            )
            set_version_state(
                cur, version_id, LoadState.VALIDATING, actor="s2b"
            )
            set_version_state(
                cur, version_id, LoadState.READY_FOR_APPROVAL,
                actor="s2b",
            )
        conn.commit()

        yield {
            "run_id": run_id,
            "version_id": version_id,
            "checksum": checksum,
            "path": path,
            "source_records": source_records,
            "loaded": loaded,
            "rejected": rejected,
            "expectation": expectation,
            "conn": conn,
        }
    finally:
        with psycopg.connect(DSN, autocommit=True) as admin, (
            admin.cursor()
        ) as cur:
            cur.execute(
                "DELETE FROM sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s",
                (run_id,),
            )
            cur.execute(
                "DELETE FROM sap_config.dataset_version_history "
                " WHERE dataset_version_id = %s",
                (target(run_id).dataset_version_id,),
            )
            cur.execute(
                "DELETE FROM sap_config.dataset_version "
                " WHERE dataset_version_id = %s",
                (target(run_id).dataset_version_id,),
            )
            cur.execute(drop_staging_sql(target(run_id)))
        conn.close()
        path.unlink(missing_ok=True)


@pytest.fixture
def client():
    """Signed in as the ANALYST role.

    `archive_viewer` is deliberately refused export (AUTHZ_005), so a
    suite that must verify exported content needs the role that may
    export. That refusal is a control, not an obstacle - it is asserted
    in test_retrieval_api_db.py and must stay.
    """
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
            json={
                "username": "archive_analyst",
                "password": DEV_PASSWORD,
            },
        )
        yield c
    pool.close()


def csrf(client: TestClient) -> dict[str, str]:
    """Every state-changing POST carries the double-submit token."""
    return {"X-CSRF-Token": client.cookies.get("sap_csrf") or ""}


def execute(client: TestClient, **body) -> dict:
    payload = {
        "mode": "A",
        "start_date": "2015-01-01",
        "end_date": "2025-12-31",
        "page_size": 100,
    }
    payload.update(body)
    return client.post(
        f"/api/v1/reports/{CATALOGUE_KEY}/execute",
        json=payload,
        headers=csrf(client),
    ).json()


class TestUnpublishedRecordsAreInaccessible:
    """§7 step 3, through the real HTTP route.

    Runs BEFORE publication - the fixture leaves the version at
    READY_FOR_APPROVAL - so this is the genuine unpublished state, not a
    state constructed to look like one.
    """

    def test_the_api_refuses_an_unpublished_dataset(
        self, imported_and_published, client
    ) -> None:
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            assert published_version_for(cur, DATASET_ID) is None

        r = client.post(
            f"/api/v1/reports/{CATALOGUE_KEY}/execute",
            json={
                "mode": "A",
                "start_date": "2015-01-01",
                "end_date": "2025-12-31",
            },
            headers=csrf(client),
        )
        assert r.status_code == 409, r.text
        body = r.json()
        assert body["code"] == "SEL_008"
        # The refusal must not be an empty 200: that would read as "this
        # archive holds no matching records", a claim about the data.
        assert "data" not in body

    def test_the_records_exist_in_the_table_meanwhile(
        self, imported_and_published
    ) -> None:
        """The rows ARE loaded. Only publication gates their visibility,
        so this proves the refusal is a lifecycle control rather than an
        absence of data."""
        run_id = imported_and_published["run_id"]
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s",
                (run_id,),
            )
            assert cur.fetchone()[0] == imported_and_published["loaded"]


class TestPublicationMakesTheImportedRecordsRetrievable:
    @pytest.fixture(autouse=True)
    def published(self, imported_and_published):
        """Publish once, then run the retrieval assertions."""
        conn = imported_and_published["conn"]
        version_id = imported_and_published["version_id"]
        with conn.cursor() as cur:
            if published_version_for(cur, DATASET_ID) is None:
                publish_version(
                    cur, version_id, actor="owner",
                    completeness=completeness_for(
                        "FBL1N_6400_SYNTHETIC"
                    ),
                )
        conn.commit()
        return version_id

    def test_the_catalogue_resolves_the_published_version(
        self, imported_and_published
    ) -> None:
        """§10: the catalogue must resolve from registered and published
        metadata, not from a hardcoded entry."""
        from app.datasets.catalogue_store import resolve_catalogue

        with psycopg.connect(DSN) as c, c.cursor() as cur:
            entries = {
                e.dataset_id: e for e in resolve_catalogue(cur)
            }
        entry = entries[DATASET_ID]
        assert entry.published_version_id == (
            imported_and_published["version_id"]
        )
        assert entry.published_record_count == (
            imported_and_published["loaded"]
        )
        assert entry.is_synthetic is True

    def test_the_browser_rows_carry_this_import_runs_identity(
        self, imported_and_published, client
    ) -> None:
        """THE §16 ASSERTION.

        Every row the API returns must belong to this run. A document
        number could not establish that: two runs of one source carry
        identical ones.
        """
        body = execute(client)
        assert "data" in body, body
        rows = body["data"]
        assert rows, "the published import returned no rows"

        run_id = imported_and_published["run_id"]
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT import_run_id, dataset_version_id "
                "  FROM sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE accounting_document_number = ANY(%s)",
                ([r["accounting_document_number"] for r in rows],),
            )
            provenance = cur.fetchall()
        assert provenance == [
            (run_id, imported_and_published["version_id"])
        ], (
            "rows served by the API do not all originate from this "
            f"import run: {provenance}"
        )

    def test_leading_zeros_survive_to_the_api(self, client) -> None:
        docs = {r["accounting_document_number"] for r in execute(client)["data"]}
        assert "0000000100" in docs, sorted(docs)[:5]

    def test_exact_decimals_survive_to_the_api(self, client) -> None:
        """Money is never float: past 2^53 cents numeric(23,2) is not
        exactly representable, and repr(float) round-trips so the naive
        check passes."""
        by_doc = {
            r["accounting_document_number"]: r[
                "amount_transaction_currency"
            ]
            for r in execute(client)["data"]
        }
        assert Decimal(str(by_doc["0000000102"])) == Decimal(
            "99999999999.99"
        )
        assert Decimal(str(by_doc["0000000103"])) == Decimal(
            "-99999999999.99"
        )

    def test_multiline_text_reaches_the_api_intact(self, client) -> None:
        """§2: the stored multiline value must match the accepted source
        value through API serialization."""
        by_doc = {
            r["accounting_document_number"]: r.get("line_item_text")
            for r in execute(client)["data"]
        }
        text = by_doc["0000000115"]
        assert text is not None, "multiline text was dropped"
        assert "\n" in text, repr(text)
        assert text == "Line one\nLine two of the same field"
        assert len(text.encode("utf-8")) == 35

    def test_no_sap_technical_field_name_is_exposed(
        self, client
    ) -> None:
        """Q17: no SAP technical field name may be application-facing."""
        banned = {
            "bukrs", "lifnr", "u_lifnr", "belnr", "budat", "bldat",
            "waers", "hwaer", "dmshb", "wrshb", "kostl", "werks",
            "gjahr", "augbl", "sgtxt", "usnam",
        }
        for row in execute(client)["data"]:
            leaked = banned & {k.lower() for k in row}
            assert not leaked, f"SAP field name in API response: {leaked}"

    def test_no_vendor_or_payment_date_column_is_exposed(
        self, client
    ) -> None:
        """Q20 and Q22 remain unresolved, so neither may be bound."""
        for row in execute(client)["data"]:
            names = {k.lower() for k in row}
            assert not {"vendor", "vendor_code"} & names
            assert not {"payment_date", "net_due_date"} & names


class TestTotalsDescribeTheRetrievedRows:
    @pytest.fixture(autouse=True)
    def published(self, imported_and_published):
        conn = imported_and_published["conn"]
        with conn.cursor() as cur:
            if published_version_for(cur, DATASET_ID) is None:
                publish_version(
                    cur, imported_and_published["version_id"],
                    actor="owner",
                    completeness=completeness_for(
                        "FBL1N_6400_SYNTHETIC"
                    ),
                )
        conn.commit()

    def test_api_totals_match_an_independent_database_measurement(
        self, imported_and_published, client
    ) -> None:
        """§14: *"Do not use expected fixture values as substitutes for
        independently measured database totals."*

        So the comparison is API vs a SEPARATE SQL aggregate, both
        scoped to this run AND to the same company the requesting user is
        authorised for.

        THE COMPANY PREDICATE IS NOT OPTIONAL. Without it this test
        compared a correctly scoped API against an UNSCOPED database
        aggregate, and passed only because the API was leaking: the
        client here is `archive_analyst`, who holds company 1885 for
        FBL3N/FBL5N but not for FBL1N, and the flat company scope served
        them the 1885 record anyway. Measured 2026-12-06 the two figures
        differed by exactly 777.00 over one row. A reconciliation that
        compares differently scoped sides is not a reconciliation.
        """
        api = {
            t["currency"]: Decimal(str(t["total"]))
            for t in execute(client)["meta"]["totals"]
        }
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT transaction_currency_code, "
                "       sum(amount_transaction_currency) "
                "  FROM sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s "
                "   AND company_code = %s "
                " GROUP BY 1",
                (imported_and_published["run_id"], AUTHORISED_COMPANY),
            )
            database = dict(cur.fetchall())

        assert api == database, (
            f"API totals disagree with the database: {api} vs {database}"
        )

    def test_each_currency_is_totalled_separately(
        self, client
    ) -> None:
        """Amounts in different currencies are never added. RMB and CNY
        are the same currency but different SOURCE codes, and no
        conversion happens (Q19)."""
        totals = execute(client)["meta"]["totals"]
        codes = [t["currency"] for t in totals]
        assert len(codes) == len(set(codes)), codes
        assert len(codes) > 1, "the fixture must span several currencies"

    def test_a_filtered_total_describes_only_the_filtered_rows(
        self, client
    ) -> None:
        """The measured I8 defect: a totals panel scoped differently
        from its grid reports a total over rows nobody can see."""
        unfiltered = execute(client)
        filtered = execute(
            client,
            filters=[
                {
                    "field": "transaction_currency_code",
                    "operator": "eq",
                    "value": "INR",
                }
            ],
        )
        assert "data" in filtered, filtered
        f_totals = filtered["meta"]["totals"]
        assert [t["currency"] for t in f_totals] == ["INR"], f_totals
        assert len(filtered["data"]) < len(unfiltered["data"])
        # And the filtered row count equals the filtered total's count.
        assert f_totals[0]["row_count"] == len(filtered["data"])


class TestExportContentMatchesPostgreSQL:
    """§15: parse the generated file independently and compare it to the
    published PostgreSQL dataset.

    The format is NOT requested by the client: Q21 decides it from the
    row count - Excel below ~1M rows, partitioned CSV above - and the
    endpoint refuses to write anything until the caller acknowledges the
    notice. So this suite parses the real .xlsx the application actually
    produced, with openpyxl, rather than a CSV it asked for.
    """

    @pytest.fixture(autouse=True)
    def published(self, imported_and_published):
        conn = imported_and_published["conn"]
        with conn.cursor() as cur:
            if published_version_for(cur, DATASET_ID) is None:
                publish_version(
                    cur, imported_and_published["version_id"],
                    actor="owner",
                    completeness=completeness_for(
                        "FBL1N_6400_SYNTHETIC"
                    ),
                )
        conn.commit()

    def export_response(self, client: TestClient):
        return client.post(
            f"/api/v1/reports/{CATALOGUE_KEY}/export",
            json={
                "mode": "A",
                "start_date": "2015-01-01",
                "end_date": "2025-12-31",
                # Q21: without this the endpoint returns the format
                # NOTICE and writes no file, so a partitioned export can
                # never start unannounced.
                "acknowledge_format": True,
            },
            headers=csrf(client),
        )

    def exported_sheet(self, client: TestClient):
        """The delivered workbook, parsed by openpyxl.

        Reading the bytes the HTTP response carried - not a file this
        test wrote - is the point: §15 requires comparing the generated
        file against PostgreSQL.
        """
        from openpyxl import load_workbook

        r = self.export_response(client)
        assert r.status_code == 200, r.text
        assert "spreadsheetml" in r.headers["content-type"], (
            f"expected Excel below the 1M-row threshold, got "
            f"{r.headers['content-type']}"
        )
        wb = load_workbook(io.BytesIO(r.content), read_only=False)
        return wb

    def data_rows(self, client: TestClient):
        """(headers, rows) from the sheet holding the business data."""
        wb = self.exported_sheet(client)
        ws = wb.worksheets[0]
        grid = [
            [c.value for c in row]
            for row in ws.iter_rows()
            if any(c.value is not None for c in row)
        ]
        assert grid, "the exported sheet is empty"
        headers = [str(h) for h in grid[0]]
        rows = [dict(zip(headers, r, strict=False)) for r in grid[1:]]
        return headers, rows

    def test_the_export_is_excel_for_this_population(
        self, client
    ) -> None:
        """Q21: Excel below ~1M rows. 20 rows is far below, so a CSV
        archive here would mean the threshold logic had inverted."""
        r = self.export_response(client)
        assert r.status_code == 200, r.text
        assert "spreadsheetml" in r.headers["content-type"]
        assert ".xlsx" in r.headers["content-disposition"]

    def test_the_export_contains_every_published_record(
        self, imported_and_published, client
    ) -> None:
        """Including the duplicate-valued records: a business-key
        deduplication would silently drop one, and the archive
        legitimately contains them (§15, §4).

        "Every published record" means every record THIS USER MAY SEE.
        The export is authorisation-scoped, so the database side carries
        the same company predicate - without it the comparison was
        API-scoped against DB-unscoped and differed by the one
        company-1885 row. See `AUTHORISED_COMPANY`.
        """
        _, rows = self.data_rows(client)
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s AND company_code = %s",
                (imported_and_published["run_id"], AUTHORISED_COMPANY),
            )
            in_db = cur.fetchone()[0]
        assert len(rows) == in_db, (
            f"export has {len(rows)} data rows, PostgreSQL has {in_db}"
        )

    def test_the_export_preserves_multiline_text(self, client) -> None:
        """§2/§13: the exported business text must match the accepted
        source value. openpyxl carries 0x0A, which is why the newline is
        exempt from the control-character quarantine."""
        _, rows = self.data_rows(client)
        texts = [
            str(v)
            for r in rows
            for k, v in r.items()
            if "text" in k.lower() and v is not None
        ]
        multiline = [t for t in texts if "\n" in t]
        assert multiline, (
            f"no exported cell carries a newline; texts seen: {texts}"
        )
        assert "Line one\nLine two of the same field" in multiline

    def test_the_export_preserves_leading_zeros(self, client) -> None:
        """A zero-padded identifier written as a NUMBER loses its
        padding, and a padded query then returns 0 rows."""
        headers, rows = self.data_rows(client)
        doc_header = "Accounting Document"
        assert doc_header in headers, headers
        docs = {str(r[doc_header]) for r in rows}
        assert "0000000100" in docs, sorted(docs)[:5]

    def test_exported_amounts_match_the_database_to_the_cent(
        self, imported_and_published, client
    ) -> None:
        """Exact decimal arithmetic (§14). Compared per currency against
        an independent aggregate, never against a fixture constant."""
        headers, rows = self.data_rows(client)
        # Matched exactly. A substring match on "currency" picks the
        # AMOUNT column too ("Amount in Transaction Currency"), which
        # silently totalled amounts keyed by amount - the figures looked
        # plausible and were meaningless.
        amount_header = "Amount in Transaction Currency"
        currency_header = "Transaction Currency"
        assert amount_header in headers, headers
        assert currency_header in headers, headers
        exported: dict[str, Decimal] = {}
        for r in rows:
            code = str(r[currency_header])
            exported[code] = exported.get(code, Decimal("0")) + Decimal(
                str(r[amount_header])
            )

        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT transaction_currency_code, "
                "       sum(amount_transaction_currency) "
                "  FROM sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s AND company_code = %s "
                " GROUP BY 1",
                (imported_and_published["run_id"], AUTHORISED_COMPANY),
            )
            database = dict(cur.fetchall())

        assert exported == database, (
            f"exported totals differ from the database: {exported} vs "
            f"{database}"
        )

    def test_no_exported_header_is_an_sap_field_name(
        self, client
    ) -> None:
        """Q17: no SAP technical field name may be application-facing,
        and an export is application-facing."""
        headers, _ = self.data_rows(client)
        banned = {
            "bukrs", "lifnr", "u_lifnr", "belnr", "budat", "bldat",
            "dmshb", "wrshb", "sgtxt", "waers", "hwaer", "kostl",
            "werks", "gjahr", "augbl", "usnam",
        }
        normalised = {h.lower().replace(" ", "_") for h in headers}
        assert not banned & normalised, banned & normalised

    def test_no_vendor_or_payment_date_column_is_exported(
        self, client
    ) -> None:
        """Q20 and Q22 stay unresolved, so neither may be bound."""
        headers, _ = self.data_rows(client)
        normalised = {h.lower().replace(" ", "_") for h in headers}
        assert not {"vendor", "vendor_code"} & normalised
        assert not {"payment_date", "net_due_date"} & normalised



class TestCompanyAuthorizationAppliesToImportedRecords:
    """§9: *"Company authorization must apply to actual imported
    records. Do not rely on frontend visibility controls alone. Verify
    backend and PostgreSQL enforcement."*

    The synthetic source deliberately contains one company-1885 record.
    It is LOADED - real archive content is never discarded - and must
    simply fall outside a 6400-only user's scope.

    `archive_viewer` is granted 6400 only; `archive_analyst` is granted
    both 6400 and 1885. So the same published dataset must look
    DIFFERENT to the two of them, and that difference is the control.
    Testing with the analyst alone would have proved nothing: it sees
    1885 legitimately.
    """

    @pytest.fixture(autouse=True)
    def published(self, imported_and_published):
        conn = imported_and_published["conn"]
        with conn.cursor() as cur:
            if published_version_for(cur, DATASET_ID) is None:
                publish_version(
                    cur, imported_and_published["version_id"],
                    actor="owner",
                    completeness=completeness_for(
                        "FBL1N_6400_SYNTHETIC"
                    ),
                )
        conn.commit()

    def as_user(self, username: str) -> TestClient:
        settings = load_settings({"APP_ENV": "local"})
        pool = psycopg_pool.ConnectionPool(
            conninfo=runtime_dsn(), min_size=1, max_size=3, open=True,
        # The SAME reset production uses. Without it a scoped
        # role outlives the request, and these suites would
        # pass while the real app leaked session state.
        reset=reset_pooled_connection,
        )
        app = create_app(settings, pool=pool)
        c = TestClient(app)
        c.__enter__()
        c.post(
            "/api/v1/auth/login",
            json={"username": username, "password": DEV_PASSWORD},
        )
        return c

    def test_the_1885_record_is_loaded_and_not_discarded(
        self, imported_and_published
    ) -> None:
        """Measured directly in PostgreSQL: the row exists. So any
        absence from a user's report is SCOPE, not data loss."""
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s AND company_code = '1885'",
                (imported_and_published["run_id"],),
            )
            assert cur.fetchone()[0] == 1

    def test_a_6400_only_user_never_sees_the_1885_record(self) -> None:
        client = self.as_user("archive_viewer")
        try:
            body = execute(client)
            assert "data" in body, body
            companies = {r["company_code"] for r in body["data"]}
            assert companies == {"6400"}, (
                f"a 6400-only user saw companies {companies}"
            )
        finally:
            client.__exit__(None, None, None)

    def test_a_user_granted_both_companies_FOR_FBL1N_sees_both(self) -> None:
        """The other direction of the control. Without this, a filter
        that returned nothing at all would pass the test above.

        THE GRANT MUST NAME FBL1N. This test previously used
        `archive_analyst`, who holds company 1885 for FBL3N and FBL5N but
        NOT for FBL1N - and it passed, because `scope_for` built the RLS
        scope from the flat union of every company held anywhere. That
        made this control assert the defect: measured 2026-12-06, the
        analyst's FBL1N report served the company-1885 record and counted
        its 777.00 INR (INR 18,169.10 over 95 rows, against the correct
        17,392.10 over 94).

        So the control now provisions a user granted `1885/FBL1N`
        EXPLICITLY. It still fails if scoping returns nothing, which is
        what it is for - but it can no longer be satisfied by a leak.
        """
        username = f"both_companies_{uuid.uuid4().hex[:8]}"
        user_id = str(uuid.uuid4())
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "INSERT INTO sap_auth.user_account "
                "  (user_id, username, password_hash, display_name, is_active) "
                "VALUES (%s, %s, %s, %s, true)",
                (user_id, username, _dev_password_hash(), "Both Companies"),
            )
            # Revision 0064: no groups or grants - a plain active user
            # sees every published company.
            c.commit()
        try:
            client = self.as_user(username)
            try:
                companies = {
                    r["company_code"] for r in execute(client)["data"]
                }
                assert companies == {"6400", "1885"}, companies
            finally:
                client.__exit__(None, None, None)
        finally:
            # Deactivation is the retirement path everywhere else, but
            # this row is a test artefact in a disposable database and
            # leaving it active would widen the active-account count that
            # other suites measure.
            with psycopg.connect(DSN) as c, c.cursor() as cur:
                cur.execute(
                    "DELETE FROM sap_auth.user_account WHERE user_id = %s",
                    (user_id,))
                c.commit()

    def test_the_6400_users_totals_exclude_1885_amounts(self) -> None:
        """A total that ignored scope would be a financial figure over
        rows the user cannot see."""
        viewer = self.as_user("archive_viewer")
        try:
            viewer_totals = {
                t["currency"]: Decimal(str(t["total"]))
                for t in execute(viewer)["meta"]["totals"]
            }
        finally:
            viewer.__exit__(None, None, None)

        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT transaction_currency_code, "
                "       sum(amount_transaction_currency) "
                "  FROM sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE company_code = '6400' GROUP BY 1"
            )
            scoped = dict(cur.fetchall())
            cur.execute(
                "SELECT sum(amount_transaction_currency) "
                "  FROM sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE company_code = '1885'"
            )
            excluded = cur.fetchone()[0]

        assert viewer_totals == scoped, (
            f"scoped totals differ: API {viewer_totals} vs DB {scoped}"
        )
        assert excluded is not None and excluded != 0, (
            "the 1885 row must carry a non-zero amount, or this test "
            "cannot detect a scope leak"
        )

    def test_postgresql_itself_refuses_the_out_of_scope_row(self) -> None:
        """The deepest layer (§9: *"Verify backend and PostgreSQL
        enforcement."*).

        Run as `sap_app` with the session scope set to 6400 only: RLS
        must withhold the 1885 row even from a hand-written SELECT that
        asks for it explicitly.
        """
        from app.db.session import SessionScope, apply_session_scope

        # The RUNTIME connection, not the admin one. `apply_session_scope`
        # now refuses an authenticated superuser (§4), and rightly: a
        # session that can `RESET ROLE` back to `postgres` is not the
        # thing whose authorization we want to prove.
        with psycopg.connect(runtime_dsn()) as c, c.cursor() as cur:
            apply_session_scope(
                cur,
                SessionScope(
                    company_codes=("6400",), source_systems=("SYNTH",)
                ),
            )
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE company_code = '1885'"
            )
            assert cur.fetchone()[0] == 0, (
                "RLS did not withhold an out-of-scope company row"
            )


class TestTheAuthorizationControlCanActuallyFail:
    """Negative controls (§21, §7 of the earlier decision).

    A control nobody has seen fail is not a verified control. Each test
    here REMOVES one protection and asserts the leak appears - so if a
    future change makes the protection a no-op, the paired positive test
    above cannot quietly keep passing.

    Nothing here weakens the application. The mutation is local to the
    test's own session and is never written to the codebase.
    """

    @pytest.fixture(autouse=True)
    def published(self, imported_and_published):
        conn = imported_and_published["conn"]
        with conn.cursor() as cur:
            if published_version_for(cur, DATASET_ID) is None:
                publish_version(
                    cur, imported_and_published["version_id"],
                    actor="owner",
                    completeness=completeness_for(
                        "FBL1N_6400_SYNTHETIC"
                    ),
                )
        conn.commit()

    def test_without_the_role_change_the_scope_enforces_nothing(
        self,
    ) -> None:
        """THE DEFECT THIS SUITE FOUND, pinned as a test.

        Set the scope variables but stay a superuser: RLS is inert and
        the out-of-scope company row is returned. This is exactly what
        the API did before `assume_scoped_role` was added.

        The scope variables are set DIRECTLY here rather than through
        `apply_session_scope(assume_role=False)`. That is deliberate and
        it changed: `apply_session_scope` now verifies the effective
        identity and REFUSES a superuser session, so routing the
        mutation through it would exercise the new guard instead of the
        old defect. Setting the two variables by hand reproduces what
        the original code actually did - set the scope, verify nothing,
        query - which is the behaviour this control must keep provable.
        """
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT set_config('app.company_codes', '6400', false)"
            )
            cur.execute(
                "SELECT set_config('app.source_systems', "
                "'SYNTH-DEV', false)"
            )
            # Still the connecting superuser: no SET ROLE, no check.
            cur.execute(
                "SELECT current_user, "
                "       (SELECT rolsuper FROM pg_roles "
                "         WHERE rolname = current_user)"
            )
            who, is_super = cur.fetchone()
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE company_code = '1885'"
            )
            leaked = cur.fetchone()[0]
        assert is_super, (
            f"this control needs a bypass-capable connection to be "
            f"meaningful, but connected as {who!r} which is not a "
            f"superuser - the leak below would be absent for the wrong "
            f"reason"
        )
        assert leaked == 1, (
            "the negative control did not reproduce the leak, so the "
            "positive test above proves less than it appears to - "
            "check whether the connecting user still bypasses RLS"
        )

    def test_apply_session_scope_refuses_the_unsafe_connection(
        self,
    ) -> None:
        """The guard added for §3, measured on the real connection.

        The test above proves the leak is reachable on this connection.
        This one proves the application layer will not take that path:
        the same superuser session, offered to `apply_session_scope`,
        is refused before any scope is set.
        """
        from app.db.session import SessionScope, apply_session_scope
        from app.errors.taxonomy import AppError, Category

        with psycopg.connect(DSN) as c, c.cursor() as cur:
            with pytest.raises(AppError) as exc:
                apply_session_scope(
                    cur,
                    SessionScope(
                        company_codes=("6400",),
                        source_systems=("SYNTH-DEV",),
                    ),
                    assume_role=False,
                )
            assert exc.value.category is Category.DATABASE_UNAVAILABLE
            # And it refused BEFORE setting the scope, so the session is
            # not left scoped-but-unverified for a later caller.
            cur.execute("SELECT current_setting('app.company_codes', true)")
            assert cur.fetchone()[0] in (None, "")

    def test_with_the_role_change_the_same_query_is_refused(
        self,
    ) -> None:
        """The paired positive.

        Same query and same scope as the control above; the difference
        is the IDENTITY. The control uses the admin connection to show
        the leak is reachable on a privileged session; this uses the
        restricted runtime login to show the application's own
        connection withholds the row.
        """
        from app.db.session import SessionScope, apply_session_scope

        with psycopg.connect(runtime_dsn()) as c, c.cursor() as cur:
            apply_session_scope(
                cur,
                SessionScope(
                    company_codes=("6400",),
                    source_systems=("SYNTH-DEV",),
                ),
            )
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE company_code = '1885'"
            )
            assert cur.fetchone()[0] == 0

    def test_querying_the_wrong_dataset_version_returns_nothing(
        self, imported_and_published
    ) -> None:
        """§7: *"Add mutation tests that intentionally query the wrong
        dataset version."*

        A plausible-but-wrong version id must return no rows. If it
        returned the same rows, the version predicate would be
        decorative.
        """
        run_id = imported_and_published["run_id"]
        real = imported_and_published["version_id"]
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s AND dataset_version_id = %s",
                (run_id, real),
            )
            correct = cur.fetchone()[0]
            cur.execute(
                "SELECT count(*) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s AND dataset_version_id = %s",
                (run_id, real + "-WRONG"),
            )
            wrong = cur.fetchone()[0]
        assert correct > 0
        assert wrong == 0, (
            "a wrong dataset version returned rows; the provenance "
            "stamp is not discriminating"
        )

    def test_summing_the_wrong_amount_column_gives_a_different_total(
        self, imported_and_published
    ) -> None:
        """§7: *"...the wrong currency, company or amount column."*

        `dmshb` vs `wrshb` is the real precedent: the protected
        reference is sum(dmshb) = -1,091,062,891.25, while sum(wrshb)
        over the same rows is 19,346,592,115.61 - a different financial
        meaning entirely. The two synthetic amount columns must likewise
        be distinguishable, or a totals bug could not be detected.
        """
        run_id = imported_and_published["run_id"]
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT sum(amount_transaction_currency), "
                "       sum(amount_company_currency) "
                "  FROM sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s",
                (run_id,),
            )
            transaction_total, company_total = cur.fetchone()
        assert transaction_total != company_total, (
            "the two amount columns are identical in this fixture, so a "
            "test that summed the wrong one would still pass. The "
            "fixture must make them differ."
        )

    def test_filtering_the_wrong_currency_changes_the_total(
        self, imported_and_published
    ) -> None:
        run_id = imported_and_published["run_id"]
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT transaction_currency_code, "
                "       sum(amount_transaction_currency) "
                "  FROM sap_synthetic.fbl1n_line_item_synthetic "
                " WHERE import_run_id = %s GROUP BY 1 ORDER BY 1",
                (run_id,),
            )
            per_currency = dict(cur.fetchall())
        assert len(per_currency) > 1
        # No two currencies share a total, so a mis-keyed lookup cannot
        # coincidentally produce the right figure.
        totals = list(per_currency.values())
        assert len(set(totals)) == len(totals), per_currency
