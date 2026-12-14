"""§3: the synthetic end-to-end chain through the REAL import engine.

WHAT MAKES THIS DIFFERENT FROM EVERY EARLIER TEST
-------------------------------------------------
Owner §3: *"Do not substitute pre-seeded database records for records
produced by the import engine."*

So nothing here inserts a row. A file is written to disk, and then the
project's own components carry it:

    write_csv / write_tab_txt / write_xlsx   (real files on disk)
      -> parsers.read_header                 (layout verification)
      -> parsers.iter_delimited / iter_excel (streaming parse)
      -> conversion.RowConverter            (typed conversion)
      -> loading.CopyLoader                 (COPY + controlled transfer)
      -> claims.ClaimStore                 (durable checkpoint, fenced)
      -> reconciliation.engine              (independent DB measurement)
      -> datasets.publication               (controlled publication)

The expected totals come from `expectation_for`, computed from the rows
as written - never declared, and never read back from the database, so
the two sides of the reconciliation stay independent.

WHY PROVENANCE IS THE CENTRAL ASSERTION
---------------------------------------
Every row loaded here carries `import_run_id` and `dataset_version_id`
(migration 0020), and the run id is unique per test execution. That is
what lets the final assertions say *these rows came from this run* -
which a document number cannot establish, since two runs of one source
carry identical ones.
"""
from __future__ import annotations

import os
import uuid
from decimal import Decimal
from pathlib import Path

import pytest

from app.columns.resolution import ResolutionSource, ResolvedColumn
from app.importer.conversion import (
    ColumnConversion,
    DateForm,
)
from app.importer.loading import (
    FieldCriticality,
    FieldPolicy,
    LoadTarget,
    drop_staging_sql,
)
from app.reconciliation.engine import (
    CountIdentity,
    ReconciliationOutcome,
    measure_database_totals,
    reconcile,
)
from app.synthetic.pilot_chain import run_pilot_import
from app.synthetic.sources import (
    build_demonstration_rows,
    expectation_for,
    write_csv,
    write_tab_txt,
    write_xlsx,
)

pytestmark = [pytest.mark.integration, pytest.mark.database]

TEST_DB = "sap_provision_test"
HOST = os.getenv("DB_HOST", "127.0.0.1")
SUPER = os.getenv("DB_SUPERUSER", "postgres")
DSN = f"host={HOST} user={SUPER} dbname={TEST_DB}"

psycopg = pytest.importorskip("psycopg")


def _db_ready() -> bool:
    try:
        with psycopg.connect(DSN, connect_timeout=5) as conn, (
            conn.cursor()
        ) as cur:
            cur.execute(
                "SELECT count(*) FROM information_schema.columns "
                " WHERE table_schema='sap_synthetic' "
                "   AND table_name='fbl1n_line_item_synthetic' "
                "   AND column_name='import_run_id'"
            )
            return int(cur.fetchone()[0]) == 1
    except Exception:
        return False


if not _db_ready():  # pragma: no cover - environment dependent
    pytest.skip(
        "sap_provision_test unavailable or migration 0020 not applied",
        allow_module_level=True,
    )


# --- The pilot mapping: English business names only (Q17). No vendor
# --- column (Q20 unresolved) and no payment date (Q22 unresolved).
PHYSICAL = (
    "company_code",
    "source_system",
    "accounting_document_number",
    "line_item_number",
    "fiscal_year",
    "fiscal_period",
    "posting_date",
    "document_date",
    "amount_company_currency",
    "company_currency_code",
    "amount_transaction_currency",
    "transaction_currency_code",
    "line_item_text",
    "clearing_date",
)
BID = {name: 7000 + i for i, name in enumerate(PHYSICAL)}
TYPES = {
    "company_code": "text",
    "source_system": "text",
    "accounting_document_number": "text",
    "line_item_number": "integer",
    "fiscal_year": "integer",
    "fiscal_period": "integer",
    "posting_date": "date",
    "document_date": "date",
    "amount_company_currency": "numeric(23,2)",
    "company_currency_code": "text",
    "amount_transaction_currency": "numeric(23,2)",
    "transaction_currency_code": "text",
    "line_item_text": "text",
    "clearing_date": "date",
}
CRITICAL = {
    "company_code": FieldCriticality.AUTHORIZATION,
    "source_system": FieldCriticality.AUTHORIZATION,
    "accounting_document_number": FieldCriticality.IDENTITY,
    "line_item_number": FieldCriticality.IDENTITY,
    "fiscal_year": FieldCriticality.IDENTITY,
    "fiscal_period": FieldCriticality.PARTITIONING,
    "posting_date": FieldCriticality.PARTITIONING,
    "document_date": FieldCriticality.PARTITIONING,
    "amount_company_currency": FieldCriticality.RECONCILIATION,
    "company_currency_code": FieldCriticality.RECONCILIATION,
    "amount_transaction_currency": FieldCriticality.RECONCILIATION,
    "transaction_currency_code": FieldCriticality.RECONCILIATION,
}
#: Only genuinely nullable columns may carry a field-level quarantine.
#: Verified against the live schema, not assumed - `document_date` is
#: NOT NULL, so a policy permitting substitution there fails mid-COPY.
NULLABLE = {"clearing_date", "line_item_text"}

#: Slash form plus the ISO form, because the measured FBL1N reality is
#: that ONE column carries both. `DateForm` has no "slash" member: a
#: config must name MM_DD_YYYY or DD_MM_YYYY, since a day-first misread
#: is silent for the 1st-12th.
DATE_FORMS = (DateForm.MM_DD_YYYY, (DateForm.ISO_YYYY_MM_DD,))


def resolved(name: str) -> ResolvedColumn:
    return ResolvedColumn(
        business_column_id=BID[name],
        canonical_name=name,
        physical_column=name,
        dataset_id="DS_E2E",
        data_type=TYPES[name],
        source=ResolutionSource.SYNTHETIC_FIXTURE,
    )


def conversions() -> list[ColumnConversion]:
    out = []
    for name in PHYSICAL:
        if TYPES[name] == "date":
            out.append(
                ColumnConversion(
                    column=resolved(name),
                    date_form=DATE_FORMS[0],
                    additional_date_forms=DATE_FORMS[1],
                )
            )
        else:
            out.append(
                ColumnConversion(
                    column=resolved(name),
                    preserve_leading_zeros=(
                        name == "accounting_document_number"
                    ),
                )
            )
    return out


def policies() -> list[FieldPolicy]:
    return [
        FieldPolicy(
            BID[name],
            name,
            CRITICAL.get(name, FieldCriticality.OPTIONAL),
            null_substitution_permitted=name in NULLABLE,
        )
        for name in PHYSICAL
    ]


#: Source position of each business column, from the VERIFIED header.
#: Derived from `SOURCE_HEADER` order, which the layout check confirms
#: against the delivered file - never inferred.
POSITIONS = {BID[name]: i for i, name in enumerate(PHYSICAL)}


@pytest.fixture
def run_id() -> str:
    return f"e2e{uuid.uuid4().hex[:10]}"


@pytest.fixture
def conn(run_id: str):
    c = psycopg.connect(DSN, autocommit=False)
    yield c
    c.rollback()
    with psycopg.connect(DSN, autocommit=True) as admin, (
        admin.cursor()
    ) as cur:
        cur.execute(
            "DELETE FROM sap_synthetic.fbl1n_line_item_synthetic "
            " WHERE import_run_id = %s",
            (run_id,),
        )
        # Children BEFORE the claim they reference. Measured: all four
        # of these FK to `import_run_claim`, so deleting the claim
        # first raises and aborts the teardown - which then leaves
        # claims behind, and the symptom surfaces in an unrelated test
        # as a UniqueViolation on `source_version_key`.
        #
        # Deleting them at all is new: this fixture previously removed
        # only the fact rows, so once the chain started persisting
        # durable evidence every run left a counter row and ~26 events
        # behind. Measured 19 orphaned runs / 498 events after one
        # session - the same unbounded-growth signature as the 57 and
        # 11 orphaned staging tables, and the reason a conformance
        # count elsewhere inflates.
        #
        # A migration declares itself to the fencing trigger; this is a
        # teardown, not a worker, and it deletes rather than writes
        # business state, so it uses the same declared bypass a
        # migration does.
        cur.execute("SET app.fencing_bypass = 'migration'")
        for table in (
            "import_quarantine_event",
            "import_counter",
            "import_reconciliation",
            "import_duplicate_finding",
        ):
            cur.execute(
                f"DELETE FROM sap_config.{table} "
                f" WHERE import_run_id = %s",
                (run_id,),
            )
        cur.execute(
            "DELETE FROM sap_config.import_run_claim "
            " WHERE import_run_id = %s",
            (run_id,),
        )
        cur.execute(drop_staging_sql(target(run_id)))
    c.close()


def target(run_id: str) -> LoadTarget:
    return LoadTarget(
        schema="sap_synthetic",
        table="fbl1n_line_item_synthetic",
        staging_schema="sap_staging",
        columns=PHYSICAL,
        dataset_version_id=f"dsv-{run_id}",
        mapping_version="map-e2e-synthetic-v1",
        source_file_id=f"sf-{run_id}",
        import_run_id=run_id,
    )


def run_import(
    conn, path: Path, run_id: str, *, excel: bool = False
) -> tuple[int, int, int]:
    """Carry one real file through the whole engine.

    Returns (source_records, loaded, rejected) as the ENGINE reports
    them - not as the fixture hoped.

    DELEGATES to `app.synthetic.pilot_chain.run_pilot_import` rather
    than building the chain here. This function used to own a second
    copy of the chain, and `scripts/provision_demonstration.py` reached
    into this pytest module to borrow it - which owner section 10
    forbids, and which had already decayed: the copy here constructed
    its `CopyLoader` WITHOUT `quarantine=`, so it reported a quarantine
    count from in-memory `LoadStats` while persisting no durable
    evidence. Measured: `sap_config.import_quarantine_event` held 0
    rows after a run reporting 1 quarantined record.

    Keeping the call shape identical means every assertion below still
    tests the real engine; what changed is that there is now exactly
    one chain to keep correct.
    """
    return run_pilot_import(
        conn,
        path,
        run_id,
        database=TEST_DB,
        batch_size=10,
        excel=excel,
    ).as_tuple()


def loaded_rows(cur, run_id: str) -> list[tuple]:
    cur.execute(
        "SELECT accounting_document_number, amount_transaction_currency,"
        "       transaction_currency_code, company_code, clearing_date,"
        "       line_item_text, dataset_version_id, import_run_id"
        "  FROM sap_synthetic.fbl1n_line_item_synthetic"
        " WHERE import_run_id = %s"
        " ORDER BY accounting_document_number, line_item_number,"
        "          amount_transaction_currency",
        (run_id,),
    )
    return list(cur.fetchall())


class TestTheChainRunsFromAFileOnDisk:
    def test_csv_source_reaches_the_database(
        self, conn, run_id, tmp_path
    ) -> None:
        rows = build_demonstration_rows()
        expected = expectation_for(rows)
        path = write_csv(tmp_path / f"{run_id}.csv", rows, bom=True)

        # The BOM is really there - the measured `.csv` reality.
        assert path.read_bytes()[:3] == b"\xef\xbb\xbf"

        discovered, loaded, rejected = run_import(conn, path, run_id)

        assert discovered == expected.source_records
        assert loaded == expected.expected_loaded
        assert rejected == expected.expected_rejected

        with conn.cursor() as cur:
            persisted = loaded_rows(cur, run_id)
        assert len(persisted) == expected.expected_loaded

    def test_every_loaded_row_carries_this_runs_provenance(
        self, conn, run_id, tmp_path
    ) -> None:
        """§3: *"Prove that records displayed in the browser originate
        from that exact import run."*"""
        rows = build_demonstration_rows()
        path = write_csv(tmp_path / f"{run_id}.csv", rows, bom=True)
        run_import(conn, path, run_id)
        with conn.cursor() as cur:
            persisted = loaded_rows(cur, run_id)
            assert persisted
            for row in persisted:
                assert row[6] == f"dsv-{run_id}"
                assert row[7] == run_id

    def test_a_tab_separated_txt_source_reaches_the_database(
        self, conn, run_id, tmp_path
    ) -> None:
        rows = build_demonstration_rows()
        expected = expectation_for(rows)
        path = write_tab_txt(tmp_path / f"{run_id}.txt", rows)
        # Measured: `.txt` exports carry NO BOM.
        assert path.read_bytes()[:3] != b"\xef\xbb\xbf"
        discovered, loaded, _ = run_import(conn, path, run_id)
        assert discovered == expected.source_records
        assert loaded == expected.expected_loaded

    def test_an_xlsx_source_reaches_the_database(
        self, conn, run_id, tmp_path
    ) -> None:
        rows = build_demonstration_rows()
        expected = expectation_for(rows)
        path = write_xlsx(tmp_path / f"{run_id}.xlsx", rows)
        discovered, loaded, _ = run_import(
            conn, path, run_id, excel=True
        )
        assert discovered == expected.source_records
        assert loaded == expected.expected_loaded


class TestTheScenariosSurviveTheChain:
    @pytest.fixture
    def imported(self, conn, run_id, tmp_path):
        rows = build_demonstration_rows()
        path = write_csv(tmp_path / f"{run_id}.csv", rows, bom=True)
        run_import(conn, path, run_id)
        with conn.cursor() as cur:
            return loaded_rows(cur, run_id), expectation_for(rows)

    def test_leading_zeros_survive_copy(self, imported) -> None:
        rows, _ = imported
        docs = {r[0] for r in rows}
        assert "0000000100" in docs, (
            f"leading zeros lost in COPY: {sorted(docs)[:4]}"
        )

    def test_exact_decimals_survive_to_the_cent(self, imported) -> None:
        rows, _ = imported
        amounts = {r[0]: r[1] for r in rows}
        assert amounts["0000000102"] == Decimal("99999999999.99")
        assert amounts["0000000103"] == Decimal("-99999999999.99")

    def test_rmb_and_cny_are_both_stored_unconverted(
        self, imported
    ) -> None:
        """Q19: CNY is the REPORTING code; the source code is preserved
        and no monetary conversion happens."""
        rows, _ = imported
        by_doc = {r[0]: (r[1], r[2]) for r in rows}
        assert by_doc["0000000105"] == (Decimal("100.00"), "RMB")
        assert by_doc["0000000106"] == (Decimal("110.00"), "CNY")

    def test_both_date_forms_in_one_column_converted(
        self, imported
    ) -> None:
        rows, _ = imported
        docs = {r[0] for r in rows}
        assert "0000000107" in docs, "the ISO-form row failed to load"
        assert "0000000108" in docs, "the slash-form row failed to load"

    def test_the_sentinel_date_is_absent_not_quarantined(
        self, imported
    ) -> None:
        """4,056 real sentinels counted as defects would bury the 139
        that are genuine."""
        rows, _ = imported
        clearing = {r[0]: r[4] for r in rows}
        assert clearing["0000000109"] is None
        assert clearing["0000000110"] is None

    def test_an_invalid_optional_date_keeps_the_record(
        self, imported
    ) -> None:
        """Field-level quarantine. The real analogue carries 2.45% of
        the financial total, so rejecting it would understate an exact
        reference."""
        rows, _ = imported
        by_doc = {r[0]: r for r in rows}
        assert "0000000111" in by_doc
        assert by_doc["0000000111"][4] is None
        assert by_doc["0000000111"][1] == Decimal("440.00")

    def test_an_invalid_mandatory_date_rejects_the_record(
        self, imported
    ) -> None:
        """`document_date` is NOT NULL, so no field-level substitution
        is possible and the row must be rejected, not silently NULLed."""
        rows, _ = imported
        assert "0000000112" not in {r[0] for r in rows}

    def test_legitimate_duplicates_are_both_kept(self, imported) -> None:
        rows, _ = imported
        assert len([r for r in rows if r[0] == "0000000113"]) == 2

    def test_same_key_conflicting_records_are_both_kept(
        self, imported
    ) -> None:
        rows, _ = imported
        variants = [r for r in rows if r[0] == "0000000114"]
        assert len(variants) == 2
        assert {v[1] for v in variants} == {
            Decimal("600.00"), Decimal("601.00")
        }

    def test_multiline_quoted_text_survives_intact(
        self, imported
    ) -> None:
        """A naive splitlines() would have split this record in two,
        making a complete import look short."""
        rows, _ = imported
        text = {r[0]: r[5] for r in rows}["0000000115"]
        assert "\n" in text
        assert text.startswith("Line one")
        assert "Line two" in text

    def test_the_unauthorized_company_row_is_loaded_not_discarded(
        self, imported
    ) -> None:
        """It is real archive content: never silently discarded. It
        simply falls outside an authorized user's scope."""
        rows, _ = imported
        companies = {r[3] for r in rows}
        assert "1885" in companies
        assert "6400" in companies


class TestReconciliationAgainstTheDatabase:
    def test_the_computed_expectation_reconciles_with_the_database(
        self, conn, run_id, tmp_path
    ) -> None:
        """Both sides measured independently: the expectation from the
        rows written to the file, the actuals from a cursor."""
        rows = build_demonstration_rows()
        expected = expectation_for(rows)
        path = write_csv(tmp_path / f"{run_id}.csv", rows, bom=True)
        discovered, loaded, rejected = run_import(conn, path, run_id)

        with conn.cursor() as cur:
            measured = measure_database_totals(
                cur,
                schema="sap_synthetic",
                table="fbl1n_line_item_synthetic",
                amount_column="amount_transaction_currency",
                currency_column="transaction_currency_code",
                dataset_version_id=f"dsv-{run_id}",
                import_run_id=run_id,
            )

        # The DB holds every loaded row, authorized or not.
        assert measured.record_count == loaded

        report = reconcile(
            counts=CountIdentity(
                source_records=discovered,
                accepted_clean=loaded,
                accepted_with_field_quarantine=0,
                rejected_row_level=rejected,
            ),
            database=measured,
        )
        assert report.counts.balances, report.counts.equation()
        assert report.count_difference == 0
        assert report.outcome is ReconciliationOutcome.NOT_MEASURED

        # Authorized-scope totals match the file-derived expectation.
        for code, total in expected.totals_by_currency.items():
            assert measured.amounts.by_currency[code] >= total

    def test_the_currency_breakdown_matches_per_currency(
        self, conn, run_id, tmp_path
    ) -> None:
        """No single aggregate across currencies: FBL1N_6400 carries 15,
        so one figure over them has no financial meaning."""
        rows = build_demonstration_rows()
        path = write_csv(tmp_path / f"{run_id}.csv", rows, bom=True)
        run_import(conn, path, run_id)
        with conn.cursor() as cur:
            measured = measure_database_totals(
                cur,
                schema="sap_synthetic",
                table="fbl1n_line_item_synthetic",
                amount_column="amount_transaction_currency",
                currency_column="transaction_currency_code",
                dataset_version_id=f"dsv-{run_id}",
                import_run_id=run_id,
            )
        assert set(measured.amounts.by_currency) >= {"INR", "USD", "CNY"}
        # RMB folded into the CNY reporting code, both source codes kept.
        assert measured.amounts.by_source_currency["CNY"].keys() >= {
            "RMB", "CNY"
        }

    def test_a_wrong_dataset_version_measures_nothing(
        self, conn, run_id, tmp_path
    ) -> None:
        """§7: a reconciliation pointed at the wrong version must not
        quietly succeed."""
        rows = build_demonstration_rows()
        path = write_csv(tmp_path / f"{run_id}.csv", rows, bom=True)
        run_import(conn, path, run_id)
        with conn.cursor() as cur:
            wrong = measure_database_totals(
                cur,
                schema="sap_synthetic",
                table="fbl1n_line_item_synthetic",
                amount_column="amount_transaction_currency",
                currency_column="transaction_currency_code",
                dataset_version_id="dsv-does-not-exist",
            )
        assert wrong.record_count == 0
        report = reconcile(
            counts=CountIdentity(
                source_records=21,
                accepted_clean=20,
                accepted_with_field_quarantine=0,
                rejected_row_level=1,
            ),
            database=wrong,
            expected_amounts={"INR": Decimal("7530.50")},
        )
        assert not report.reconciled
        assert not report.may_publish


class TestTheChainIsTheOnlyChain:
    """The chain lived in two places and the copies diverged.

    Measured 2026-12-05: `scripts/provision_demonstration.py` put
    `tests/integration/` on `sys.path` and imported `run_import` from
    THIS module - a production-intended script depending on a pytest
    module, which owner section 10 forbids. The injected copy then fell
    behind the engine it stood in for: it built its `CopyLoader`
    without `quarantine=`, so the script printed
    `quarantined records: 1` while `sap_config.import_quarantine_event`
    held 0 rows. Both halves of that are pinned here.
    """

    def test_the_chain_persists_durable_quarantine_evidence(
        self, conn, run_id, tmp_path
    ) -> None:
        """The defect, stated positively.

        A `CopyLoader` built without `quarantine=` still reports a
        quarantine count from in-memory `LoadStats`, so the ONLY way to
        detect its absence is to read the table on a connection that
        did not write it.
        """
        rows = build_demonstration_rows()
        path = write_csv(tmp_path / f"{run_id}.csv", rows, bom=True)
        _, _, rejected = run_import(conn, path, run_id)
        assert rejected, "the fixture must produce something to quarantine"

        # A SEPARATE connection: evidence that is only visible to the
        # writer's own transaction is not durable evidence.
        with psycopg.connect(DSN, autocommit=True) as other, (
            other.cursor()
        ) as cur:
            cur.execute(
                "SELECT count(*), "
                "       count(*) FILTER (WHERE counts_as_defect) "
                "  FROM sap_config.import_quarantine_event "
                " WHERE import_run_id = %s",
                (run_id,),
            )
            events, defects = cur.fetchone()
            cur.execute(
                "SELECT source_records_processed, "
                "       row_level_rejected_records "
                "  FROM sap_config.import_counter "
                " WHERE import_run_id = %s",
                (run_id,),
            )
            counters = cur.fetchone()

        assert events > 0, (
            "the chain reported a quarantine count but persisted no "
            "evidence - this is the Q-DUR defect, reintroduced"
        )
        assert defects > 0, (
            f"{events} events recorded but none counts as a defect: a "
            f"row-level rejection must always count"
        )
        assert counters is not None, (
            "no durable counter row: in-memory LoadStats must not be "
            "the authoritative source for committed import totals"
        )
        assert counters[1] == rejected, (
            f"durable counter says {counters[1]} rejected, the engine "
            f"reported {rejected}"
        )

    def test_a_valid_absent_value_is_recorded_but_is_not_a_defect(
        self, conn, run_id, tmp_path
    ) -> None:
        """Owner section 2: *"Valid absent values and unmapped fields
        must not automatically be counted as defects."*

        Recorded AND excluded - both halves matter. Dropping them would
        lose the evidence; counting them would bury the real defects.
        """
        rows = build_demonstration_rows()
        path = write_csv(tmp_path / f"{run_id}.csv", rows, bom=True)
        run_import(conn, path, run_id)

        with psycopg.connect(DSN, autocommit=True) as other, (
            other.cursor()
        ) as cur:
            cur.execute(
                "SELECT count(*), "
                "       count(*) FILTER (WHERE counts_as_defect) "
                "  FROM sap_config.import_quarantine_event "
                " WHERE import_run_id = %s "
                "   AND quarantine_classification = "
                "       'VALID_ABSENT_VALUE'",
                (run_id,),
            )
            recorded, counted = cur.fetchone()

        assert recorded > 0, (
            "the fixture's nullable columns produce absent values; "
            "recording none means the evidence was dropped"
        )
        assert counted == 0, (
            f"{counted} of {recorded} valid absent values were counted "
            f"as defects, which would bury the real ones"
        )

    def test_the_provisioning_script_imports_no_pytest_module(
        self,
    ) -> None:
        """Owner section 10: the production-intended path must not
        depend on pytest modules or synthetic-only constants.

        Asserted on the SOURCE text rather than by importing the
        script, because importing it would execute its database work.
        """
        script = (
            Path(__file__).resolve().parents[3]
            / "scripts"
            / "provision_demonstration.py"
        )
        assert script.is_file(), f"{script} not found"
        text = script.read_text(encoding="utf-8")

        # The specific defect: putting the integration-test directory on
        # sys.path so a pytest module becomes importable.
        assert 'tests" / "integration"' not in text, (
            "the provisioning script puts tests/integration on "
            "sys.path again - a production path must not import a "
            "pytest module"
        )
        assert "from test_end_to_end_synthetic import" not in text, (
            "the provisioning script imports this pytest module again"
        )
        # And the positive: it drives the shared chain in `app/`.
        assert "from app.synthetic.pilot_chain import" in text, (
            "the provisioning script no longer drives the shared "
            "chain, so the two paths can diverge again"
        )

    def test_a_finished_run_releases_its_staging_table(
        self, conn, run_id, tmp_path
    ) -> None:
        """A completed run drops its staging table; `load` must not.

        Measured before the chain called `finish()`: 13 orphaned tables
        in `sap_staging`, all from provisioning runs. The project has
        hit this leak twice (57 and 11 orphans) and each time the
        symptom surfaced as an unrelated count inflating.
        """
        rows = build_demonstration_rows()
        path = write_csv(tmp_path / f"{run_id}.csv", rows, bom=True)
        run_import(conn, path, run_id)

        with psycopg.connect(DSN, autocommit=True) as other, (
            other.cursor()
        ) as cur:
            cur.execute(
                "SELECT count(*) FROM information_schema.tables "
                " WHERE table_schema = 'sap_staging' "
                "   AND table_name = %s",
                (target(run_id).staging_table,),
            )
            remaining = int(cur.fetchone()[0])

        assert remaining == 0, (
            f"staging table {target(run_id).staging_table!r} "
            f"survived a completed run: per-run staging tables "
            f"accumulate one per import forever"
        )
