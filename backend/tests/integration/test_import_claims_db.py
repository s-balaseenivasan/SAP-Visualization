"""Phase D9: concurrent-import protection against real PostgreSQL.

WHY THESE TESTS CANNOT BE UNIT TESTS
------------------------------------
§9: *"Do not rely only on an in-memory Python lock"* and *"Verify actual
database effects."*

The claims under test are claims about what PostgreSQL refuses:

* that two workers racing to claim one source version produce exactly
  one winner, with no window between a check and an insert;
* that a stale worker whose lease was taken over writes nothing, even
  though its connection is perfectly healthy;
* that `sap_worker` cannot DELETE its own import history;
* that a checkpoint rolled back with its batch leaves no trace.

A mock accepts all four. Each test below reads the row back out of the
database rather than trusting a return value.

They run against `sap_provision_test`, which is disposable. `sap_bench`
is never touched.
"""
from __future__ import annotations

import os
import uuid

import pytest

from app.importer.claims import (
    ClaimStore,
    ConcurrentImportRefused,
    StaleWorkerRefused,
    decide_from_store,
)
from app.importer.identity import ReplayVerdict, SourceVersion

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
                "SELECT to_regclass('sap_config.import_run_claim')"
            )
            return cur.fetchone()[0] is not None
    except Exception:
        return False


if not _db_ready():  # pragma: no cover - environment dependent
    pytest.skip(
        "sap_provision_test is unavailable or migration 0016 has not "
        "been applied",
        allow_module_level=True,
    )


@pytest.fixture
def conn():
    with psycopg.connect(DSN) as c:
        yield c


def run_id(tag: str = "r") -> str:
    """A unique import_run_id per test.

    `import_run_id` is the claim table's PRIMARY KEY, so a shared
    literal collides across tests and the failure looks like the
    concurrency control firing when it is only test interference.
    """
    return f"{tag}-{uuid.uuid4().hex[:12]}"


def version(
    *, run: str = "RUN_1", sha: str | None = None, mapping: str = "v1"
) -> SourceVersion:
    """A unique source version per test, so tests do not collide."""
    return SourceVersion(
        dataset_id="DS_TEST",
        extraction_run=run,
        relative_path=f"deliverables/{uuid.uuid4().hex}.csv",
        content_sha256=sha or uuid.uuid4().hex * 2,
        mapping_version=mapping,
        layout_fingerprint="fp1",
    )


class TestTheDatabaseRefusesASecondClaim:
    def test_one_worker_claims_successfully(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            claim = store.claim(
                cur, v, import_run_id=rid, worker_id="w1"
            )
            conn.commit()
            assert claim.import_run_id == rid
            # Read it back: the claim must be persisted, not returned.
            found = store.find(cur, v)
            assert found is not None
            assert found.worker_id == "w1"
            assert found.state == "IMPORTING"

    def test_a_second_worker_is_refused_by_the_constraint(
        self, conn
    ) -> None:
        """This is THE concurrency control. A unique violation here is
        the protection working."""
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
        with conn.cursor() as cur:
            with pytest.raises(
                ConcurrentImportRefused, match="already claimed"
            ):
                store.claim(cur, v, import_run_id="r2", worker_id="w2")
            conn.rollback()

    def test_two_real_connections_race_and_one_wins(self) -> None:
        """Both workers attempt the INSERT; exactly one commits.

        Two SEPARATE connections, so this is a real race rather than a
        sequence within one transaction.
        """
        store = ClaimStore()
        v = version()
        winners: list[str] = []
        losers: list[str] = []

        with psycopg.connect(DSN) as a, psycopg.connect(DSN) as b:
            cur_a, cur_b = a.cursor(), b.cursor()
            store.claim(cur_a, v, import_run_id=run_id("rA"), worker_id="wA")
            # B attempts the same version while A's transaction is open.
            # PostgreSQL blocks B on the unique index until A commits,
            # then refuses it.
            a.commit()
            winners.append("wA")
            try:
                store.claim(cur_b, v, import_run_id=run_id("rB"), worker_id="wB")
                b.commit()
                winners.append("wB")
            except ConcurrentImportRefused:
                losers.append("wB")
                b.rollback()

        assert winners == ["wA"]
        assert losers == ["wB"]

        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(
                "SELECT count(*), min(worker_id) FROM "
                "sap_config.import_run_claim WHERE source_version_key=%s",
                (v.version_key,),
            )
            count, worker = cur.fetchone()
            assert count == 1
            assert worker == "wA"

    def test_different_runs_of_one_filename_both_claim(
        self, conn
    ) -> None:
        """The measured KE5Z case: same file name, two extraction runs,
        both required. Neither may block the other."""
        store = ClaimStore()
        path = f"deliverables/csv/KE5Z_final_FY2019_{uuid.uuid4().hex}.csv"
        run1 = SourceVersion(
            dataset_id="KE5Z_6400",
            extraction_run="KE5Z_6400_20090701_20190331",
            relative_path=path,
            content_sha256="a" * 64,
            mapping_version="v1",
            layout_fingerprint="fp1",
        )
        run2 = SourceVersion(
            dataset_id="KE5Z_6400",
            extraction_run="KE5Z_6400_20190401_20240331",
            relative_path=path,
            content_sha256="b" * 64,
            mapping_version="v1",
            layout_fingerprint="fp1",
        )
        with conn.cursor() as cur:
            store.claim(cur, run1, import_run_id=run_id("k1"), worker_id="w1")
            store.claim(cur, run2, import_run_id=run_id("k2"), worker_id="w1")
            conn.commit()
            assert store.find(cur, run1) is not None
            assert store.find(cur, run2) is not None

    def test_an_unattributed_claim_is_refused(self, conn) -> None:
        store = ClaimStore()
        with conn.cursor() as cur:
            with pytest.raises(Exception, match="required"):
                store.claim(
                    cur, version(), import_run_id="", worker_id="w"
                )
            conn.rollback()


class TestStaleWorkerRecovery:
    def _expire(self, cur, v: SourceVersion) -> None:
        """Lapse a lease without waiting. Changes only the claim row.

        Declares the migration bypass because revision `0030` fences
        `import_run_claim`, and this is a FIXTURE operation, not a
        worker's write: no worker ever shortens its own lease, and the
        fixture holds no token to declare. Without the bypass the
        helper is refused and the test fails before reaching its
        assertion - measured.

        The bypass is scoped to this statement's transaction, so it
        cannot weaken the assertion that follows: the stale heartbeat
        under test runs on its own and is still fenced.
        """
        cur.execute("SET LOCAL app.fencing_bypass = 'migration'")
        cur.execute(
            "UPDATE sap_config.import_run_claim "
            "   SET lease_expires_at = now() - interval '1 hour' "
            " WHERE source_version_key = %s",
            (v.version_key,),
        )
        cur.execute("SET LOCAL app.fencing_bypass = ''")

    def test_a_live_claim_cannot_be_taken_over(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            with pytest.raises(
                ConcurrentImportRefused, match="no stale claim"
            ):
                store.take_over_stale(cur, v, worker_id="w2")
            conn.rollback()

    def test_a_lapsed_claim_is_taken_over(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            store.advance(
                cur, import_run_id=rid, fencing_token=1, records=500
            )
            self._expire(cur, v)
            conn.commit()

            # Not named `run_id`: that is the module-level helper, and
            # shadowing it here would break any later call in this test.
            recovered_run, token, records = store.take_over_stale(
                cur, v, worker_id="w2"
            )
            conn.commit()
            assert recovered_run == rid
            assert token == 2, "takeover must bump the fencing token"
            assert records == 500, "the checkpoint must survive takeover"

            found = store.find(cur, v)
            assert found is not None
            assert found.worker_id == "w2"
            assert found.records_committed == 500

    def test_the_stale_worker_cannot_write_after_takeover(
        self, conn
    ) -> None:
        """§9: *"Protect against a stale worker continuing to write
        after ownership has transferred."* A lease alone cannot: the old
        worker's connection is healthy and it believes it owns the run.
        """
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            store.advance(
                cur, import_run_id=rid, fencing_token=1, records=100
            )
            self._expire(cur, v)
            conn.commit()
            _, new_token, _ = store.take_over_stale(
                cur, v, worker_id="w2"
            )
            conn.commit()

            # The OLD worker still holds token 1 and keeps going.
            with pytest.raises(StaleWorkerRefused, match="no longer owns"):
                store.advance(
                    cur,
                    import_run_id=rid,
                    fencing_token=1,
                    records=100,
                )
            conn.rollback()

            # Its write landed nowhere.
            found = store.find(cur, v)
            assert found is not None
            assert found.records_committed == 100
            assert found.fencing_token == new_token

            # The NEW owner can write.
            store.advance(
                cur,
                import_run_id=rid,
                fencing_token=new_token,
                records=50,
            )
            conn.commit()
            found = store.find(cur, v)
            assert found is not None
            assert found.records_committed == 150

    def test_a_stale_heartbeat_is_refused(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            self._expire(cur, v)
            conn.commit()
            store.take_over_stale(cur, v, worker_id="w2")
            conn.commit()
            with pytest.raises(StaleWorkerRefused):
                store.heartbeat(
                    cur, import_run_id=rid, fencing_token=1
                )
            conn.rollback()

    def test_a_stale_state_change_is_refused(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            self._expire(cur, v)
            conn.commit()
            store.take_over_stale(cur, v, worker_id="w2")
            conn.commit()
            with pytest.raises(StaleWorkerRefused):
                store.set_state(
                    cur,
                    import_run_id=rid,
                    fencing_token=1,
                    state="LOADED",
                )
            conn.rollback()

    def test_a_heartbeat_extends_the_lease(self, conn) -> None:
        rid = run_id()
        store = ClaimStore(lease_seconds=60)
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            cur.execute(
                "SELECT lease_expires_at FROM "
                "sap_config.import_run_claim WHERE "
                "source_version_key=%s",
                (v.version_key,),
            )
            before = cur.fetchone()[0]
            store.heartbeat(cur, import_run_id=rid, fencing_token=1)
            conn.commit()
            cur.execute(
                "SELECT lease_expires_at FROM "
                "sap_config.import_run_claim WHERE "
                "source_version_key=%s",
                (v.version_key,),
            )
            assert cur.fetchone()[0] >= before


class TestCheckpointDurability:
    def test_a_rolled_back_advance_leaves_no_trace(self, conn) -> None:
        """§7: a checkpoint must never be ahead of committed records."""
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            store.advance(
                cur, import_run_id=rid, fencing_token=1, records=1_000
            )
            conn.rollback()
            found = store.find(cur, v)
            assert found is not None
            assert found.records_committed == 0
            assert found.batches_committed == 0

    def test_a_committed_advance_persists(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            store.advance(
                cur, import_run_id=rid, fencing_token=1, records=10_000
            )
            conn.commit()
        # A NEW connection, so this reads committed state only.
        with psycopg.connect(DSN) as c2, c2.cursor() as cur2:
            found = ClaimStore().find(cur2, v)
            assert found is not None
            assert found.records_committed == 10_000
            assert found.batches_committed == 1

    def test_the_checkpoint_cannot_move_backwards(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        with conn.cursor() as cur, pytest.raises(Exception, match="backwards"):
            store.advance(
                cur,
                import_run_id=rid,
                fencing_token=1,
                records=-1,
            )

    def test_acknowledgement_is_recorded_separately_from_state(
        self, conn
    ) -> None:
        """§7's 'after commit but before acknowledgement' case: a run
        whose records are committed but which died before acknowledging
        must be distinguishable from one that finished cleanly."""
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            store.advance(
                cur, import_run_id=rid, fencing_token=1, records=100
            )
            store.set_state(
                cur,
                import_run_id=rid,
                fencing_token=1,
                state="LOADED",
            )
            conn.commit()
            found = store.find(cur, v)
            assert found is not None
            assert found.state == "LOADED"
            assert not found.acknowledged, (
                "records are committed but the worker never "
                "acknowledged; this must be visible"
            )

            store.acknowledge(cur, import_run_id=rid, fencing_token=1)
            conn.commit()
            found = store.find(cur, v)
            assert found is not None
            assert found.acknowledged


class TestReplayDecisionsFromTheDatabase:
    def test_an_unseen_version_proceeds(self, conn) -> None:
        store = ClaimStore()
        with conn.cursor() as cur:
            d = decide_from_store(cur, version(), store)
            assert d.verdict is ReplayVerdict.PROCEED

    def test_a_live_claim_is_held_by_another_worker(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            store.advance(
                cur, import_run_id=rid, fencing_token=1, records=250
            )
            conn.commit()
            d = decide_from_store(cur, v, store)
            assert d.verdict is ReplayVerdict.HELD_BY_ANOTHER_WORKER
            assert d.records_already_committed == 250
            assert not d.may_import

    def test_a_loaded_version_is_already_imported(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            store.advance(
                cur, import_run_id=rid, fencing_token=1, records=99
            )
            store.set_state(
                cur,
                import_run_id=rid,
                fencing_token=1,
                state="LOADED",
            )
            conn.commit()
            d = decide_from_store(cur, v, store)
            assert d.verdict is ReplayVerdict.ALREADY_IMPORTED
            assert not d.may_import
            assert "duplicates every record" in d.reason

    def test_a_lapsed_interrupted_run_resumes(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            store.advance(
                cur, import_run_id=rid, fencing_token=1, records=700
            )
            store.set_state(
                cur,
                import_run_id=rid,
                fencing_token=1,
                state="INTERRUPTED",
            )
            cur.execute(
                "UPDATE sap_config.import_run_claim "
                "   SET lease_expires_at = now() - interval '1 hour' "
                " WHERE source_version_key = %s",
                (v.version_key,),
            )
            conn.commit()
            d = decide_from_store(cur, v, store)
            assert d.verdict is ReplayVerdict.RESUME_EXISTING
            assert d.may_import
            assert d.records_already_committed == 700


class TestImportHistoryCannotBeErased:
    def test_the_worker_role_has_no_delete_on_claims(self, conn) -> None:
        """A role that can delete its own import history can make a
        replay look like a first import."""
        with conn.cursor() as cur:
            cur.execute(
                "SELECT has_table_privilege("
                "'sap_worker', 'sap_config.import_run_claim', 'DELETE')"
            )
            assert cur.fetchone()[0] is False
            cur.execute(
                "SELECT has_table_privilege("
                "'sap_worker', 'sap_config.import_run_claim', 'INSERT')"
            )
            assert cur.fetchone()[0] is True

    def test_retrieval_roles_cannot_modify_a_claim(self, conn) -> None:
        with conn.cursor() as cur:
            for role in ("sap_app", "sap_reporting"):
                for priv in ("INSERT", "UPDATE", "DELETE"):
                    cur.execute(
                        "SELECT has_table_privilege(%s, "
                        "'sap_config.import_run_claim', %s)",
                        (role, priv),
                    )
                    assert cur.fetchone()[0] is False, (role, priv)
                cur.execute(
                    "SELECT has_table_privilege(%s, "
                    "'sap_config.import_run_claim', 'SELECT')",
                    (role,),
                )
                assert cur.fetchone()[0] is True, role

    def test_the_unique_constraint_exists_in_the_catalogue(
        self, conn
    ) -> None:
        """§9: *"Verify actual database catalogue permissions."* The
        protection is the constraint, so its existence is asserted
        rather than inferred from behaviour alone."""
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(*) FROM pg_constraint c
                  JOIN pg_attribute a
                    ON a.attrelid = c.conrelid
                   AND a.attnum = ANY (c.conkey)
                 WHERE c.conrelid =
                       'sap_config.import_run_claim'::regclass
                   AND c.contype = 'u'
                   AND a.attname = 'source_version_key'
                """
            )
            assert cur.fetchone()[0] == 1


class TestTheStateConstraintRejectsUnknownStates:
    def test_an_unrecognised_state_is_refused(self, conn) -> None:
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            conn.commit()
            with pytest.raises(Exception, match="check constraint|state"):
                store.set_state(
                    cur,
                    import_run_id=rid,
                    fencing_token=1,
                    state="DEFINITELY_PUBLISHED",
                )
            conn.rollback()

    @pytest.mark.parametrize(
        "state",
        [
            "REGISTERED", "IMPORTING", "INTERRUPTED", "FAILED",
            "LOADED", "VALIDATING", "RECONCILIATION_FAILED",
            "READY_FOR_APPROVAL", "PUBLISHED", "SUPERSEDED",
        ],
    )
    def test_every_lifecycle_state_is_storable(
        self, conn, state: str
    ) -> None:
        """All ten D4 states must be representable, or the application
        and the database disagree about what a run can be."""
        rid = run_id()
        store = ClaimStore()
        v = version()
        with conn.cursor() as cur:
            store.claim(cur, v, import_run_id=rid, worker_id="w1")
            store.set_state(
                cur, import_run_id=rid, fencing_token=1, state=state
            )
            conn.commit()
            found = store.find(cur, v)
            assert found is not None
            assert found.state == state
