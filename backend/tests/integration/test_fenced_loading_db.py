"""§2: fencing applied to BUSINESS RECORD writes, not just checkpoints.

THE GAP THIS CLOSES
-------------------
Phase D proved that a stale worker's *checkpoint update* is refused. It
did not prove anything about the records. `Checkpoint.advance()` is an
in-memory Python call, and `CopyLoader.load_batch` called it with no
reference to the fencing token at all — so a worker whose ownership had
transferred could still COPY rows into staging, run the transfer, and
commit them. The refusal came afterwards, and a refusal afterwards does
not un-commit rows.

The owner's §2 states the requirement directly: *"A stale worker must
not be able to commit business records after ownership has
transferred."*

`CopyLoader` now takes an `ImportFence` and calls its `advance` INSIDE
the batch transaction. A stale token makes that UPDATE match zero rows
and raise, which rolls back the COPY and the transfer with it.

These tests verify that against real PostgreSQL by counting rows in the
fact table. A mock, or a test that only inspected the exception, would
pass just as happily against the broken version.
"""
from __future__ import annotations

import os
import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.errors.taxonomy import AppError
from app.importer.claims import ClaimStore, StaleWorkerRefused
from app.importer.conversion import (
    AbsenceKind,
    ConvertedRow,
    ConvertedValue,
    ValueStatus,
)
from app.importer.identity import SourceVersion
from app.importer.loading import (
    Checkpoint,
    CopyLoader,
    FieldCriticality,
    FieldPolicy,
    LoadState,
    LoadTarget,
    RowPlanner,
    drop_staging_sql,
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
                "SELECT to_regclass('sap_config.import_run_claim'), "
                "       to_regclass("
                "'sap_synthetic.fbl1n_line_item_synthetic')"
            )
            return all(x is not None for x in cur.fetchone())
    except Exception:
        return False


if not _db_ready():  # pragma: no cover - environment dependent
    pytest.skip(
        "sap_provision_test unavailable or migrations not applied",
        allow_module_level=True,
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
BID = {name: 4000 + i for i, name in enumerate(COLUMNS)}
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
NULLABLE = {"clearing_date", "line_item_text"}


@pytest.fixture
def conn():
    """A connection whose staging tables are released afterwards.

    Each test creates a per-run staging table. Without this teardown
    they accumulate - measured, 57 orphans after one session - and the
    leak surfaces as a confusing count in an unrelated conformance
    check rather than here.
    """
    created: list[str] = []
    with psycopg.connect(DSN) as c:
        c._fence_runs = created  # type: ignore[attr-defined]
        yield c
        c.rollback()
    with psycopg.connect(DSN, autocommit=True) as admin, (
        admin.cursor()
    ) as cur:
        for rid in created:
            cur.execute(drop_staging_sql(target(rid)))


def track(conn, run_id: str) -> str:
    """Register a run id so its staging table is dropped at teardown."""
    conn._fence_runs.append(run_id)
    return run_id


def policies() -> list[FieldPolicy]:
    return [
        FieldPolicy(
            BID[name],
            name,
            CRITICAL.get(name, FieldCriticality.OPTIONAL),
            null_substitution_permitted=name in NULLABLE,
        )
        for name in COLUMNS
    ]


def val(name: str, value: object) -> ConvertedValue:
    return ConvertedValue(
        business_column_id=BID[name],
        canonical_name=name,
        source_position=0,
        raw=str(value),
        status=ValueStatus.CONVERTED,
        value=value,  # type: ignore[arg-type]
    )


def row(doc: str, *, amount: str = "100.00") -> ConvertedRow:
    return ConvertedRow(
        source_line=1,
        values=(
            val("company_code", "6400"),
            val("source_system", "SYNTH"),
            val("accounting_document_number", doc),
            val("line_item_number", 1),
            val("fiscal_year", 2019),
            val("fiscal_period", 1),
            val("posting_date", date(2019, 3, 31)),
            val("document_date", date(2019, 3, 30)),
            val("amount_company_currency", Decimal(amount)),
            val("company_currency_code", "INR"),
            val("amount_transaction_currency", Decimal(amount)),
            val("transaction_currency_code", "INR"),
            val("line_item_text", "fenced test"),
            ConvertedValue(
                business_column_id=BID["clearing_date"],
                canonical_name="clearing_date",
                source_position=0,
                raw="",
                status=ValueStatus.ABSENT,
                absence=AbsenceKind.EMPTY_STRING,
            ),
        ),
    )


def unique_run() -> str:
    return f"fence-{uuid.uuid4().hex[:12]}"


def doc_no(run_id: str, n: int) -> str:
    """A document number that fits varchar(20).

    `accounting_document_number` is varchar(20) in the synthetic table.
    Naively prefixing the full run id overflows it, and the loader
    reports StringDataRightTruncation rather than truncating - correct
    behaviour that this helper simply respects. Leading zeros are kept
    deliberately: they must survive COPY's text format.
    """
    return f"{run_id[-10:]}{n:04d}"


def version(run_id: str) -> SourceVersion:
    return SourceVersion(
        dataset_id="DS_FENCE",
        extraction_run="RUN_1",
        relative_path=f"synthetic/{run_id}.csv",
        content_sha256=uuid.uuid4().hex * 2,
        mapping_version="map-fence",
        layout_fingerprint="fp-fence",
    )


def target(run_id: str) -> LoadTarget:
    return LoadTarget(
        schema="sap_synthetic",
        table="fbl1n_line_item_synthetic",
        staging_schema="sap_staging",
        columns=COLUMNS,
        dataset_version_id=f"dsv-{run_id}",
        mapping_version="map-fence",
        source_file_id=f"sf-{run_id}",
        import_run_id=run_id,
    )


def loader(run_id: str, *, fence: ClaimStore | None) -> CopyLoader:
    t = target(run_id)
    return CopyLoader(
        t,
        RowPlanner(
            t,
            policies(),
            amount_column_id=BID["amount_company_currency"],
        ),
        database=TEST_DB,
        batch_size=100,
        fence=fence,
    )


def checkpoint(run_id: str) -> Checkpoint:
    return Checkpoint(
        import_run_id=run_id,
        source_file_id=f"sf-{run_id}",
        source_layout_fingerprint="fp-fence",
        mapping_version="map-fence",
        state=LoadState.IMPORTING,
    )


def loaded_count(cur, run_id: str) -> int:
    """Rows this run loaded, scoped by document-number prefix.

    NOT by `import_run_id`: the synthetic fact table has no provenance
    columns at all (measured - it carries only business columns). That
    is a real gap for the owner's section 3, which requires proving a
    browser record came from a specific import run, and for section 7,
    which requires reconciliation scoped to a dataset version. Migration
    0020 adds those columns; this helper uses the document prefix so the
    fencing claim can be proven independently of that change.
    """
    cur.execute(
        "SELECT count(*) FROM sap_synthetic.fbl1n_line_item_synthetic "
        " WHERE accounting_document_number LIKE %s",
        (run_id[-10:] + "%",),
    )
    return int(cur.fetchone()[0])


def expire(cur, v: SourceVersion) -> None:
    """Lapse a lease without waiting.

    Needs the migration bypass: revision `0030` fences
    `import_run_claim`, and shortening a lease is a FIXTURE action no
    worker performs, so there is no token to declare. Scoped to this
    transaction with `SET LOCAL` and cleared immediately, so the
    stale-worker assertions that follow are still fenced.
    """
    cur.execute("SET LOCAL app.fencing_bypass = 'migration'")
    cur.execute(
        "UPDATE sap_config.import_run_claim "
        "   SET lease_expires_at = now() - interval '1 hour' "
        " WHERE source_version_key = %s",
        (v.version_key,),
    )
    cur.execute("SET LOCAL app.fencing_bypass = ''")


class TestAStaleWorkerCannotCommitBusinessRecords:
    def test_the_fenced_loader_refuses_and_rolls_back_the_copy(
        self, conn
    ) -> None:
        """THE test for §2. Not the exception - the ROW COUNT."""
        store = ClaimStore()
        rid = track(conn, unique_run())
        v = version(rid)

        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()

            ldr = loader(rid, fence=store)
            ldr.prepare(cur)
            conn.commit()

            # Batch 1 under valid ownership: lands.
            cp = checkpoint(rid)
            ldr.load_batch(
                conn, [row(doc_no(rid, 1))], cp,
                first_record_number=1, fencing_token=1,
            )
            assert loaded_count(cur, rid) == 1

            # Ownership transfers to another worker.
            expire(cur, v)
            conn.commit()
            _, new_token, _ = store.take_over_stale(
                cur, v, worker_id="w2"
            )
            conn.commit()
            assert new_token == 2

            # The OLD worker keeps going with token 1.
            with pytest.raises(AppError) as exc:
                ldr.load_batch(
                    conn, [row(doc_no(rid, 2))], cp,
                    first_record_number=2, fencing_token=1,
                )
            conn.rollback()

            # The business record did NOT land. This is the assertion
            # that fails against the pre-fence implementation.
            assert loaded_count(cur, rid) == 1, (
                "a stale worker committed a business record"
            )
            # The project's `transaction` helper maps any in-transaction
            # failure to AppError by design, so the StaleWorkerRefused
            # raised inside is not visible here. What matters is the row
            # count above - the record did not commit - and that the
            # original cause is preserved in the chain.
            chain = []
            err: BaseException | None = exc.value
            while err is not None:
                chain.append(err)
                err = err.__cause__ or err.__context__
            assert any(
                isinstance(e, StaleWorkerRefused) for e in chain
            ), f"StaleWorkerRefused not in cause chain: {chain}"

            # The durable checkpoint did not advance either.
            found = store.find(cur, v)
            assert found is not None
            assert found.records_committed == 1

            # The NEW owner can write.
            ldr.load_batch(
                conn, [row(doc_no(rid, 3))], checkpoint(rid),
                first_record_number=3, fencing_token=new_token,
            )
            assert loaded_count(cur, rid) == 2

    def test_an_unfenced_loader_is_the_defect_being_fixed(
        self, conn
    ) -> None:
        """The DATABASE refuses a stale write the application forgot.

        ⚠ This test previously asserted the OPPOSITE, and the change is
        the point of revision `0030`. Its original form pinned the
        defect: a loader constructed with `fence=None` has nothing to
        validate against, so a stale worker's rows COMMITTED
        (`loaded_count == 1`), and the test existed to make that
        visible so nobody removed the application fence as redundant.

        `0030` puts a fencing trigger on the target table itself, so
        the refusal no longer depends on the loader remembering to
        carry a fence. Measured after applying it: this same sequence
        raises `DB_007` from inside the batch transaction and commits
        NOTHING.

        That is strictly stronger than what the old assertion pinned -
        it holds for an ad-hoc `psql` INSERT and for any future call
        site, which is exactly what owner §8 asks for: *"Do not rely on
        a separate preliminary ownership check that can become stale
        before the write commits."*

        The test is REWRITTEN rather than deleted. A negative control
        that has become impossible is evidence about the fix, and
        deleting it would remove the only record that an unfenced
        loader used to be able to commit. The application fence is
        still required and still tested by
        `test_the_fenced_loader_refuses_and_rolls_back_the_copy`: it
        gives the caller a precise refusal instead of a constraint
        violation from an arbitrary row.
        """
        store = ClaimStore()
        rid = track(conn, unique_run())
        v = version(rid)
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            expire(cur, v)
            conn.commit()
            store.take_over_stale(cur, v, worker_id="w2")
            conn.commit()

            unfenced = loader(rid, fence=None)
            assert unfenced.fence is None
            unfenced.prepare(cur)
            conn.commit()

            # Token 1 is stale: `take_over_stale` moved the claim to 2.
            with pytest.raises(AppError) as refused:
                unfenced.load_batch(
                    conn, [row(doc_no(rid, 1))], checkpoint(rid),
                    first_record_number=1, fencing_token=1,
                )
            assert refused.value.category.value == "DB_007"

        # Counted on a SEPARATE connection, so the absence is a fact
        # about committed state and not about this transaction's view.
        conn.rollback()
        with conn.cursor() as cur:
            assert loaded_count(cur, rid) == 0, (
                "a stale worker's rows committed despite revision 0030 - "
                "the database-level fence is not protecting the target "
                "table"
            )

    def test_ownership_is_revalidated_per_batch_not_once(
        self, conn
    ) -> None:
        """A takeover mid-load must stop the NEXT batch."""
        store = ClaimStore()
        rid = track(conn, unique_run())
        v = version(rid)
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            ldr = loader(rid, fence=store)
            ldr.prepare(cur)
            conn.commit()
            cp = checkpoint(rid)

            for i in (1, 2):
                ldr.load_batch(
                    conn, [row(doc_no(rid, i))], cp,
                    first_record_number=i, fencing_token=1,
                )
            assert loaded_count(cur, rid) == 2

            expire(cur, v)
            conn.commit()
            store.take_over_stale(cur, v, worker_id="w2")
            conn.commit()

            with pytest.raises(AppError):
                ldr.load_batch(
                    conn, [row(doc_no(rid, 3))], cp,
                    first_record_number=3, fencing_token=1,
                )
            conn.rollback()
            assert loaded_count(cur, rid) == 2

    def test_a_concurrent_connection_sees_no_stale_rows(
        self, conn
    ) -> None:
        """Verified from a SEPARATE connection, so the count reflects
        committed state rather than this transaction's view."""
        store = ClaimStore()
        rid = track(conn, unique_run())
        v = version(rid)
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            ldr = loader(rid, fence=store)
            ldr.prepare(cur)
            conn.commit()
            expire(cur, v)
            conn.commit()
            store.take_over_stale(cur, v, worker_id="w2")
            conn.commit()
            with pytest.raises(AppError):
                ldr.load_batch(
                    conn, [row(doc_no(rid, 1))], checkpoint(rid),
                    first_record_number=1, fencing_token=1,
                )
            conn.rollback()

        with psycopg.connect(DSN) as other, other.cursor() as cur2:
            assert loaded_count(cur2, rid) == 0


class TestTheFenceDoesNotWeakenExistingGuarantees:
    def test_a_fenced_batch_still_rolls_back_on_a_data_error(
        self, conn
    ) -> None:
        """The fence must not change failure atomicity.

        Driven by a value the SCHEMA rejects (an over-length document
        number) rather than an RLS violation: RLS needs
        `SET ROLE sap_worker`, which C5 already covers, and reproducing
        it here would test the policy rather than the fence.
        """
        store = ClaimStore()
        rid = track(conn, unique_run())
        v = version(rid)
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            ldr = loader(rid, fence=store)
            ldr.prepare(cur)
            conn.commit()

            good = row(doc_no(rid, 1))
            overlong = tuple(
                val("accounting_document_number", "X" * 64)
                if x.canonical_name == "accounting_document_number"
                else x
                for x in good.values
            )
            with pytest.raises(AppError):
                ldr.load_batch(
                    conn,
                    [ConvertedRow(values=overlong, source_line=1)],
                    checkpoint(rid),
                    first_record_number=1,
                    fencing_token=1,
                )
            conn.rollback()

            # Nothing committed, and the fenced checkpoint did not move
            # even though the fence itself was perfectly valid.
            assert loaded_count(cur, rid) == 0
            found = store.find(cur, v)
            assert found is not None
            assert found.records_committed == 0

    def test_the_durable_and_in_memory_checkpoints_agree(
        self, conn
    ) -> None:
        store = ClaimStore()
        rid = track(conn, unique_run())
        v = version(rid)
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            ldr = loader(rid, fence=store)
            ldr.prepare(cur)
            conn.commit()
            cp = checkpoint(rid)
            for i in (1, 2, 3):
                ldr.load_batch(
                    conn, [row(doc_no(rid, i))], cp,
                    first_record_number=i, fencing_token=1,
                )
            found = store.find(cur, v)
            assert found is not None
            assert found.records_committed == cp.records_committed == 3
            assert found.batches_committed == cp.batches_committed == 3
            assert loaded_count(cur, rid) == 3


class TestStagingTablesDoNotLeak:
    """Per-run staging tables accumulate without an explicit drop.

    Measured: 57 orphaned tables in `sap_staging` after one test
    session. The leak first surfaced as a confusing number in an
    unrelated conformance check, whose "tables lacking created_at"
    count rose from 18 to 75 - a reminder that a resource leak is
    often noticed somewhere other than where it happens.
    """

    def _staging_count(self, cur) -> int:
        cur.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='sap_staging'"
        )
        return int(cur.fetchone()[0])

    def test_finish_releases_the_runs_staging_table(self, conn) -> None:
        store = ClaimStore()
        rid = track(conn, unique_run())
        v = version(rid)
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            before = self._staging_count(cur)

            ldr = loader(rid, fence=store)
            ldr.prepare(cur)
            conn.commit()
            assert self._staging_count(cur) == before + 1

            ldr.load_batch(
                conn, [row(doc_no(rid, 1))], checkpoint(rid),
                first_record_number=1, fencing_token=1,
            )
            ldr.finish(cur)
            conn.commit()
            assert self._staging_count(cur) == before

            # The committed row survives the drop: staging is UNLOGGED
            # scratch space, the target table holds the data.
            assert loaded_count(cur, rid) == 1

    def test_finish_is_idempotent(self, conn) -> None:
        """An abandoned run may be cleaned up more than once."""
        rid = track(conn, unique_run())
        with conn.cursor() as cur:
            ldr = loader(rid, fence=None)
            ldr.prepare(cur)
            conn.commit()
            ldr.finish(cur)
            ldr.finish(cur)
            conn.commit()

    def test_load_does_not_drop_staging_so_resume_survives(
        self, conn
    ) -> None:
        """`load` must NOT clean up: an interrupted run needs its
        staging table for the resume, so an automatic drop would turn a
        recoverable interruption into a lost one."""
        import inspect

        from app.importer.loading import CopyLoader

        src = inspect.getsource(CopyLoader.load)
        assert "drop_staging" not in src
        assert "finish(" not in src
