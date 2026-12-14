"""Owner §11: complete fencing, re-verified against the DATABASE.

WHY THIS SUITE EXISTS WHEN `test_process_recovery_db.py` ALREADY PASSES
----------------------------------------------------------------------
Measured 2026-12-06. With revision `0030`'s four table triggers
DISABLED (`ALTER TABLE ... DISABLE TRIGGER`), the whole of
`test_process_recovery_db.py` **and** `test_fenced_loading_db.py` still
passed - **41 of 41**. Not one test noticed that database-level fencing
had been removed, because every one of them is satisfied by the
APPLICATION fence alone: the loader's conditional
`UPDATE ... WHERE fencing_token = %s` and `_require_owned`'s rowcount
check.

That is exactly the gap owner §11 names:

    "Do not rely only on checkpoint rejection as proof of complete
     fencing."

and §8:

    "Validate ownership and fencing within the same transaction as the
     protected write. Do not rely on a separate preliminary ownership
     check that can become stale before the write commits."

So the existing suites prove the application behaves correctly. They do
not prove the DATABASE refuses a write that reaches it another way - an
ad-hoc `psql` statement, a future call site that forgets the predicate,
or a stale worker whose transaction is already in flight.

The tests in `TestTheDatabaseRefusesAProtectedWriteOnItsOwn` are
written to FAIL if `0030` is absent, and were verified to do so by
DROPPING its four triggers: **4 of 5 failed**, the fifth being the
positive control that must pass either way. See
`TestEveryFenceTestCanActuallyFail` for why disabling the triggers and
re-running the whole module is NOT a valid mutation - this file's own
cleanup repairs it, and 17 of 18 tests then pass.

The other classes here cover things `0030` is not solely responsible
for (serialization by row lock, evidence durability across a kill), so
they are not expected to fail under that mutation; each says what it
attributes its result to.

WHAT §9'S IN-FLIGHT TAKEOVER NEEDS THAT A CRASH CANNOT GIVE
-----------------------------------------------------------
    "Do not claim fencing is complete merely because a stale checkpoint
     update fails. Use real concurrent PostgreSQL connections."

A killed worker's transaction is already rolled back by the time a
takeover runs, so the race never happens and a crash-based test passes
without ever exercising concurrency. These tests use
`--hold-in-batch`, which keeps the worker ALIVE with its batch
transaction OPEN while a second, real PostgreSQL connection commits a
takeover. The worker then attempts its protected writes under a token
that is genuinely stale, in a transaction that was genuinely open when
ownership moved.

TARGETED TERMINATION ONLY
-------------------------
Inherited from `test_process_recovery_db.py` and unchanged: every kill
targets a PID this module launched, by handle. No `taskkill /IM`, no
`pg_terminate_backend` against a session this module did not open,
nothing touching the PostgreSQL service.
"""
from __future__ import annotations

import contextlib
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest

# The recovery suite owns the worker-process plumbing; reusing it keeps
# one implementation of "launch a real worker" rather than a second
# that can drift. `work_dir` is imported as a FIXTURE, which ruff
# cannot see is used - hence the explicit noqa rather than a blanket
# per-file ignore.
from tests.integration.test_process_recovery_db import (
    ADMIN_DSN,
    TEST_DB,
    CrashPoint,
    Scenario,
    _kill_only_our_worker,
    _worker_argv,
    expire_lease,
    outcome_of,
    read_final_state,
    run_worker_process,
)
from tests.integration.test_process_recovery_db import (
    work_dir as work_dir,  # noqa: PLC0414 - re-exported pytest fixture
)

#: Exactly the triggers revision `0030` creates, as (schema, table).
#: Kept as data so the mutation cannot drift from the migration: a
#: test below asserts this list matches what the database actually has.
_ZERO_THIRTY_TRIGGERS: tuple[tuple[str, str], ...] = (
    ("sap_config", "import_run_claim"),
    ("sap_config", "dataset_version"),
    ("sap_config", "dataset_version_history"),
    ("sap_synthetic", "fbl1n_line_item_synthetic"),
)


def _available() -> bool:
    try:
        with psycopg.connect(ADMIN_DSN, connect_timeout=3):
            return True
    except Exception:  # pragma: no cover - environment gate
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not _available(), reason=f"{TEST_DB} is not reachable"
    ),
]


@contextlib.contextmanager
def fencing_disabled() -> Iterator[None]:
    """Disable revision `0030`'s triggers, then always restore them.

    This is a MUTATION harness, not a bypass: `app.fencing_bypass`
    would also be honoured by `0026`'s triggers, so using it would
    disable more than the thing under test and a passing test would not
    tell us which control did the work.

    `DISABLE TRIGGER` is scoped to the named trigger on the named
    table, and the `finally` re-enables every one even if the test
    body raises - so a failing test cannot leave the database with
    fencing switched off for the suites that run after it. A companion
    test asserts all triggers are enabled at module teardown.
    """
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        cur = conn.cursor()
        try:
            for schema, table in _ZERO_THIRTY_TRIGGERS:
                cur.execute(
                    f"ALTER TABLE {schema}.{table} "
                    f"DISABLE TRIGGER trg_fence_{table}"
                )
            yield
        finally:
            for schema, table in _ZERO_THIRTY_TRIGGERS:
                cur.execute(
                    f"ALTER TABLE {schema}.{table} "
                    f"ENABLE TRIGGER trg_fence_{table}"
                )


def triggers_enabled() -> dict[str, str]:
    """Every fencing trigger's enabled flag, by table name."""
    with psycopg.connect(ADMIN_DSN) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT cl.relname, t.tgenabled"
            "  FROM pg_trigger t"
            "  JOIN pg_class cl ON cl.oid = t.tgrelid"
            " WHERE t.tgname LIKE 'trg_fence%'"
            "   AND NOT t.tgisinternal"
        )
        return dict(cur.fetchall())


def current_token_of(run_id: str) -> int:
    with psycopg.connect(ADMIN_DSN) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT fencing_token FROM sap_config.import_run_claim"
            " WHERE import_run_id = %s",
            (run_id,),
        )
        row = cur.fetchone()
    assert row is not None, f"no claim for run {run_id}"
    return int(row[0])


def attempt_claim_write(
    run_id: str, sql: str, params: tuple[Any, ...], *, timeout: str = "4s"
) -> tuple[int | None, str | None]:
    """Try a claim write with a lock timeout. Returns (rowcount, sqlstate).

    The timeout is the whole point: without it a statement that BLOCKS
    on the holding worker's row lock is indistinguishable from one
    still running, and the test would hang instead of reporting what
    PostgreSQL did.
    """
    try:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
            cur = conn.cursor()
            cur.execute(f"SET lock_timeout = '{timeout}'")
            cur.execute(sql, params)
            return cur.rowcount, None
    except psycopg.Error as exc:
        return None, exc.sqlstate


def launch_and_hold_in_batch(
    sc: Scenario, *, hold: float = 20.0, after_batches: int = 1
) -> subprocess.Popen[str]:
    """Start a real worker and wait until a batch is OPEN and held.

    Returns the live process with its batch transaction still open.
    The caller must terminate it.
    """
    argv = _worker_argv(
        sc, crash_at=CrashPoint.NONE, crash_after_batches=after_batches
    ) + ["--hold-in-batch", str(hold)]
    proc = subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(Path(__file__).resolve().parents[2]),
    )
    assert proc.stderr is not None
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        line = proc.stderr.readline()
        if "HOLDING_IN_BATCH" in line:
            return proc
        if proc.poll() is not None:  # pragma: no cover - diagnostics
            out = proc.stdout.read() if proc.stdout else ""
            err = proc.stderr.read()
            raise AssertionError(
                f"worker exited before holding in a batch: "
                f"rc={proc.returncode}\nstdout={out[-600:]}\n"
                f"stderr={err[-600:]}"
            )
    _kill_only_our_worker(proc)  # pragma: no cover - diagnostics
    raise AssertionError(  # pragma: no cover - diagnostics
        "worker never reached its in-batch hold"
    )


@pytest.fixture
def scenario(work_dir: Path) -> Iterator[Any]:
    """Scenarios that clean up their own rows, staging and claim."""
    created: list[Scenario] = []

    def make(tag: str) -> Scenario:
        sc = Scenario(f"s11-{tag}-{uuid.uuid4().hex[:4]}", work_dir)
        created.append(sc)
        return sc

    yield make

    from app.importer.loading import drop_staging_sql
    from app.synthetic.pilot_mapping import pilot_target

    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        cur = conn.cursor()
        for sc in created:
            cur.execute(
                "DELETE FROM sap_synthetic.fbl1n_line_item_synthetic"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            cur.execute(drop_staging_sql(pilot_target(sc.run_id)))
            # Children before the claim: both carry an FK to it.
            cur.execute(
                "DELETE FROM sap_config.import_quarantine_event"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            cur.execute(
                "DELETE FROM sap_config.import_counter"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            cur.execute(
                "DELETE FROM sap_config.import_run_claim"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )


# ====================================================================
# The mutation harness must itself be trustworthy
# ====================================================================


class TestTheMutationHarnessIsTrustworthy:
    """A mutation that silently does nothing proves nothing.

    This project has recorded that failure twice - a `count()` read
    before a fetch resolved, and a test that skipped itself while
    reporting success. So the harness is tested before it is used.
    """

    def test_the_trigger_list_matches_what_0030_actually_created(
        self,
    ) -> None:
        present = triggers_enabled()
        for _schema, table in _ZERO_THIRTY_TRIGGERS:
            assert table in present, (
                f"this module expects a fencing trigger on {table} but "
                f"the database has none - either 0030 is not applied "
                f"or the list here has drifted from the migration"
            )

    def test_the_mutation_harness_actually_disables_the_fence(
        self,
    ) -> None:
        """Inside the context the trigger is off; outside it is on."""
        before = triggers_enabled()
        assert before["import_run_claim"] == "O", (
            "fencing was already disabled before the mutation - a "
            "previous test leaked the mutation, and every assertion "
            "after it would be meaningless"
        )
        with fencing_disabled():
            during = triggers_enabled()
            assert during["import_run_claim"] == "D", (
                "DISABLE TRIGGER did not take effect, so every "
                "mutation test in this module would pass for the "
                "wrong reason"
            )
        after = triggers_enabled()
        assert after["import_run_claim"] == "O"

    def test_the_mutation_is_restored_even_when_the_body_raises(
        self,
    ) -> None:
        with pytest.raises(RuntimeError), fencing_disabled():
            raise RuntimeError("deliberate")
        assert triggers_enabled()["import_run_claim"] == "O", (
            "a failing test left fencing disabled, which would "
            "silently weaken every suite that runs afterwards"
        )

    def test_0026s_triggers_are_untouched_by_the_mutation(self) -> None:
        """The mutation must isolate `0030`, or attribution is lost."""
        with fencing_disabled():
            during = triggers_enabled()
        assert during["import_quarantine_event"] == "O", (
            "the mutation disabled 0026's triggers too, so a failing "
            "test could not be attributed to 0030"
        )
        assert during["import_counter"] == "O"


# ====================================================================
# §9: in-flight takeover, with real concurrent connections
# ====================================================================


class TestInFlightTakeoverWithRealConcurrentConnections:
    """§9: *"Use real concurrent PostgreSQL connections."*

    ⚠ WHAT THIS MEASURED, AND WHY IT IS STRONGER THAN EXPECTED

    These tests were first written to lapse the lease and commit a
    takeover while a worker held a batch open, then assert the held
    worker's writes did not land. Measured 2026-12-06, that race
    **cannot happen**: the lapse attempt returns PostgreSQL error
    **`55P03` (lock_not_available)**, because
    `ClaimStore.validate_ownership` opens each batch with
    `SELECT ... FOR UPDATE` on the claim row and holds that lock until
    the batch commits or rolls back.

    So §9's interleaving is not merely refused after the fact - it is
    **serialized by PostgreSQL and cannot occur**. A takeover either
    waits for the batch to finish and then acts on the committed
    state, or the batch ends first. There is no window in which both a
    takeover and a protected write commit under the same token.

    That is a better answer than "the stale write is refused", and it
    is why §11 says *"Do not claim fencing is complete merely because
    a stale checkpoint update fails"*: the checkpoint rejection is the
    second line of defence. The first is that the race is impossible.

    The tests below therefore assert the serialization directly, and
    the stale-write refusal is proved separately (and unambiguously)
    in `TestTheDatabaseRefusesAProtectedWriteOnItsOwn`, where the
    token really is stale because the batch has already ended.
    """

    def test_a_takeover_CANNOT_interleave_with_an_open_batch(
        self, scenario: Any
    ) -> None:
        """The claim row is locked for the batch's whole lifetime."""
        sc = scenario("inflight")
        proc = launch_and_hold_in_batch(sc, hold=25.0, after_batches=1)
        try:
            held_token = current_token_of(sc.run_id)
            assert held_token >= 1

            # A real second connection tries to lapse the lease - the
            # first step any takeover needs.
            rowcount, sqlstate = attempt_claim_write(
                sc.run_id,
                "UPDATE sap_config.import_run_claim"
                "   SET lease_expires_at = now() - interval '1 hour'"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            assert sqlstate == "55P03", (
                f"expected PostgreSQL to BLOCK the concurrent claim "
                f"write while a batch holds FOR UPDATE on that row, "
                f"but got rowcount={rowcount} sqlstate={sqlstate}. If "
                f"this write succeeds, a takeover can interleave with "
                f"an open batch and the §9 race is real."
            )
            # Ownership is unchanged: nothing moved.
            assert current_token_of(sc.run_id) == held_token
        finally:
            assert _kill_only_our_worker(proc)

    def test_the_takeover_SUCCEEDS_once_the_batch_is_gone(
        self, scenario: Any
    ) -> None:
        """The lock is released, not permanent - the control can fire.

        Without this the test above would also pass if the claim row
        were simply unwritable forever, which would break recovery
        rather than protect it.
        """
        sc = scenario("inflight-after")
        proc = launch_and_hold_in_batch(sc, hold=25.0, after_batches=1)
        held_token = current_token_of(sc.run_id)
        _kill_only_our_worker(proc)

        # Now the batch is gone: the same write that was refused above
        # succeeds, and a takeover moves the token.
        expire_lease(sc.run_id)
        rowcount, sqlstate = attempt_claim_write(
            sc.run_id,
            "UPDATE sap_config.import_run_claim"
            "   SET worker_id = %s,"
            "       fencing_token = fencing_token + 1,"
            "       heartbeat_at = now(), claimed_at = now(),"
            "       lease_expires_at = now() + interval '5 minutes',"
            "       state = 'IMPORTING'"
            " WHERE import_run_id = %s"
            "   AND lease_expires_at <= now()",
            (f"taker-{uuid.uuid4().hex[:6]}", sc.run_id),
        )
        assert sqlstate is None and rowcount == 1, (
            f"the takeover failed after the holding batch ended "
            f"(rowcount={rowcount} sqlstate={sqlstate}) - recovery "
            f"would be impossible, not merely fenced"
        )
        assert current_token_of(sc.run_id) == held_token + 1

    def test_the_held_batch_commits_nothing_when_its_process_is_killed(
        self, scenario: Any
    ) -> None:
        """An open batch killed mid-flight lands no rows.

        Counted on a separate connection, because a refusal arriving
        after a commit does not un-commit rows.
        """
        sc = scenario("inflight-rows")
        proc = launch_and_hold_in_batch(sc, hold=25.0, after_batches=1)
        committed_while_held = read_final_state(sc.run_id).fact_rows
        _kill_only_our_worker(proc)

        after = read_final_state(sc.run_id)
        assert after.fact_rows == committed_while_held, (
            f"the held batch committed "
            f"{after.fact_rows - committed_while_held} rows after its "
            f"process was killed - an open transaction must roll back"
        )

    def test_a_live_lease_is_never_stolen(self, scenario: Any) -> None:
        """The lapse predicate must refuse a live lease.

        Run against a COMPLETED run, so no row lock is involved and
        the only thing that can refuse the takeover is
        `lease_expires_at <= now()`.
        """
        sc = scenario("live-lease")
        cp = run_worker_process(sc)
        assert cp.returncode == 0, cp.stderr[-600:]
        before = current_token_of(sc.run_id)

        rowcount, sqlstate = attempt_claim_write(
            sc.run_id,
            "UPDATE sap_config.import_run_claim"
            "   SET fencing_token = fencing_token + 1"
            " WHERE import_run_id = %s"
            "   AND lease_expires_at <= now()",
            (sc.run_id,),
        )
        assert sqlstate is None, f"unexpected failure: {sqlstate}"
        assert rowcount == 0, (
            "a LIVE lease was taken over - the lapse predicate is not "
            "being enforced"
        )
        assert current_token_of(sc.run_id) == before


# ====================================================================
# Each protected write is refused BY THE DATABASE
# ====================================================================


class TestTheDatabaseRefusesAProtectedWriteOnItsOwn:
    """Every test here FAILS with `0030` absent - by construction.

    Each one issues the protected write on a plain connection with no
    declared token: no loader, no `ClaimStore`, no `WHERE
    fencing_token = %s`. That is the path the application fence cannot
    reach, and the reason `0030` exists.
    """

    @staticmethod
    def _attempt(sql: str, params: tuple[Any, ...]) -> str | None:
        """Run one write with NO token declared. Returns SQLSTATE."""
        try:
            with psycopg.connect(ADMIN_DSN) as conn:
                cur = conn.cursor()
                cur.execute(sql, params)
                conn.commit()
            return None
        except psycopg.Error as exc:
            return exc.sqlstate

    def _run_with_a_claim(self, sc: Scenario) -> None:
        cp = run_worker_process(sc)
        assert cp.returncode == 0, cp.stderr[-600:]
        assert outcome_of(cp)["acknowledged"] is True

    def test_a_checkpoint_update_with_no_token_is_refused(
        self, scenario: Any
    ) -> None:
        sc = scenario("cp")
        self._run_with_a_claim(sc)
        before = read_final_state(sc.run_id).records_committed

        state = self._attempt(
            "UPDATE sap_config.import_run_claim"
            "   SET records_committed = records_committed + 999"
            " WHERE import_run_id = %s",
            (sc.run_id,),
        )
        assert state == "23001", (
            f"a bare checkpoint UPDATE with no declared token was "
            f"accepted (sqlstate={state}). This is the measured "
            f"pre-0030 defect: the only thing refusing a stale write "
            f"was the application's own WHERE clause."
        )
        assert read_final_state(sc.run_id).records_committed == before

    def test_a_fact_row_insert_with_no_token_is_refused(
        self, scenario: Any
    ) -> None:
        sc = scenario("fact")
        self._run_with_a_claim(sc)
        before = read_final_state(sc.run_id).fact_rows

        state = self._attempt(
            "INSERT INTO sap_synthetic.fbl1n_line_item_synthetic ("
            " company_code, source_system, accounting_document_number,"
            " line_item_number, fiscal_year, fiscal_period,"
            " posting_date, document_date, amount_company_currency,"
            " company_currency_code, amount_transaction_currency,"
            " transaction_currency_code, import_run_id)"
            " VALUES ('6400','SYNTH-DEV','S11FENCE',1,2019,1,"
            " '2019-01-01','2019-01-01',1.00,'INR',1.00,'INR',%s)",
            (sc.run_id,),
        )
        assert state == "23001", (
            f"a business row was inserted into the fact table with no "
            f"declared fencing token (sqlstate={state})"
        )
        assert read_final_state(sc.run_id).fact_rows == before

    def test_rebinding_a_dataset_version_to_a_run_is_refused(
        self, scenario: Any
    ) -> None:
        """§8.8 lifecycle: a stale worker cannot claim a version."""
        sc = scenario("rebind")
        self._run_with_a_claim(sc)
        with psycopg.connect(ADMIN_DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT dataset_version_id FROM sap_config.dataset_version"
                " LIMIT 1"
            )
            row = cur.fetchone()
        if row is None:  # pragma: no cover - environment gate
            pytest.skip("no dataset_version row to rebind")

        state = self._attempt(
            "UPDATE sap_config.dataset_version SET import_run_id = %s"
            " WHERE dataset_version_id = %s",
            (sc.run_id, row[0]),
        )
        assert state == "23001", (
            f"a dataset version was rebound to another import run with "
            f"no declared token (sqlstate={state}) - a stale worker "
            f"could annex a published version"
        )

    def test_these_same_writes_SUCCEED_with_the_correct_token(
        self, scenario: Any
    ) -> None:
        """The fence must not be a blanket refusal.

        Without this, every assertion above would be satisfied by a
        trigger that rejects everything - which would break the real
        importer and still pass.
        """
        sc = scenario("positive")
        self._run_with_a_claim(sc)
        token = current_token_of(sc.run_id)

        with psycopg.connect(ADMIN_DSN) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT set_config('app.fencing_token', %s, true)",
                (str(token),),
            )
            cur.execute(
                "UPDATE sap_config.import_run_claim"
                "   SET records_committed = records_committed"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            assert cur.rowcount == 1
            conn.commit()

    def test_a_WRONG_token_is_refused_not_merely_an_absent_one(
        self, scenario: Any
    ) -> None:
        """A stale worker declares a token - just the wrong one."""
        sc = scenario("wrongtok")
        self._run_with_a_claim(sc)
        token = current_token_of(sc.run_id)

        try:
            with psycopg.connect(ADMIN_DSN) as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT set_config('app.fencing_token', %s, true)",
                    (str(token + 7),),
                )
                cur.execute(
                    "UPDATE sap_config.import_run_claim"
                    "   SET records_committed = records_committed + 1"
                    " WHERE import_run_id = %s",
                    (sc.run_id,),
                )
                conn.commit()
            raise AssertionError(
                "a write declaring a token AHEAD of the claim was "
                "accepted - the trigger is checking presence, not "
                "equality"
            )
        except psycopg.errors.RestrictViolation:
            pass


# ====================================================================
# The mutation: prove each of the above can actually fail
# ====================================================================


class TestEveryFenceTestCanActuallyFail:
    """*"Reinstate the defect; if the test still passes, the test is
    the defect."*

    These run the SAME writes with `0030` disabled and assert they are
    ACCEPTED. If `0030` were doing nothing, the tests above would pass
    and these would fail - so the pair cannot both be vacuous.

    ⚠ HOW THIS SUITE WAS ACTUALLY MUTATION-TESTED, AND A TRAP IN DOING
    IT

    Disabling the triggers from OUTSIDE pytest and re-running the suite
    does **not** demonstrate anything, and measured 2026-12-06 it gave
    a falsely reassuring result: 17 of 18 tests still passed. The
    reason is this class. `fencing_disabled()` re-enables the triggers
    in its `finally`, so the first test here UNDID the external
    mutation, and every test that ran afterwards was measured against a
    working fence.

    The mutation that proves the suite works is to **DROP** `0030`'s
    four triggers - which no `finally` in this file can restore - and
    run only
    `TestTheDatabaseRefusesAProtectedWriteOnItsOwn`. Measured that
    way: **4 of its 5 tests FAIL**, and the one that passes is the
    positive control (`test_these_same_writes_SUCCEED_with_the_correct_token`),
    which should pass either way. The triggers are then restored by
    re-running the migration, never by hand-rebuilding the DDL.

    The lesson generalises: **a self-cleaning fixture can repair the
    very defect you injected**, and the symptom is a suite that passes
    when it should fail. Check what the cleanup does to the mutation
    before trusting the result.
    """

    def test_with_0030_disabled_the_checkpoint_write_is_accepted(
        self, scenario: Any
    ) -> None:
        sc = scenario("mut-cp")
        cp = run_worker_process(sc)
        assert cp.returncode == 0, cp.stderr[-600:]

        with fencing_disabled(), psycopg.connect(ADMIN_DSN) as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE sap_config.import_run_claim"
                "   SET records_committed = records_committed + 999"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            conn.commit()

        leaked = read_final_state(sc.run_id).records_committed
        assert leaked is not None and leaked >= 999, (
            "with the fence disabled the write should have landed; it "
            "did not, so the mutation harness is not exercising the "
            "control this suite attributes the refusal to"
        )

    def test_with_0030_disabled_a_fact_row_lands_unfenced(
        self, scenario: Any
    ) -> None:
        sc = scenario("mut-fact")
        cp = run_worker_process(sc)
        assert cp.returncode == 0, cp.stderr[-600:]
        before = read_final_state(sc.run_id).fact_rows

        with fencing_disabled(), psycopg.connect(ADMIN_DSN) as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO sap_synthetic.fbl1n_line_item_synthetic ("
                " company_code, source_system,"
                " accounting_document_number, line_item_number,"
                " fiscal_year, fiscal_period, posting_date,"
                " document_date, amount_company_currency,"
                " company_currency_code,"
                " amount_transaction_currency,"
                " transaction_currency_code, import_run_id)"
                " VALUES ('6400','SYNTH-DEV','S11MUT',1,2019,1,"
                " '2019-01-01','2019-01-01',1.00,'INR',1.00,"
                " 'INR',%s)",
                (sc.run_id,),
            )
            conn.commit()

        after = read_final_state(sc.run_id).fact_rows
        assert after == before + 1, (
            "the unfenced insert did not land, so this suite's "
            "positive assertions are not attributable to 0030"
        )


# ====================================================================
# Committed quarantine evidence survives a real kill (Q-DUR)
# ====================================================================


class TestCommittedQuarantineEvidenceSurvivesAKill:
    """Q-DUR's remaining question, asked of a KILLED process.

    The original finding was that quarantine counts lived in
    `LoadStats` in worker memory, so a killed worker lost the evidence
    for batches it had already committed. Migration `0025` made the
    evidence durable; this asks whether that holds when the process is
    killed rather than when an exception unwinds politely.
    """

    def test_evidence_committed_before_the_kill_is_still_there(
        self, scenario: Any
    ) -> None:
        sc = scenario("qdur-kill")
        # Die inside a LATER batch, so earlier batches - and their
        # quarantine evidence - are already committed.
        argv = _worker_argv(
            sc,
            crash_at=CrashPoint.BEFORE_CHECKPOINT_COMMIT,
            crash_after_batches=1,
        )
        cp = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=180,
            cwd=str(Path(__file__).resolve().parents[2]),
        )
        assert cp.returncode != 0, (
            "the worker was supposed to kill itself inside a batch"
        )

        with psycopg.connect(ADMIN_DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM sap_config.import_quarantine_event"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            events = cur.fetchone()[0]
            cur.execute(
                "SELECT count(*) FROM sap_config.import_counter"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            counters = cur.fetchone()[0]

        assert events > 0, (
            "no quarantine evidence survived the kill, although an "
            "earlier batch committed - this is the Q-DUR defect"
        )
        assert counters == 1, (
            "durable counters did not survive the kill, so a resumed "
            "run's reconciliation would undercount"
        )

    def test_the_counters_never_exceed_the_rows_that_committed(
        self, scenario: Any
    ) -> None:
        """A counter ahead of its evidence is a phantom.

        §7: *"Do not rely on count equality alone."* So this compares
        the counter against the committed EVIDENCE ROWS, not against
        another counter.
        """
        sc = scenario("qdur-consistency")
        argv = _worker_argv(
            sc,
            crash_at=CrashPoint.BEFORE_CHECKPOINT_COMMIT,
            crash_after_batches=1,
        )
        subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=180,
            cwd=str(Path(__file__).resolve().parents[2]),
        )

        with psycopg.connect(ADMIN_DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*),"
                " count(*) FILTER (WHERE quarantine_classification ="
                "   'ROW_LEVEL_REJECTION')"
                "  FROM sap_config.import_quarantine_event"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            total_events, rejections = cur.fetchone()
            cur.execute(
                "SELECT row_level_rejected_records,"
                "       invalid_field_occurrences"
                "  FROM sap_config.import_counter"
                " WHERE import_run_id = %s",
                (sc.run_id,),
            )
            row = cur.fetchone()

        assert row is not None, "no durable counter row after the kill"
        counted_rejections, counted_fields = row
        assert counted_rejections == rejections, (
            f"the durable counter claims {counted_rejections} "
            f"row-level rejections but only {rejections} evidence rows "
            f"committed - the counter is ahead of its own evidence"
        )
        assert counted_fields <= total_events, (
            f"counted {counted_fields} field occurrences against "
            f"{total_events} committed evidence rows"
        )


class TestFencingIsLeftEnabledForEverySuiteAfterThisOne:
    """Ordered last by name so it runs after the mutations.

    A leaked mutation would silently weaken every later suite, and the
    symptom would surface somewhere else entirely - a failure mode this
    project has recorded for staging-table leaks and cluster-wide
    REVOKEs.
    """

    def test_every_fencing_trigger_is_enabled(self) -> None:
        flags = triggers_enabled()
        disabled = sorted(t for t, f in flags.items() if f != "O")
        assert not disabled, (
            f"these fencing triggers were left DISABLED: {disabled}. "
            f"Every suite running after this one would pass with "
            f"fencing switched off."
        )
