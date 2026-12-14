"""Wave C5 - COPY loading against real PostgreSQL.

These tests exist because the central claims of C5 cannot be proven
without a database:

* that `sap_worker` **cannot** COPY directly into the RLS-forced fact
  table - a mock would happily accept the insert;
* that the controlled transfer still enforces company scope on the
  WRITE path, not only on read;
* that a checkpoint never survives a rolled-back batch;
* that exact `numeric(23,2)` values and leading zeros survive a round
  trip through COPY's text format.

Owner §7: *"Do not rely solely on successful return values. Verify
actual persisted database state."* Every assertion below reads the row
back out of PostgreSQL.

They run against `sap_provision_test`, which is disposable. `sap_bench`
is never touched - `assert_target_is_disposable` refuses it, and that
refusal is itself asserted.
"""
from __future__ import annotations

import os
import uuid
from datetime import date
from decimal import Decimal

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.database]

TEST_DB = "sap_provision_test"
HOST = os.getenv("DB_HOST", "127.0.0.1")
SUPER = os.getenv("DB_SUPERUSER", "postgres")
DSN = f"host={HOST} user={SUPER} dbname={TEST_DB}"

psycopg = pytest.importorskip("psycopg")


def _db_ready() -> bool:
    try:
        with psycopg.connect(DSN, connect_timeout=5) as conn, conn.cursor() as cur:
            cur.execute("SELECT to_regclass('sap_staging.x') IS NULL")
            cur.execute(
                "SELECT to_regclass("
                "'sap_synthetic.fbl1n_line_item_synthetic')"
            )
            if cur.fetchone()[0] is None:
                return False
            cur.execute(
                "SELECT 1 FROM pg_namespace WHERE nspname='sap_staging'"
            )
            return cur.fetchone() is not None
    except Exception:
        return False


if not _db_ready():  # pragma: no cover - environment dependent
    pytest.skip(
        "PostgreSQL, the synthetic pilot table, or the sap_staging "
        "schema (migration 0013) is not available",
        allow_module_level=True,
    )

from app.importer.conversion import (  # noqa: E402
    AbsenceKind,
    ConvertedRow,
    ConvertedValue,
    QuarantineReason,
    ValueStatus,
)
from app.importer.loading import (  # noqa: E402
    Checkpoint,
    CopyLoader,
    FieldCriticality,
    FieldPolicy,
    LoadError,
    LoadState,
    LoadTarget,
    RowPlanner,
    assert_target_is_disposable,
    drop_staging_sql,
)

COLUMNS = (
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

BID = {name: 3000 + i for i, name in enumerate(COLUMNS)}

CRITICAL = {
    "company_code": FieldCriticality.AUTHORIZATION,
    "source_system": FieldCriticality.AUTHORIZATION,
    "accounting_document_number": FieldCriticality.IDENTITY,
    "line_item_number": FieldCriticality.IDENTITY,
    "fiscal_year": FieldCriticality.IDENTITY,
    "fiscal_period": FieldCriticality.PARTITIONING,
    "posting_date": FieldCriticality.PARTITIONING,
    "amount_company_currency": FieldCriticality.RECONCILIATION,
    "company_currency_code": FieldCriticality.RECONCILIATION,
    "amount_transaction_currency": FieldCriticality.RECONCILIATION,
    "transaction_currency_code": FieldCriticality.RECONCILIATION,
}

#: Only genuinely NULLABLE columns may be NULLed by a field-level
#: quarantine. Verified against `information_schema`, not assumed:
#: `document_date` is **NOT NULL** in this table, so a policy permitting
#: null substitution there fails mid-COPY and aborts the whole batch.
#: `clearing_date` IS nullable, so it carries the field-level case.
#: Measured justification for having a field level at all: the 96 FBL1N
#: records with a bad optional date carry 2.45% of the financial total,
#: so rejecting them at row level would understate an exact reference.
NULLABLE = {"clearing_date", "line_item_text"}


def policies() -> list[FieldPolicy]:
    out = []
    for name in COLUMNS:
        crit = CRITICAL.get(name, FieldCriticality.OPTIONAL)
        out.append(
            FieldPolicy(
                BID[name],
                name,
                crit,
                null_substitution_permitted=name in NULLABLE,
            )
        )
    return out


def make_target(run_id: str) -> LoadTarget:
    return LoadTarget(
        schema="sap_synthetic",
        table="fbl1n_line_item_synthetic",
        staging_schema="sap_staging",
        columns=COLUMNS,
        dataset_version_id="dsv-c5-test",
        mapping_version="map-c5-test",
        source_file_id="sf-c5-test",
        import_run_id=run_id,
    )


def val(
    name: str,
    value: object,
    *,
    status: ValueStatus = ValueStatus.CONVERTED,
    reason: QuarantineReason | None = None,
    absence: AbsenceKind | None = None,
) -> ConvertedValue:
    return ConvertedValue(
        business_column_id=BID[name],
        canonical_name=name,
        source_position=0,
        raw=str(value),
        status=status,
        value=value,  # type: ignore[arg-type]
        reason=reason,
        absence=absence,
    )


def synthetic_row(
    doc: str,
    *,
    company: str = "6400",
    amount: str = "100.00",
    item: int = 1,
    text: str = "synthetic line",
    document_date: object | None = date(2019, 3, 30),
    bad_document_date: bool = False,
    bad_clearing_date: bool = False,
    fiscal_period: int = 1,
) -> ConvertedRow:
    values = [
        val("company_code", company),
        val("source_system", "SYNTH"),
        val("accounting_document_number", doc),
        val("line_item_number", item),
        val("fiscal_year", 2019),
        val("fiscal_period", fiscal_period),
        val("posting_date", date(2019, 3, 31)),
        val("amount_company_currency", Decimal(amount)),
        val("company_currency_code", "INR"),
        val("amount_transaction_currency", Decimal(amount)),
        val("transaction_currency_code", "INR"),
        val("line_item_text", text),
    ]
    if bad_document_date:
        values.append(
            val(
                "document_date",
                None,
                status=ValueStatus.QUARANTINED,
                reason=QuarantineReason.DATE_IMPLAUSIBLE_YEAR,
            )
        )
    else:
        values.append(val("document_date", document_date))
    if bad_clearing_date:
        values.append(
            val(
                "clearing_date",
                None,
                status=ValueStatus.QUARANTINED,
                reason=QuarantineReason.DATE_IMPLAUSIBLE_YEAR,
            )
        )
    else:
        values.append(
            val(
                "clearing_date",
                None,
                status=ValueStatus.ABSENT,
                absence=AbsenceKind.SENTINEL_NULL_DATE,
            )
        )
    return ConvertedRow(values=tuple(values), source_line=1)


@pytest.fixture
def run_id() -> str:
    return "t" + uuid.uuid4().hex[:12]


@pytest.fixture
def conn(run_id: str):
    """A worker-scoped connection, cleaned up afterwards.

    Declares `app.fencing_bypass` at SESSION scope. That is a real
    weakening of this suite and is deliberate, so the reason is
    recorded rather than left implicit:

    This file tests COPY and STAGING MECHANICS - that staging is
    UNLOGGED, that it is truncated between batches, that a changed
    layout refuses to resume, that cancellation marks a load
    interrupted. None of it is about ownership, and none of these
    tests creates an import claim (measured: zero references to
    `ClaimStore` or `import_run_claim` in this file). Revision `0030`
    fences the target table, so without a claim every one of these
    writes is refused with *"no claim exists, so there is no ownership
    to verify"* - 18 of 30 tests failed on a condition they do not
    examine.

    A per-transaction token cannot be used instead: `declare_token`
    sets the GUC TRANSACTION-locally on purpose (so it cannot leak
    across a pooled checkout), and these tests commit repeatedly, so
    the declaration would vanish after the first commit.

    What protects the fence from this bypass: ownership is tested by
    `test_fenced_loading_db.py` and `test_process_recovery_db.py`,
    which create REAL claims and do NOT set the bypass - including the
    negative control asserting that a stale worker's rows never
    commit. If this bypass ever masked a fencing regression, those
    suites would fail.
    """
    c = psycopg.connect(DSN, autocommit=False)
    with c.cursor() as cur:
        cur.execute("SET ROLE sap_worker")
        cur.execute("SET app.company_codes = '6400'")
        cur.execute("SET app.source_systems = 'SYNTH'")
        cur.execute("SET app.fencing_bypass = 'migration'")
    c.commit()
    yield c
    c.rollback()
    # Clean up as superuser: the worker cannot delete from the target.
    with psycopg.connect(DSN, autocommit=True) as admin, admin.cursor() as cur:
        cur.execute(
            "DELETE FROM sap_synthetic.fbl1n_line_item_synthetic "
            "WHERE source_system = 'SYNTH' "
            "AND accounting_document_number LIKE 'C5%%'"
        )
        # Use the loader's OWN name rather than reconstructing it:
        # `LoadTarget.staging_table` truncates to 63 characters, so a
        # literal rebuilt here silently misses the real table and the
        # per-run tables accumulate. Measured: 57 orphans after one
        # session, which also inflated an unrelated conformance count
        # from 18 tables to 75.
        cur.execute(drop_staging_sql(make_target(run_id)))
    c.close()


def loader(run_id: str, *, batch_size: int = 1000) -> CopyLoader:
    t = make_target(run_id)
    return CopyLoader(
        t,
        RowPlanner(
            t,
            policies(),
            amount_column_id=BID["amount_company_currency"],
        ),
        database=TEST_DB,
        batch_size=batch_size,
    )


def checkpoint(run_id: str) -> Checkpoint:
    return Checkpoint(
        import_run_id=run_id,
        source_file_id="sf-c5-test",
        source_layout_fingerprint="sha256:fixture",
        mapping_version="map-c5-test",
        state=LoadState.IMPORTING,
    )


def count_loaded(doc_prefix: str = "C5") -> int:
    with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM "
            "sap_synthetic.fbl1n_line_item_synthetic "
            "WHERE accounting_document_number LIKE %s",
            (doc_prefix + "%",),
        )
        return int(cur.fetchone()[0])


class TestTheDatabaseRefusesADirectCopyIntoTheFactTable:
    """The measurement the whole staging design rests on."""

    def test_the_fact_table_has_force_rls(self) -> None:
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT relrowsecurity, relforcerowsecurity "
                "FROM pg_class WHERE relname = "
                "'fbl1n_line_item_synthetic'"
            )
            enabled, forced = cur.fetchone()
        assert enabled and forced

    def test_no_sap_role_has_bypassrls(self) -> None:
        """Granting BYPASSRLS would be the easy fix and would reopen
        R-52."""
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT rolname FROM pg_roles "
                "WHERE rolname LIKE 'sap%' AND rolbypassrls"
            )
            assert cur.fetchall() == []

    def test_worker_insert_outside_its_company_scope_is_refused(
        self, conn
    ) -> None:
        """The worker HOLDS the INSERT privilege, yet company
        authorization still stops it. Privilege and policy are
        independent controls."""
        with conn.cursor() as cur:
            cur.execute(
                "SELECT has_table_privilege('sap_worker', "
                "'sap_synthetic.fbl1n_line_item_synthetic', 'INSERT')"
            )
            assert cur.fetchone()[0] is True
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.cursor() as cur:
            cur.execute(
                "INSERT INTO sap_synthetic.fbl1n_line_item_synthetic "
                "(company_code, source_system, "
                " accounting_document_number, line_item_number, "
                " fiscal_year, fiscal_period, posting_date, "
                " document_date, amount_company_currency, "
                " company_currency_code, amount_transaction_currency, "
                " transaction_currency_code) VALUES "
                "('1885','SYNTH','C5LEAK',1,2019,1,'2019-01-01',"
                " '2019-01-01',1.00,'INR',1.00,'INR')"
            )
        conn.rollback()

    def test_the_retrieval_role_cannot_write_at_all(self) -> None:
        """A read-only archive platform: sap_app must never write a
        fact row, whatever its session scope."""
        with psycopg.connect(DSN, autocommit=False) as c:
            with c.cursor() as cur:
                cur.execute("SET ROLE sap_app")
                cur.execute("SET app.company_codes = '6400'")
                cur.execute("SET app.source_systems = 'SYNTH'")
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.cursor() as cur:
                cur.execute(
                    "INSERT INTO "
                    "sap_synthetic.fbl1n_line_item_synthetic "
                    "(company_code, source_system, "
                    " accounting_document_number, line_item_number, "
                    " fiscal_year, fiscal_period, posting_date, "
                    " document_date, amount_company_currency, "
                    " company_currency_code, "
                    " amount_transaction_currency, "
                    " transaction_currency_code) VALUES "
                    "('6400','SYNTH','C5APP',1,2019,1,'2019-01-01',"
                    " '2019-01-01',1.00,'INR',1.00,'INR')"
                )
            c.rollback()

    def test_retrieval_roles_cannot_reach_the_staging_schema(
        self,
    ) -> None:
        """Owner §13: do not expose partially imported data."""
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            for role in ("sap_app", "sap_reporting"):
                cur.execute(
                    "SELECT has_schema_privilege(%s,'sap_staging','USAGE')",
                    (role,),
                )
                assert cur.fetchone()[0] is False, role


class TestTheProtectedDatabaseIsRefused:
    def test_sap_bench_cannot_be_a_load_target(self) -> None:
        with pytest.raises(LoadError, match="PROTECTED"):
            assert_target_is_disposable("sap_bench")


class TestARealLoadPersistsExactValues:
    def test_rows_reach_the_protected_table_through_staging(
        self, conn, run_id
    ) -> None:
        ld = loader(run_id)
        cp = checkpoint(run_id)
        rows = [synthetic_row(f"C5{i:06d}") for i in range(10)]
        result = ld.load(conn, rows, cp)

        assert result.state is LoadState.LOADED
        assert count_loaded() == 10
        assert ld.stats.records_copied == 10
        assert ld.stats.records_accepted_clean == 10
        assert result.counts_reconcile

    def test_an_exact_decimal_survives_the_round_trip(
        self, conn, run_id
    ) -> None:
        """The protected reference is exact to the cent, so a loader
        that loses precision breaks every financial claim."""
        ld = loader(run_id)
        rows = [
            synthetic_row("C5DEC001", amount="-1091062891.25"),
            synthetic_row("C5DEC002", amount="90071992547409.91"),
        ]
        ld.load(conn, rows, checkpoint(run_id))
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT accounting_document_number, "
                "amount_company_currency FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                "WHERE accounting_document_number LIKE 'C5DEC%' "
                "ORDER BY 1"
            )
            got = dict(cur.fetchall())
        assert got["C5DEC001"] == Decimal("-1091062891.25")
        assert got["C5DEC002"] == Decimal("90071992547409.91")
        assert all(isinstance(v, Decimal) for v in got.values())

    def test_a_leading_zero_identifier_is_not_renumbered(
        self, conn, run_id
    ) -> None:
        """`lifnr` is stored unpadded; a zero-padded query returns 0
        rows. COPY must not change either rendering."""
        ld = loader(run_id)
        ld.load(conn, [synthetic_row("C50000123")], checkpoint(run_id))
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT accounting_document_number FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                "WHERE accounting_document_number = 'C50000123'"
            )
            assert cur.fetchone()[0] == "C50000123"

    def test_a_native_date_is_stored_as_a_date(
        self, conn, run_id
    ) -> None:
        ld = loader(run_id)
        ld.load(conn, [synthetic_row("C5DATE01")], checkpoint(run_id))
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT posting_date, pg_typeof(posting_date)::text "
                "FROM sap_synthetic.fbl1n_line_item_synthetic "
                "WHERE accounting_document_number = 'C5DATE01'"
            )
            value, typename = cur.fetchone()
        assert value == date(2019, 3, 31)
        assert typename == "date"

    def test_a_tab_inside_text_does_not_become_an_extra_column(
        self, conn, run_id
    ) -> None:
        """202 real MB51 rows contain an embedded TAB. Unescaped, COPY
        would read it as a column break and the row would fail or
        shift."""
        ld = loader(run_id)
        ld.load(
            conn,
            [synthetic_row("C5TAB001", text="before\tafter")],
            checkpoint(run_id),
        )
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT line_item_text FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                "WHERE accounting_document_number = 'C5TAB001'"
            )
            assert cur.fetchone()[0] == "before\tafter"

    def test_a_newline_inside_text_survives(self, conn, run_id) -> None:
        ld = loader(run_id)
        ld.load(
            conn,
            [synthetic_row("C5NL0001", text="line1\nline2")],
            checkpoint(run_id),
        )
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT line_item_text FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                "WHERE accounting_document_number = 'C5NL0001'"
            )
            assert cur.fetchone()[0] == "line1\nline2"

    def test_a_literal_backslash_n_is_not_read_back_as_null(
        self, conn, run_id
    ) -> None:
        r"""COPY's NULL sentinel is a literal `\N`; source text that
        happens to be `\N` must not become SQL NULL."""
        ld = loader(run_id)
        ld.load(
            conn,
            [synthetic_row("C5BS0001", text="\\N")],
            checkpoint(run_id),
        )
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT line_item_text FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                "WHERE accounting_document_number = 'C5BS0001'"
            )
            assert cur.fetchone()[0] == "\\N"


class TestFieldAndRowQuarantineAgainstTheDatabase:
    def test_a_field_quarantine_nulls_the_column_and_keeps_the_row(
        self, conn, run_id
    ) -> None:
        """The 2.45% measurement in practice: the record loads, its
        amount stays in reconciliation, only the date is withheld."""
        ld = loader(run_id)
        ld.load(
            conn,
            [synthetic_row("C5FQ0001", bad_clearing_date=True)],
            checkpoint(run_id),
        )
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT clearing_date, amount_company_currency FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                "WHERE accounting_document_number = 'C5FQ0001'"
            )
            doc_date, amount = cur.fetchone()
        assert doc_date is None
        assert amount == Decimal("100.00")
        assert ld.stats.records_accepted_with_field_quarantine == 1
        assert ld.stats.nulls_substituted == 1
        assert ld.stats.records_rejected_row_level == 0

    def test_the_quarantined_amount_stays_in_the_accepted_total(
        self, conn, run_id
    ) -> None:
        """Rejecting these at row level would understate the exact
        financial reference - measured at 2.45% for FBL1N@6400."""
        ld = loader(run_id)
        ld.load(
            conn,
            [
                synthetic_row("C5AMT001", amount="60.00"),
                synthetic_row(
                    "C5AMT002", amount="40.00", bad_clearing_date=True
                ),
            ],
            checkpoint(run_id),
        )
        assert ld.stats.amount_total_accepted == Decimal("100.00")
        assert ld.stats.amount_total_rejected == Decimal("0")
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT sum(amount_company_currency) FROM "
                "sap_synthetic.fbl1n_line_item_synthetic "
                "WHERE accounting_document_number LIKE 'C5AMT%'"
            )
            assert cur.fetchone()[0] == Decimal("100.00")

    def test_a_row_quarantine_keeps_the_record_out_of_the_table(
        self, conn, run_id
    ) -> None:
        bad = ConvertedRow(
            values=tuple(
                v
                for v in synthetic_row("C5RQ0001").values
                if v.canonical_name != "posting_date"
            )
            + (
                val(
                    "posting_date",
                    None,
                    status=ValueStatus.QUARANTINED,
                    reason=QuarantineReason.DATE_IMPLAUSIBLE_YEAR,
                ),
            ),
            source_line=1,
        )
        ld = loader(run_id)
        ld.load(
            conn,
            [synthetic_row("C5RQ0002"), bad],
            checkpoint(run_id),
        )
        assert count_loaded("C5RQ") == 1
        assert ld.stats.records_rejected_row_level == 1
        assert ld.stats.records_accepted_clean == 1
        assert ld.stats.reconciles()

    def test_a_rejected_record_is_never_silently_dropped(
        self, conn, run_id
    ) -> None:
        """Its count and amount are both reported."""
        bad = ConvertedRow(
            values=tuple(
                v
                for v in synthetic_row(
                    "C5DROP01", amount="25.00"
                ).values
                if v.canonical_name != "company_code"
            )
            + (
                val(
                    "company_code",
                    None,
                    status=ValueStatus.ABSENT,
                    absence=AbsenceKind.EMPTY_STRING,
                ),
            ),
            source_line=1,
        )
        ld = loader(run_id)
        ld.load(conn, [bad], checkpoint(run_id))
        assert ld.stats.records_discovered == 1
        assert ld.stats.records_rejected_row_level == 1
        assert ld.stats.amount_total_rejected == Decimal("25.00")
        assert ld.stats.by_reason
        assert ld.stats.reconciles()


class TestAtomicBatchPersistence:
    def test_a_failed_batch_leaves_no_rows_and_no_checkpoint(
        self, conn, run_id
    ) -> None:
        """Owner §7: if any required operation fails, roll back the
        entire batch, and a checkpoint must never advance before its
        records are committed.

        Failure is injected by violating the `fiscal_period_range`
        CHECK - a real constraint violation raised by PostgreSQL at the
        transfer step, not a patched return value.

        It used to be injected with a duplicate primary key. Migration
        `0021` removed that primary key deliberately, because a
        uniqueness constraint over business columns made legitimate
        historical duplicates unstorable (owner §8). A CHECK on a value
        domain is the right replacement: it is a constraint the archive
        genuinely must satisfy, so no future correctness fix will need
        to remove it, and it cannot be misread as an assumption that a
        business key identifies one record.
        """
        ld = loader(run_id)
        cp = checkpoint(run_id)
        rows = [
            synthetic_row("C5ATOM01", item=1),
            synthetic_row("C5ATOM02", item=1),
            # period 99 violates CHECK (fiscal_period BETWEEN 1 AND 16)
            synthetic_row("C5ATOM03", item=1, fiscal_period=99),
        ]
        # The project's `transaction` helper maps a driver error to an
        # AppError so callers never see a raw driver exception; DB_007
        # is the data-conflict category.
        from app.errors.taxonomy import AppError

        with pytest.raises(AppError) as exc:
            ld.load(conn, rows, cp)
        assert "DB_007" in str(exc.value)

        # Verify PERSISTED STATE, not the return value.
        assert count_loaded("C5ATOM") == 0
        assert cp.records_committed == 0
        assert cp.batches_committed == 0
        assert cp.state is LoadState.FAILED

    def test_an_earlier_batch_survives_a_later_failure(
        self, conn, run_id
    ) -> None:
        """Batch atomicity is per batch: a committed batch stays
        committed, and the checkpoint records exactly it."""
        ld = loader(run_id, batch_size=2)
        cp = checkpoint(run_id)
        from app.errors.taxonomy import AppError

        rows = [
            synthetic_row("C5SEQ001", item=1),
            synthetic_row("C5SEQ002", item=1),
            synthetic_row("C5SEQ003", item=1),
            # batch 2 violates the fiscal_period CHECK. See the note on
            # test_a_failed_batch_leaves_no_rows_and_no_checkpoint for
            # why this is no longer a duplicate key.
            synthetic_row("C5SEQ004", item=1, fiscal_period=0),
        ]
        with pytest.raises(AppError, match="DB_007"):
            ld.load(conn, rows, cp)
        assert count_loaded("C5SEQ") == 2
        assert cp.records_committed == 2
        assert cp.batches_committed == 1

    def test_the_connection_is_usable_after_a_failed_batch(
        self, conn, run_id
    ) -> None:
        """A connection left inside an aborted transaction poisons the
        next borrower."""
        from app.errors.taxonomy import AppError

        ld = loader(run_id)
        with pytest.raises(AppError, match="DB_007"):
            ld.load(
                conn,
                [
                    synthetic_row("C5CONN01", item=1),
                    synthetic_row("C5CONN02", item=1, fiscal_period=17),
                ],
                checkpoint(run_id),
            )
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            assert cur.fetchone()[0] == 1


class TestResumeFromALogicalCheckpoint:
    def test_a_resumed_load_neither_skips_nor_duplicates(
        self, conn, run_id
    ) -> None:
        """Owner §10: demonstrate no missing or duplicated records."""
        all_rows = [
            synthetic_row(f"C5RES{i:03d}") for i in range(10)
        ]
        ld1 = loader(run_id, batch_size=4)
        cp = checkpoint(run_id)
        ld1.load(conn, all_rows[:4], cp)
        assert cp.records_committed == 4
        assert count_loaded("C5RES") == 4

        # Resume: same identity, continue from the logical position.
        # A partially-loaded run is INTERRUPTED, not LOADED.
        cp.state = LoadState.INTERRUPTED
        cp.may_resume_from(
            fingerprint="sha256:fixture", mapping_version="map-c5-test"
        )
        ld2 = loader(run_id, batch_size=4)
        ld2.load(
            conn,
            all_rows[cp.records_committed :],
            cp,
            skip_records=cp.records_committed,
        )
        assert count_loaded("C5RES") == 10
        assert cp.records_committed == 10

    def test_a_changed_layout_refuses_to_resume(
        self, conn, run_id
    ) -> None:
        ld = loader(run_id, batch_size=2)
        cp = checkpoint(run_id)
        ld.load(conn, [synthetic_row("C5CHG001")], cp)
        # A COMPLETED run is LOADED, which is not resumable at all. The
        # layout check applies to a run that was interrupted mid-flight.
        cp.state = LoadState.INTERRUPTED
        with pytest.raises(LoadError, match="source layout changed"):
            cp.may_resume_from(
                fingerprint="sha256:DIFFERENT",
                mapping_version="map-c5-test",
            )

    def test_a_changed_mapping_version_refuses_to_resume(
        self, conn, run_id
    ) -> None:
        ld = loader(run_id, batch_size=2)
        cp = checkpoint(run_id)
        ld.load(conn, [synthetic_row("C5CHG002")], cp)
        cp.state = LoadState.INTERRUPTED
        with pytest.raises(LoadError, match="mapping version changed"):
            cp.may_resume_from(
                fingerprint="sha256:fixture",
                mapping_version="map-DIFFERENT",
            )


class TestCancellation:
    def test_cancelling_stops_the_load_and_marks_it_interrupted(
        self, conn, run_id
    ) -> None:
        from app.importer.loading import CancelledError

        ld = loader(run_id, batch_size=2)
        cp = checkpoint(run_id)
        rows = [synthetic_row(f"C5CAN{i:03d}") for i in range(10)]

        def stream():
            for n, r in enumerate(rows):
                if n == 4:
                    ld.token.cancel()
                yield r

        with pytest.raises(CancelledError):
            ld.load(conn, stream(), cp)

        assert cp.state is LoadState.INTERRUPTED
        # Whole batches only: nothing half-written.
        assert count_loaded("C5CAN") == cp.records_committed
        assert cp.records_committed % 2 == 0


class TestStagingIsolation:
    def test_staging_is_unlogged(self, conn, run_id) -> None:
        """Measured WAL saving, and the reason staging is rebuilt rather
        than recovered."""
        ld = loader(run_id)
        ld.load(conn, [synthetic_row("C5STG001")], checkpoint(run_id))
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT relpersistence FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'sap_staging' AND c.relname = %s",
                (make_target(run_id).staging_table,),
            )
            row = cur.fetchone()
        assert row is not None, "staging table was not created"
        assert row[0] == "u", "staging table should be UNLOGGED"

    def test_staging_is_truncated_between_batches(
        self, conn, run_id
    ) -> None:
        """Otherwise batch 2 would re-transfer batch 1's rows and
        duplicate every record."""
        ld = loader(run_id, batch_size=2)
        ld.load(
            conn,
            [synthetic_row(f"C5TRN{i:03d}") for i in range(6)],
            checkpoint(run_id),
        )
        assert count_loaded("C5TRN") == 6
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                f'SELECT count(*) FROM sap_staging.'
                f'"{make_target(run_id).staging_table}"'
            )
            assert int(cur.fetchone()[0]) == 2


class TestPolicyIsValidatedAgainstTheLiveSchema:
    """Regression for a defect found by execution, 2026-12-05.

    A `FieldPolicy` declaring `null_substitution_permitted=True` for
    `document_date` passed every unit test, then failed mid-COPY:

        null value in column "document_date" violates not-null
        constraint

    A promised field-level quarantine on a NOT NULL column is really a
    row-level rejection discovered after the batch is encoded - and it
    aborts the WHOLE batch, so one bad optional date would reject
    thousands of sound records.
    """

    def test_null_substitution_on_a_not_null_column_is_refused(
        self, conn, run_id
    ) -> None:
        t = make_target(run_id)
        bad = [
            p
            for p in policies()
            if p.physical_column != "document_date"
        ] + [
            FieldPolicy(
                BID["document_date"],
                "document_date",
                FieldCriticality.OPTIONAL,
                null_substitution_permitted=True,
            )
        ]
        ld = CopyLoader(
            t,
            RowPlanner(t, bad),
            database=TEST_DB,
        )
        with pytest.raises(LoadError, match="NOT NULL"), conn.cursor() as cur:
            ld.prepare(cur)
        conn.rollback()

    def test_the_refusal_names_the_safe_remedies(self, conn, run_id) -> None:
        """Never "drop the constraint to make the load pass"."""
        t = make_target(run_id)
        bad = [
            p
            for p in policies()
            if p.physical_column != "document_date"
        ] + [
            FieldPolicy(
                BID["document_date"],
                "document_date",
                FieldCriticality.OPTIONAL,
                null_substitution_permitted=True,
            )
        ]
        ld = CopyLoader(t, RowPlanner(t, bad), database=TEST_DB)
        with pytest.raises(LoadError) as exc, conn.cursor() as cur:
            ld.prepare(cur)
        msg = str(exc.value)
        assert "criticality ROW" in msg
        assert "never drop the constraint" in msg
        conn.rollback()

    def test_document_date_is_actually_not_null_in_this_schema(
        self,
    ) -> None:
        """Pins the fact the guard depends on. If a future migration
        makes it nullable, this fails and the policy can be revisited
        deliberately."""
        with psycopg.connect(DSN, autocommit=True) as c, c.cursor() as cur:
            cur.execute(
                "SELECT column_name, is_nullable FROM "
                "information_schema.columns WHERE "
                "table_schema='sap_synthetic' AND "
                "table_name='fbl1n_line_item_synthetic' AND "
                "column_name IN ('document_date','clearing_date')"
            )
            got = dict(cur.fetchall())
        assert got["document_date"] == "NO"
        assert got["clearing_date"] == "YES"

    def test_a_policy_for_a_nonexistent_column_is_refused(
        self, conn, run_id
    ) -> None:
        t = LoadTarget(
            schema="sap_synthetic",
            table="fbl1n_line_item_synthetic",
            staging_schema="sap_staging",
            columns=("company_code", "no_such_column"),
            dataset_version_id="d",
            mapping_version="m",
            source_file_id="f",
            import_run_id=run_id,
        )
        pol = [
            FieldPolicy(
                1, "company_code", FieldCriticality.AUTHORIZATION
            ),
            FieldPolicy(2, "no_such_column", FieldCriticality.OPTIONAL),
        ]
        ld = CopyLoader(t, RowPlanner(t, pol), database=TEST_DB)
        with pytest.raises(LoadError, match="not a column"), conn.cursor() as cur:
            ld.prepare(cur)
        conn.rollback()
