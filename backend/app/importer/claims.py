"""Phase D9: database-backed concurrent-import protection.

WHY NOT A PYTHON LOCK
---------------------
§9: *"Do not rely only on an in-memory Python lock."* The reason is not
style. Imports run as separate worker processes, so a `threading.Lock`
protects one process and refuses nothing to the other. Worse, it *looks*
like protection in every single-process test.

The control here is the UNIQUE constraint on
`sap_config.import_run_claim.source_version_key`, added by migration
0016. Two workers racing both execute the INSERT; PostgreSQL serialises
them and exactly one succeeds. There is no window between a check and an
insert because there is no check - the insert IS the check.

A `SELECT ... WHERE NOT EXISTS` followed by an `INSERT` would have that
window. This module never does that.

WHY A FENCING TOKEN AS WELL AS A LEASE
--------------------------------------
A worker can die holding a claim, so a lapsed lease must be recoverable
or the source version stays locked forever. But §9 also requires:
*"Protect against a stale worker continuing to write after ownership has
transferred."*

A lease cannot do that alone. Lease expiry is a timeout, and a timeout
cannot distinguish a dead worker from one that was paused - by a long GC,
a suspended VM, or a blocked write. The paused worker wakes believing it
still owns the claim.

So takeover increments `fencing_token`, and every write by a worker
passes its token in the WHERE clause. A stale worker's UPDATE matches
zero rows and raises. That is a real guarantee rather than a hope about
timing.

WHY THE WORKER CANNOT DELETE A CLAIM
------------------------------------
0016 grants `sap_worker` SELECT/INSERT/UPDATE on the claim table and
**not** DELETE. An import run's history is evidence. A role that can
erase the record of its own run can make a replay look like a first
import, which is precisely the protection being bought here.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Protocol

from app.importer.identity import (
    IdentityError,
    ImportClaim,
    ReplayDecision,
    ReplayVerdict,
    SourceVersion,
)

__all__ = [
    "ClaimStore",
    "ConcurrentImportRefused",
    "StaleWorkerRefused",
    "DEFAULT_LEASE_SECONDS",
]

#: How long a claim stays live without a heartbeat. Long enough that an
#: ordinary slow batch does not lose its lease (the measured worst case
#: is ~1.8 s for a 50,000-row batch), short enough that a dead worker
#: does not block a dataset for an hour.
DEFAULT_LEASE_SECONDS: Final[int] = 300

#: PostgreSQL unique-violation SQLSTATE. Matched on the code, not on the
#: message text, which is localised and version-dependent.
_UNIQUE_VIOLATION: Final[str] = "23505"

#: `restrict_violation`, the SQLSTATE every fencing trigger raises
#: (revisions `0026` and `0030`). Matched on the code for the same
#: reason as above.
_RESTRICT_VIOLATION: Final[str] = "23001"


class ConcurrentImportRefused(IdentityError):
    """Another worker already holds a claim on this source version."""


class StaleWorkerRefused(IdentityError):
    """A worker whose ownership was taken over attempted a write."""


class _WriteCursor(Protocol):
    """What a fenced WRITE needs: execute, and the affected row count.

    Deliberately narrower than `_Cursor`. `advance`, `heartbeat`,
    `set_state` and `acknowledge` issue one UPDATE and read `rowcount`;
    they never fetch. Declaring the wider `_Cursor` on them made
    `ClaimStore` structurally incompatible with
    `loading.ImportFence` - the Protocol it exists to satisfy - because
    Protocol parameters are CONTRAVARIANT: a method demanding a richer
    cursor cannot stand in for one that promises less.

    mypy caught this the moment a module inside `app/` wired the two
    together. The integration suite had been passing `ClaimStore` as a
    fence for several waves without complaint, because `mypy app` does
    not check `tests/`.
    """

    def execute(self, statement: str, params: Any = ..., /) -> Any: ...
    @property
    def rowcount(self) -> int: ...


class _ReadWriteCursor(_WriteCursor, Protocol):
    """Execute, rowcount AND fetchone - for `validate_ownership`."""

    def fetchone(self) -> Any: ...


class _Cursor(_ReadWriteCursor, Protocol):
    """A cursor that also reads - needed by `find` and `take_over_stale`."""

    def fetchall(self) -> Sequence[Any]: ...


@dataclass(frozen=True)
class _ClaimRow:
    """What the claim table holds for one source version."""

    import_run_id: str
    worker_id: str
    fencing_token: int
    state: str
    records_committed: int
    batches_committed: int
    lease_live: bool
    acknowledged: bool


_SELECT_BY_VERSION: Final[str] = """
SELECT import_run_id, worker_id, fencing_token, state,
       records_committed, batches_committed,
       (lease_expires_at > now()) AS lease_live,
       (acknowledged_at IS NOT NULL) AS acknowledged
  FROM sap_config.import_run_claim
 WHERE source_version_key = %s
"""

_INSERT_CLAIM: Final[str] = """
INSERT INTO sap_config.import_run_claim (
    import_run_id, source_version_key, dataset_id, extraction_run,
    relative_path, content_sha256, mapping_version, layout_fingerprint,
    worker_id, lease_expires_at, state
) VALUES (
    %s, %s, %s, %s, %s, %s, %s, %s, %s,
    now() + make_interval(secs => %s), 'IMPORTING'
)
"""

#: Takeover. The WHERE clause is the whole control: it fires only when
#: the lease has actually lapsed, so a live claim is never stolen, and
#: it bumps the token so the previous owner's writes stop matching.
_TAKE_OVER: Final[str] = """
UPDATE sap_config.import_run_claim
   SET worker_id = %s,
       fencing_token = fencing_token + 1,
       heartbeat_at = now(),
       claimed_at = now(),
       lease_expires_at = now() + make_interval(secs => %s),
       state = 'IMPORTING',
       note = concat_ws(' | ', note,
           format('lease taken over from %%s at %%s', worker_id, now()))
 WHERE source_version_key = %s
   AND lease_expires_at <= now()
   AND state IN ('IMPORTING', 'INTERRUPTED')
RETURNING import_run_id, fencing_token, records_committed,
          batches_committed
"""

#: Ownership validation that TAKES A ROW LOCK (owner §8/§9).
#:
#: `SELECT ... FOR UPDATE` rather than a plain SELECT, and that is the
#: whole point. A plain read answers "who owned it a moment ago", and
#: §8 forbids exactly that: *"Do not rely on a separate preliminary
#: ownership check that can become stale before the write commits."*
#:
#: Holding the row lock for the rest of the batch transaction means a
#: concurrent takeover's UPDATE on the same row BLOCKS until this batch
#: commits or rolls back. So the §9 race resolves deterministically:
#: either this batch commits and the takeover then succeeds against the
#: new state, or this batch rolls back first. There is no interleaving
#: in which both commit protected writes under the same token.
_VALIDATE_OWNERSHIP: Final[str] = """
SELECT fencing_token, state
  FROM sap_config.import_run_claim
 WHERE import_run_id = %s
   FOR UPDATE
"""

#: Every write carries the token. A stale worker matches zero rows.
_ADVANCE_CHECKPOINT: Final[str] = """
UPDATE sap_config.import_run_claim
   SET records_committed = records_committed + %s,
       batches_committed = batches_committed + 1,
       heartbeat_at = now(),
       lease_expires_at = now() + make_interval(secs => %s)
 WHERE import_run_id = %s
   AND fencing_token = %s
"""

_HEARTBEAT: Final[str] = """
UPDATE sap_config.import_run_claim
   SET heartbeat_at = now(),
       lease_expires_at = now() + make_interval(secs => %s)
 WHERE import_run_id = %s
   AND fencing_token = %s
"""

_SET_STATE: Final[str] = """
UPDATE sap_config.import_run_claim
   SET state = %s,
       heartbeat_at = now()
 WHERE import_run_id = %s
   AND fencing_token = %s
"""

_ACKNOWLEDGE: Final[str] = """
UPDATE sap_config.import_run_claim
   SET acknowledged_at = now(),
       heartbeat_at = now()
 WHERE import_run_id = %s
   AND fencing_token = %s
"""


class ClaimStore:
    """Reads and writes import claims through a cursor.

    Takes a cursor rather than opening its own connection so a claim and
    the records it covers can be written in ONE transaction. A claim
    committed in a separate transaction from its data is exactly the
    ordering §7 forbids.
    """

    def __init__(
        self, *, lease_seconds: int = DEFAULT_LEASE_SECONDS
    ) -> None:
        if lease_seconds <= 0:
            raise IdentityError("a lease must have positive duration")
        self._lease = lease_seconds

    @property
    def lease_seconds(self) -> int:
        return self._lease

    def find(
        self, cur: _Cursor, version: SourceVersion
    ) -> _ClaimRow | None:
        cur.execute(_SELECT_BY_VERSION, (version.version_key,))
        row = cur.fetchone()
        if row is None:
            return None
        return _ClaimRow(
            import_run_id=row[0],
            worker_id=row[1],
            fencing_token=row[2],
            state=row[3],
            records_committed=row[4],
            batches_committed=row[5],
            lease_live=bool(row[6]),
            acknowledged=bool(row[7]),
        )

    def claim(
        self,
        cur: _Cursor,
        version: SourceVersion,
        *,
        import_run_id: str,
        worker_id: str,
    ) -> ImportClaim:
        """Claim a source version, or refuse.

        Attempts the INSERT directly. A unique violation means another
        worker got there first - that is the protection working, not an
        error to retry blindly.
        """
        if not import_run_id or not worker_id:
            raise IdentityError(
                "import_run_id and worker_id are both required: an "
                "unattributed claim cannot be fenced or recovered"
            )
        try:
            cur.execute(
                _INSERT_CLAIM,
                (
                    import_run_id,
                    version.version_key,
                    version.dataset_id,
                    version.extraction_run,
                    version.relative_path,
                    version.content_sha256,
                    version.mapping_version,
                    version.layout_fingerprint,
                    worker_id,
                    self._lease,
                ),
            )
        except Exception as exc:  # noqa: BLE001 - re-raised below
            if _is_unique_violation(exc):
                raise ConcurrentImportRefused(
                    f"source version {version.describe()} is already "
                    f"claimed. The UNIQUE constraint on "
                    f"source_version_key refused this INSERT, which is "
                    f"the concurrency control doing its job: a second "
                    f"worker importing the same bytes would duplicate "
                    f"every record in the file. Inspect the existing "
                    f"claim and resume or wait."
                ) from exc
            raise
        return ImportClaim(
            version_key=version.version_key,
            import_run_id=import_run_id,
            worker_id=worker_id,
            claimed_at=0.0,
            lease_expires_at=float(self._lease),
            heartbeat_at=0.0,
        )

    def take_over_stale(
        self,
        cur: _Cursor,
        version: SourceVersion,
        *,
        worker_id: str,
    ) -> tuple[str, int, int]:
        """Take over a lapsed claim. Returns (run_id, token, records).

        The lapse test is in the UPDATE's WHERE clause and evaluated by
        PostgreSQL against `now()`, so two workers racing to recover the
        same stale claim cannot both win, and neither can steal a live
        one by disagreeing about the clock.
        """
        cur.execute(_TAKE_OVER, (worker_id, self._lease,
                                 version.version_key))
        row = cur.fetchone()
        if row is None:
            raise ConcurrentImportRefused(
                f"no stale claim to take over for "
                f"{version.describe()}. Either no claim exists, its "
                f"lease is still live, or it is in a state that is not "
                f"resumable. A live claim is never stolen: the lapse "
                f"test is evaluated by the database, not the caller."
            )
        return str(row[0]), int(row[1]), int(row[2])

    def validate_ownership(
        self, cur: _ReadWriteCursor, *, import_run_id: str,
        fencing_token: int,
    ) -> None:
        """Confirm this worker still owns the run, and LOCK the claim.

        Owner §8 step 1: ownership is validated inside the batch
        transaction, BEFORE any protected write, and the row lock is
        held for the rest of that transaction. A concurrent takeover
        must then wait for this batch to finish, so the §9 race has a
        deterministic resolution rather than a timing-dependent one.

        Raises `StaleWorkerRefused` when the token no longer matches -
        before a single row, provenance stamp or quarantine event has
        been written. The earlier design validated ownership only
        implicitly, via the checkpoint UPDATE at the END of the batch:
        a stale worker performed the whole COPY and transfer and was
        refused afterwards. The rollback was correct, but with durable
        quarantine evidence in the same transaction there is no reason
        to do the work first.
        """
        cur.execute(_VALIDATE_OWNERSHIP, (import_run_id,))
        row = cur.fetchone()
        if row is None:
            raise StaleWorkerRefused(
                f"no claim exists for run {import_run_id}: a protected "
                f"write without a claim cannot be fenced, so it is "
                f"refused rather than performed unowned"
            )
        current, state = int(row[0]), str(row[1])
        if current != fencing_token:
            raise StaleWorkerRefused(
                f"ownership of run {import_run_id} has moved: this "
                f"worker holds fencing token {fencing_token} but the "
                f"claim is at {current} (state {state}). Ownership was "
                f"taken over after the lease lapsed, so this worker's "
                f"writes are refused BEFORE any row, provenance stamp "
                f"or quarantine event is written."
            )

    def declare_token(
        self, cur: _WriteCursor, *, fencing_token: int
    ) -> None:
        """Declare this transaction's fencing token to PostgreSQL.

        Migration `0026` puts a BEFORE INSERT OR UPDATE trigger on every
        protected import table, and it refuses a write whose session
        has not declared a token matching the claim's current one. This
        is what makes the §8 guarantee hold from EVERY call site
        rather than only from the ones that remembered to pass a token -
        measured: `quarantine_store`, `catalogue_store` and
        `reconciliation.engine` had zero fencing references between
        them.

        `set_config(..., true)` makes the setting TRANSACTION-LOCAL, not
        session-local, which matters: session state was measured
        surviving a pool checkout in this project, so a session-scoped
        token would leak to the next borrower and authorise its writes
        under a token it never held.
        """
        cur.execute(
            "SELECT set_config('app.fencing_token', %s, true)",
            (str(int(fencing_token)),),
        )

    def advance(
        self,
        cur: _WriteCursor,
        *,
        import_run_id: str,
        fencing_token: int,
        records: int,
    ) -> None:
        """Advance the durable checkpoint. Must run in the data's txn.

        Raises if the fencing token is behind - a stale worker that woke
        after takeover writes nothing.

        ⚠ The `WHERE fencing_token = %s` predicate below is NOT the
        whole control, and revision `0030` is why. Measured 2026-12-06:
        a bare `UPDATE sap_config.import_run_claim SET
        records_committed = ...` with no predicate at all was ACCEPTED
        by PostgreSQL, because the only thing refusing a stale write
        was this statement's own `WHERE` clause - exactly the
        "preliminary check that one call site can omit" owner §8
        forbids. `0030` puts a trigger on the claim table, so every
        claim write - this one, a heartbeat, a state change, an
        acknowledgement, or an ad-hoc `psql` UPDATE - must DECLARE its
        token, not merely filter on it. Hence `declare_token` here:
        without it the trigger refuses this statement, which is the
        fence working and was caught by running the real pipeline.
        """
        if records < 0:
            raise IdentityError("a checkpoint cannot move backwards")
        self._fenced_write(
            cur,
            _ADVANCE_CHECKPOINT,
            (records, self._lease, import_run_id, fencing_token),
            import_run_id=import_run_id,
            fencing_token=fencing_token,
            action="advance",
        )

    def heartbeat(
        self, cur: _WriteCursor, *, import_run_id: str, fencing_token: int
    ) -> None:
        self._fenced_write(
            cur,
            _HEARTBEAT,
            (self._lease, import_run_id, fencing_token),
            import_run_id=import_run_id,
            fencing_token=fencing_token,
            action="heartbeat",
        )

    def set_state(
        self,
        cur: _WriteCursor,
        *,
        import_run_id: str,
        fencing_token: int,
        state: str,
    ) -> None:
        self._fenced_write(
            cur,
            _SET_STATE,
            (state, import_run_id, fencing_token),
            import_run_id=import_run_id,
            fencing_token=fencing_token,
            action="set_state",
        )

    def acknowledge(
        self, cur: _WriteCursor, *, import_run_id: str, fencing_token: int
    ) -> None:
        """Record that the worker saw its final commit succeed.

        The gap this closes (§7): a run whose records are committed but
        which died before acknowledging is indistinguishable from one
        that finished cleanly, unless acknowledgement is recorded
        separately from state. A resume then cannot tell whether the
        last batch landed.
        """
        self._fenced_write(
            cur,
            _ACKNOWLEDGE,
            (import_run_id, fencing_token),
            import_run_id=import_run_id,
            fencing_token=fencing_token,
            action="acknowledge",
        )

    def _fenced_write(
        self,
        cur: _WriteCursor,
        statement: str,
        params: tuple[object, ...],
        *,
        import_run_id: str,
        fencing_token: int,
        action: str,
    ) -> None:
        """Declare the token, run one protected claim write, verify it.

        Both refusal paths end in `StaleWorkerRefused`, deliberately:

          * the DATABASE refuses (revision `0030`'s trigger), which is
            what happens whenever the declared token is behind;
          * the statement's own `WHERE fencing_token = %s` matches no
            row, which `_require_owned` reports.

        The second is now largely unreachable from this module - the
        trigger fires first - but it is kept rather than deleted. It is
        the check that still holds if a future revision narrows the
        trigger, and removing a live control because another one
        currently shadows it is how a guard quietly disappears.
        """
        self.declare_token(cur, fencing_token=fencing_token)
        try:
            cur.execute(statement, params)
        except Exception as exc:
            refusal = _as_stale_refusal(
                exc, import_run_id, fencing_token, action
            )
            if refusal is None:
                raise
            raise refusal from exc
        _require_owned(cur, import_run_id, fencing_token, action)


def decide_from_store(
    cur: _Cursor, version: SourceVersion, store: ClaimStore
) -> ReplayDecision:
    """Decide a replay verdict from the DATABASE's recorded state.

    The pure `decide_replay` holds the reasoning; this reads the state it
    reasons over. Kept apart so the logic is testable without a server
    and the SQL has no branching in it.
    """
    existing = store.find(cur, version)
    if existing is None:
        return ReplayDecision(
            verdict=ReplayVerdict.PROCEED,
            reason=f"no claim recorded for {version.describe()}",
        )
    if existing.lease_live and existing.state in (
        "IMPORTING", "INTERRUPTED"
    ):
        return ReplayDecision(
            verdict=ReplayVerdict.HELD_BY_ANOTHER_WORKER,
            reason=(
                f"worker {existing.worker_id} holds a live claim "
                f"(run {existing.import_run_id}, state "
                f"{existing.state}, {existing.records_committed} "
                f"records committed)"
            ),
            existing_run_id=existing.import_run_id,
            records_already_committed=existing.records_committed,
        )
    if existing.state in (
        "LOADED", "VALIDATING", "READY_FOR_APPROVAL", "PUBLISHED"
    ):
        return ReplayDecision(
            verdict=ReplayVerdict.ALREADY_IMPORTED,
            reason=(
                f"run {existing.import_run_id} already imported this "
                f"source version (state {existing.state}, "
                f"{existing.records_committed} records). Importing the "
                f"same bytes again duplicates every record."
            ),
            existing_run_id=existing.import_run_id,
            records_already_committed=existing.records_committed,
        )
    return ReplayDecision(
        verdict=ReplayVerdict.RESUME_EXISTING,
        reason=(
            f"run {existing.import_run_id} stopped in state "
            f"{existing.state} with {existing.records_committed} "
            f"records committed and its lease lapsed. Resume from the "
            f"checkpoint rather than reloading those records."
        ),
        existing_run_id=existing.import_run_id,
        records_already_committed=existing.records_committed,
    )


def _as_stale_refusal(
    exc: BaseException, import_run_id: str, token: int, action: str
) -> StaleWorkerRefused | None:
    """Translate a fencing trigger's refusal into the domain exception.

    Revision `0030` fences `sap_config.import_run_claim` itself, so a
    stale worker is now refused by PostgreSQL BEFORE the application's
    `rowcount` check can observe that its UPDATE matched nothing. The
    refusal is strictly stronger - it holds for `psql` and for any
    future call site, not only for statements that remembered their
    `WHERE fencing_token = %s` - but it arrives as a
    `RestrictViolation` rather than a `StaleWorkerRefused`.

    Callers care about ONE fact: this worker no longer owns the run.
    Leaking the SQLSTATE upward would make every caller handle two
    exception types for one condition, and the project's own rule is
    to assert a specific type rather than a broad one. So the trigger's
    refusal is mapped here and the domain exception stays the single
    contract.

    Returns `None` for any other error, which is then re-raised
    unchanged - a NOT NULL or FK failure must never be reported as a
    takeover.
    """
    for attr in ("sqlstate", "pgcode"):
        if getattr(exc, attr, None) == _RESTRICT_VIOLATION:
            return StaleWorkerRefused(
                f"{action} refused for run {import_run_id}: fencing "
                f"token {token} no longer owns this claim. The refusal "
                f"came from the database's own fencing trigger inside "
                f"this transaction, so nothing was written."
            )
    return None


def current_token(cur: _Cursor, import_run_id: str) -> int:
    """The claim's CURRENT fencing token, read from the database.

    For a caller that must declare a token for a protected write
    (revision `0030`) but does not already hold one in hand - dataset
    registration, for example, which binds a version to a run after
    the claim exists.

    Deliberately a READ of the claim, never a caller-supplied value: a
    token the caller chose would let any writer declare whatever the
    trigger wants to see, which is the fence checking a number against
    itself. The read is in the caller's transaction, so a concurrent
    takeover either has not committed yet (and this write proceeds
    under the token it legitimately read) or has (and the trigger
    refuses it) - the same resolution the batch path relies on.
    """
    cur.execute(
        "SELECT fencing_token FROM sap_config.import_run_claim "
        "WHERE import_run_id = %s",
        (import_run_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise IdentityError(
            f"no import claim exists for run {import_run_id!r}, so "
            f"there is no ownership to declare. A protected write "
            f"cannot prove a token that was never issued."
        )
    return int(row[0])


def _require_owned(
    cur: _WriteCursor, import_run_id: str, token: int, action: str
) -> None:
    if cur.rowcount == 0:
        raise StaleWorkerRefused(
            f"{action} refused for run {import_run_id}: fencing token "
            f"{token} no longer owns this claim. Ownership was taken "
            f"over after the lease lapsed, so this worker's writes are "
            f"rejected. A lease alone could not refuse this - a paused "
            f"worker cannot be distinguished from a dead one by timeout."
        )


def _is_unique_violation(exc: BaseException) -> bool:
    """True for a PostgreSQL unique violation, by SQLSTATE.

    Matched on `sqlstate`/`pgcode` rather than message text, which is
    localised and changes between versions.
    """
    for attr in ("sqlstate", "pgcode"):
        if getattr(exc, attr, None) == _UNIQUE_VIOLATION:
            return True
    diag = getattr(exc, "diag", None)
    return bool(
        diag is not None
        and getattr(diag, "sqlstate", None) == _UNIQUE_VIOLATION
    )
