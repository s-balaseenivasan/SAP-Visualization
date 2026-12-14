"""Read-only queries behind the §10 import-administration interface.

WHY THIS MODULE EXISTS
----------------------
Measured 2026-12-06: the import machinery is substantial and **entirely
unreachable from the application**. `sap_config.import_run_claim` held 838
rows, `import_quarantine_event` 4,616 and `import_counter` 68, while
`grep` over `app/api/v1/` found **zero** routes touching any of them. §10
asks for the interface, not for new machinery - so every function here
READS what the importer already writes. Nothing in this module inserts,
updates or deletes.

WHY IT IS A SEPARATE MODULE FROM `quarantine_store`
---------------------------------------------------
`quarantine_store` is the importer's WRITE path and runs as `sap_worker`
inside a batch transaction. This runs on the application pool as
`sap_app`, serving an administrator's HTTP request. Keeping them apart
means a change to an admin query can never accidentally widen what the
loader writes, and the `_ReadCursor` Protocol here declares only
`execute`/`fetchall`/`fetchone` - no `copy`, so a loader cursor is not
substitutable (the contravariance lesson from `ImportFence`).

THE TWO HARD RULES §10 IMPOSES
------------------------------
1. **Server-side pagination and filtering.** Every list query takes
   `limit`/`offset` and pushes its predicates into SQL. The owner's §10
   for the previous numbered list said it outright - *"Do not load all
   quarantine evidence into the browser at once"* - and 4,616 events in a
   fixture is already past what a grid should fetch eagerly. The real
   FBL1N population would be far larger.

2. **Raw source evidence is restricted.** `original_source_value` holds
   the exact bytes from the SAP extract. `quarantine_events` therefore
   takes `include_restricted` and, when false, returns `None` for that
   column and for `source_header` - it does not merely hide them in the
   UI. The `evidence_scope` enum already models this
   (`COMPANY_SCOPED` / `RESTRICTED`), so the gate is the schema's own
   distinction rather than one invented here.

WHAT IS NOT AVAILABLE, AND WHY IT IS NOT FAKED
----------------------------------------------
* **Recovery history has no storage.** `import_run_claim` carries the
  CURRENT state, fencing token and counters - there is no transition log.
  `recovery_signals` therefore reports what is genuinely derivable (token
  above 1 means at least one takeover occurred; `INTERRUPTED` means a
  resume is pending; `acknowledged_at` distinguishes a finished run from
  one whose result nobody has accepted) and says nothing about the number
  or timing of earlier takeovers. A transition log needs a migration,
  which belongs to §11.
* **`import_reconciliation`, `import_currency_total` and
  `import_duplicate_finding` are tables with no writer in `app/`**
  (measured: zero references outside migrations). The reads here are
  correct and will legitimately return nothing until a writer exists.
  An empty reconciliation is reported as **absent**, never as a pass -
  the same rule `DatabaseTotals` enforces with `NOT_MEASURED`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Final, Protocol


class _ReadCursor(Protocol):
    """Only what this module calls. See the module docstring."""

    def execute(self, query: str, params: Any = ..., /) -> Any: ...
    def fetchone(self) -> Any: ...
    def fetchall(self) -> Any: ...


#: Hard ceiling on any page this module will serve, whatever the caller
#: asks for. A route that accepted `limit=10_000_000` would defeat the
#: pagination requirement while appearing to honour it.
MAX_PAGE: Final[int] = 200

#: The default page. Matches the admin user grid, so the two surfaces
#: paginate alike rather than each choosing its own number.
DEFAULT_PAGE: Final[int] = 25


def _page(limit: int | None, offset: int | None) -> tuple[int, int]:
    """Clamp a requested page into something servable.

    Clamped rather than rejected: an administrator who types 500 wants
    as much as they can have, and failing the request teaches them
    nothing. The ceiling is what protects the server.
    """
    size = DEFAULT_PAGE if limit is None else int(limit)
    size = max(1, min(size, MAX_PAGE))
    start = max(0, 0 if offset is None else int(offset))
    return size, start


#: Every WHERE fragment this module can emit, keyed by filter name.
#:
#: ruff S608 justification, and the reason this is a dict rather than
#: f-strings built at the call site: the ONLY text that can reach a
#: query is a value of this constant. A caller's string is always a
#: BOUND parameter, never a fragment. "The values are bound" is true of
#: the obvious implementation too - but it is true there only as long as
#: nobody edits it, and this project has already recorded that a
#: standard enforced by inspection is satisfied by whatever passes
#: inspection. A lookup in a frozen mapping cannot be edited into
#: string concatenation without deleting the mapping.
_RUN_FILTERS: Final[dict[str, str]] = {
    "dataset_id": "c.dataset_id = %s",
    "state": "c.state = %s",
    "search": (
        "(c.import_run_id ILIKE %s OR c.dataset_id ILIKE %s "
        "OR c.relative_path ILIKE %s)"
    ),
}

_EVENT_FILTERS: Final[dict[str, str]] = {
    "import_run_id": "q.import_run_id = %s",
    "classification": (
        "q.quarantine_classification = "
        "%s::sap_config.quarantine_classification"
    ),
    "reason_code": "q.validation_reason_code = %s",
    "business_column_name": "q.business_column_name = %s",
}


def _where(
    allowed: dict[str, str], requested: dict[str, Any]
) -> tuple[str, tuple[Any, ...]]:
    """Build a WHERE clause from allow-listed fragments only.

    `requested` maps a filter NAME to its value. A name absent from
    `allowed` raises - it cannot be silently ignored, because a filter
    that quietly does nothing returns MORE rows than the administrator
    asked for, and on a quarantine screen that means showing evidence
    they filtered away.
    """
    fragments: list[str] = []
    params: list[Any] = []
    for name, value in requested.items():
        if value is None or value == "":
            continue
        if name not in allowed:
            raise KeyError(
                f"{name!r} is not an allow-listed filter; expected one "
                f"of {sorted(allowed)}"
            )
        fragments.append(allowed[name])
        if name == "search":
            like = f"%{value}%"
            params.extend([like, like, like])
        else:
            params.append(value)
    clause = (" WHERE " + " AND ".join(fragments)) if fragments else ""
    return clause, tuple(params)


@dataclass(frozen=True)
class ImportRunSummary:
    """One import run, as an administrator needs to see it.

    Counters are `None` rather than `0` when no counter row exists. A
    run that has committed nothing and a run whose counters were never
    written are different situations, and showing `0` for the second
    would assert a measurement that was never taken.
    """

    import_run_id: str
    dataset_id: str
    extraction_run: str
    relative_path: str
    state: str
    worker_id: str
    fencing_token: int
    claimed_at: datetime
    heartbeat_at: datetime
    lease_expires_at: datetime
    acknowledged_at: datetime | None
    records_committed: int
    batches_committed: int
    mapping_version: str
    layout_fingerprint: str
    note: str | None
    source_records_processed: int | None = None
    accepted_clean_records: int | None = None
    accepted_with_field_issues: int | None = None
    row_level_rejected_records: int | None = None
    invalid_field_occurrences: int | None = None
    distinct_affected_records: int | None = None
    loaded_business_records: int | None = None
    valid_absent_values: int | None = None
    prevented_source_replays: int | None = None
    committed_record_checkpoint: int | None = None
    counter_batches_committed: int | None = None

    @property
    def has_durable_counters(self) -> bool:
        """Whether a counter row exists for this run at all."""
        return self.source_records_processed is not None

    @property
    def lease_lapsed(self) -> bool:
        """Whether this run's lease has expired.

        Compared against the row's own heartbeat, not `now()`: the
        caller's clock is not the server's, and the project has already
        recorded that a time ordering must be evaluated where the data
        is. The authoritative liveness test stays the takeover UPDATE's
        own `WHERE lease_expires_at <= now()`.
        """
        return self.lease_expires_at <= self.heartbeat_at


@dataclass(frozen=True)
class RecoverySignals:
    """What is genuinely derivable about a run's recovery history.

    NOT a transition log - there is no storage for one. See the module
    docstring. Every field here is read from a column that exists.
    """

    import_run_id: str
    fencing_token: int
    state: str
    acknowledged: bool
    records_committed: int
    batches_committed: int
    committed_record_checkpoint: int | None
    prevented_source_replays: int | None

    @property
    def took_over_at_least_once(self) -> bool:
        """A token above 1 proves a takeover happened.

        It does NOT say how many: the token increments per takeover, but
        nothing records the individual events, so `3` means "at least
        two takeovers" and the exact history is unavailable.
        """
        return self.fencing_token > 1

    @property
    def resume_pending(self) -> bool:
        return self.state == "INTERRUPTED"

    @property
    def checkpoint_ahead_of_rows(self) -> bool | None:
        """Whether the checkpoint exceeds the records committed.

        This is EXPECTED, not a defect: `records_committed` counts
        logical source records CONSUMED, so a rejected record advances
        the checkpoint without loading a row. Surfaced so an
        administrator reading 21 against 20 is not left to guess.
        `None` when no counter row exists.
        """
        if self.committed_record_checkpoint is None:
            return None
        return self.committed_record_checkpoint > self.records_committed


@dataclass(frozen=True)
class QuarantineEvent:
    """One quarantine occurrence.

    `original_source_value` and `source_header` are `None` unless the
    caller held `VIEW_RESTRICTED_PROVENANCE`. They are omitted at the
    QUERY, not filtered in the view - see the module docstring.
    """

    quarantine_event_id: int
    import_run_id: str
    source_record_number: int
    source_line: int | None
    business_column_name: str | None
    source_column_position: int | None
    classification: str
    validation_reason_code: str
    applied_handling_policy: str
    field_criticality: str | None
    absence_kind: str | None
    evidence_scope: str
    company_code: str | None
    source_system: str | None
    counts_as_defect: bool | None
    recorded_at: datetime
    original_source_value: str | None = None
    original_value_length: int | None = None
    source_header: str | None = None
    financial_contribution: Decimal | None = None
    currency_code: str | None = None
    #: Whether raw evidence was withheld from THIS response.
    #:
    #: Set from the query's own `include_restricted` flag, never
    #: inferred from the value. Measured 2026-12-06: inferring it as
    #: "length is known but value is None" reported **withheld=True for
    #: an empty source string** - 99 of 102 events in the fixture, where
    #: `original_source_value` is `''` and `original_value_length` is
    #: `0`. That inverts the meaning the flag exists to convey: it told
    #: the administrator evidence was being kept from them when the
    #: source genuinely held nothing. A `NULL` in the result set is
    #: ambiguous between "withheld" and "absent"; the flag that chose
    #: the SELECT list is not.
    restricted_withheld: bool = False

    @property
    def has_raw_evidence(self) -> bool:
        """Whether raw source bytes exist for this occurrence at all.

        Distinct from `restricted_withheld`. Both false means the source
        field was genuinely absent; withheld-and-present is the case an
        administrator may request authorization for.
        """
        return bool(self.original_value_length)


@dataclass(frozen=True)
class ReasonSummary:
    """Quarantine occurrences grouped by reason, for one run."""

    validation_reason_code: str
    classification: str
    occurrences: int
    distinct_records: int
    counts_as_defect: bool | None


@dataclass(frozen=True)
class Page:
    """A server-side page. `total` comes from a COUNT, never from len()."""

    rows: tuple[Any, ...]
    total: int
    limit: int
    offset: int

    @property
    def has_more(self) -> bool:
        return self.offset + len(self.rows) < self.total


_RUN_COLUMNS: Final[str] = """
    c.import_run_id, c.dataset_id, c.extraction_run, c.relative_path,
    c.state, c.worker_id, c.fencing_token, c.claimed_at, c.heartbeat_at,
    c.lease_expires_at, c.acknowledged_at, c.records_committed,
    c.batches_committed, c.mapping_version, c.layout_fingerprint, c.note,
    n.source_records_processed, n.accepted_clean_records,
    n.accepted_with_field_issues, n.row_level_rejected_records,
    n.invalid_field_occurrences, n.distinct_affected_records,
    n.loaded_business_records, n.valid_absent_values,
    n.prevented_source_replays, n.committed_record_checkpoint,
    n.batches_committed
"""


def _run_from_row(row: Any) -> ImportRunSummary:
    def opt_int(v: Any) -> int | None:
        return None if v is None else int(v)

    return ImportRunSummary(
        import_run_id=str(row[0]),
        dataset_id=str(row[1]),
        extraction_run=str(row[2]),
        relative_path=str(row[3]),
        state=str(row[4]),
        worker_id=str(row[5]),
        fencing_token=int(row[6]),
        claimed_at=row[7],
        heartbeat_at=row[8],
        lease_expires_at=row[9],
        acknowledged_at=row[10],
        records_committed=int(row[11]),
        batches_committed=int(row[12]),
        mapping_version=str(row[13]),
        layout_fingerprint=str(row[14]),
        note=None if row[15] is None else str(row[15]),
        source_records_processed=opt_int(row[16]),
        accepted_clean_records=opt_int(row[17]),
        accepted_with_field_issues=opt_int(row[18]),
        row_level_rejected_records=opt_int(row[19]),
        invalid_field_occurrences=opt_int(row[20]),
        distinct_affected_records=opt_int(row[21]),
        loaded_business_records=opt_int(row[22]),
        valid_absent_values=opt_int(row[23]),
        prevented_source_replays=opt_int(row[24]),
        committed_record_checkpoint=opt_int(row[25]),
        counter_batches_committed=opt_int(row[26]),
    )


def import_runs(
    cur: _ReadCursor,
    *,
    dataset_id: str | None = None,
    state: str | None = None,
    search: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> Page:
    """One page of import-run history, newest claim first.

    Filtering is in SQL, not in Python: a Python-side filter over a
    fetched page returns fewer rows than the page size and makes `total`
    a lie, which is how a paginated grid silently loses rows.

    `search` matches the run id, the dataset id or the source path. All
    three are identifiers an administrator would paste from a log.
    """
    size, start = _page(limit, offset)
    clause, params = _where(
        _RUN_FILTERS,
        {"dataset_id": dataset_id, "state": state, "search": search},
    )

    cur.execute(
        # noqa justification (S608): `clause` is built only from
        # `_RUN_FILTERS` values; `_RUN_COLUMNS` is a module constant.
        f"SELECT count(*) FROM sap_config.import_run_claim c{clause}",  # noqa: S608
        params,
    )
    head = cur.fetchone()
    total = int(head[0]) if head else 0

    cur.execute(
        f"""
        SELECT {_RUN_COLUMNS}
          FROM sap_config.import_run_claim c
          LEFT JOIN sap_config.import_counter n
                 ON n.import_run_id = c.import_run_id
        {clause}
         ORDER BY c.claimed_at DESC, c.import_run_id
         LIMIT %s OFFSET %s
        """,  # noqa: S608 - allow-listed fragments only, see `_where`
        (*params, size, start),
    )
    rows = tuple(_run_from_row(r) for r in (cur.fetchall() or ()))
    return Page(rows=rows, total=total, limit=size, offset=start)


def import_run(cur: _ReadCursor, import_run_id: str) -> ImportRunSummary | None:
    """One run, or `None`. Never raises for an unknown id."""
    cur.execute(
        f"""
        SELECT {_RUN_COLUMNS}
          FROM sap_config.import_run_claim c
          LEFT JOIN sap_config.import_counter n
                 ON n.import_run_id = c.import_run_id
         WHERE c.import_run_id = %s
        """,  # noqa: S608 - `_RUN_COLUMNS` is a module constant
        (import_run_id,),
    )
    row = cur.fetchone()
    return None if row is None else _run_from_row(row)


def recovery_signals(
    cur: _ReadCursor, import_run_id: str
) -> RecoverySignals | None:
    """What can be said about a run's recovery, from stored columns only."""
    cur.execute(
        """
        SELECT c.fencing_token, c.state, c.acknowledged_at,
               c.records_committed, c.batches_committed,
               n.committed_record_checkpoint, n.prevented_source_replays
          FROM sap_config.import_run_claim c
          LEFT JOIN sap_config.import_counter n
                 ON n.import_run_id = c.import_run_id
         WHERE c.import_run_id = %s
        """,
        (import_run_id,),
    )
    row = cur.fetchone()
    if row is None:
        return None
    return RecoverySignals(
        import_run_id=import_run_id,
        fencing_token=int(row[0]),
        state=str(row[1]),
        acknowledged=row[2] is not None,
        records_committed=int(row[3]),
        batches_committed=int(row[4]),
        committed_record_checkpoint=None if row[5] is None else int(row[5]),
        prevented_source_replays=None if row[6] is None else int(row[6]),
    )


def quarantine_events(
    cur: _ReadCursor,
    import_run_id: str,
    *,
    classification: str | None = None,
    reason_code: str | None = None,
    business_column_name: str | None = None,
    include_restricted: bool = False,
    limit: int | None = None,
    offset: int | None = None,
) -> Page:
    """One page of quarantine evidence for a run.

    `include_restricted` controls the SELECT list, not a later filter.
    When false, `original_source_value` and `source_header` are not
    read from the database at all - so a logging layer, an error
    response or a debugger cannot surface a value the caller was not
    authorized to see. `original_value_length` IS still returned, so the
    UI can say "withheld" rather than imply the source was empty.
    """
    size, start = _page(limit, offset)
    clause, params = _where(
        _EVENT_FILTERS,
        {
            "import_run_id": import_run_id,
            "classification": classification,
            "reason_code": reason_code,
            "business_column_name": business_column_name,
        },
    )

    cur.execute(
        f"SELECT count(*) FROM sap_config.import_quarantine_event q{clause}",  # noqa: S608
        params,
    )
    head = cur.fetchone()
    total = int(head[0]) if head else 0

    raw = (
        "q.original_source_value, q.source_header"
        if include_restricted
        else "NULL::text AS original_source_value, NULL::varchar AS source_header"
    )
    cur.execute(
        f"""
        SELECT q.quarantine_event_id, q.import_run_id,
               q.source_record_number, q.source_line,
               q.business_column_name, q.source_column_position,
               q.quarantine_classification::text,
               q.validation_reason_code, q.applied_handling_policy,
               q.field_criticality, q.absence_kind,
               q.evidence_scope::text, q.company_code, q.source_system,
               q.counts_as_defect, q.recorded_at,
               q.original_value_length, q.financial_contribution,
               q.currency_code, {raw}
          FROM sap_config.import_quarantine_event q
        {clause}
         ORDER BY q.source_record_number, q.quarantine_event_id
         LIMIT %s OFFSET %s
        """,  # noqa: S608 - allow-listed fragments only, see `_where`
        (*params, size, start),
    )
    events = tuple(
        QuarantineEvent(
            quarantine_event_id=int(r[0]),
            import_run_id=str(r[1]),
            source_record_number=int(r[2]),
            source_line=None if r[3] is None else int(r[3]),
            business_column_name=None if r[4] is None else str(r[4]),
            source_column_position=None if r[5] is None else int(r[5]),
            classification=str(r[6]),
            validation_reason_code=str(r[7]),
            applied_handling_policy=str(r[8]),
            field_criticality=None if r[9] is None else str(r[9]),
            absence_kind=None if r[10] is None else str(r[10]),
            evidence_scope=str(r[11]),
            company_code=None if r[12] is None else str(r[12]),
            source_system=None if r[13] is None else str(r[13]),
            counts_as_defect=r[14],
            recorded_at=r[15],
            original_value_length=None if r[16] is None else int(r[16]),
            financial_contribution=(
                None if r[17] is None else Decimal(str(r[17]))
            ),
            currency_code=None if r[18] is None else str(r[18]),
            original_source_value=None if r[19] is None else str(r[19]),
            source_header=None if r[20] is None else str(r[20]),
            restricted_withheld=not include_restricted,
        )
        for r in (cur.fetchall() or ())
    )
    return Page(rows=events, total=total, limit=size, offset=start)


def reason_summary(
    cur: _ReadCursor, import_run_id: str
) -> tuple[ReasonSummary, ...]:
    """Quarantine occurrences grouped by reason.

    `distinct_records` is a `count(DISTINCT source_record_number)` in
    SQL, not a sum of per-reason counts: one record can be quarantined
    for several reasons, so summing would double-count it. This project
    has already recorded four different figures (153 / 231 / 4,056 /
    2,183) that each described a different counting unit.
    """
    cur.execute(
        """
        SELECT validation_reason_code,
               quarantine_classification::text,
               count(*) AS occurrences,
               count(DISTINCT source_record_number) AS distinct_records,
               bool_or(counts_as_defect) AS counts_as_defect
          FROM sap_config.import_quarantine_event
         WHERE import_run_id = %s
         GROUP BY 1, 2
         ORDER BY occurrences DESC, 1
        """,
        (import_run_id,),
    )
    return tuple(
        ReasonSummary(
            validation_reason_code=str(r[0]),
            classification=str(r[1]),
            occurrences=int(r[2]),
            distinct_records=int(r[3]),
            counts_as_defect=r[4],
        )
        for r in (cur.fetchall() or ())
    )


def financial_contribution(
    cur: _ReadCursor, import_run_id: str
) -> tuple[tuple[str, Decimal], ...]:
    """Rejected records' financial contribution, PER CURRENCY.

    Per currency and never summed: *"an aggregate across two currencies
    is not a financial figure"* is already enforced by `DatabaseTotals`,
    and an administration screen must not be the one place that breaks
    it. `Decimal`, never `float`.
    """
    cur.execute(
        """
        SELECT currency_code, sum(financial_contribution)
          FROM sap_config.import_quarantine_event
         WHERE import_run_id = %s
           AND financial_contribution IS NOT NULL
           AND currency_code IS NOT NULL
         GROUP BY currency_code
         ORDER BY currency_code
        """,
        (import_run_id,),
    )
    return tuple(
        (str(c), Decimal(str(a))) for c, a in (cur.fetchall() or ())
    )


@dataclass(frozen=True)
class ReconciliationRecord:
    """A stored reconciliation result, if one exists.

    `measured` is False when no row exists. Reported as ABSENT rather
    than as a failure: a boolean `reconciled=False` for a run nobody
    reconciled reads as "a difference was detected", which is a
    different and much more alarming claim.
    """

    import_run_id: str
    measured: bool
    source_records: int | None = None
    accepted_clean: int | None = None
    accepted_with_quarantine: int | None = None
    rejected_row_level: int | None = None
    malformed_records: int | None = None
    excluded_by_selection: int | None = None
    loaded_records: int | None = None
    reconciled: bool | None = None
    difference_detail: str | None = None
    measured_at: datetime | None = None
    reporting_currency: str | None = None
    measured_column_business_id: str | None = None
    unparseable_value_count: int | None = None
    amounts: dict[str, Decimal | None] = field(default_factory=dict)


def reconciliation(
    cur: _ReadCursor, import_run_id: str
) -> ReconciliationRecord:
    """The stored reconciliation for a run, or an explicit absence.

    ⚠ Measured 2026-12-06: `sap_config.import_reconciliation` has **no
    writer anywhere in `app/`**, so this returns `measured=False` for
    every run until one exists. The read is correct; the gap is
    upstream and is recorded as such rather than papered over with a
    computed figure, which would make a screen claim a reconciliation
    that never ran.
    """
    cur.execute(
        """
        SELECT source_records, accepted_clean, accepted_with_quarantine,
               rejected_row_level, malformed_records,
               excluded_by_selection, loaded_records, reconciled,
               difference_detail, measured_at, reporting_currency,
               measured_column_business_id, unparseable_value_count,
               source_amount_total, accepted_amount_total,
               rejected_amount_total, loaded_amount_total
          FROM sap_config.import_reconciliation
         WHERE import_run_id = %s
        """,
        (import_run_id,),
    )
    row = cur.fetchone()
    if row is None:
        return ReconciliationRecord(
            import_run_id=import_run_id, measured=False
        )

    def dec(v: Any) -> Decimal | None:
        return None if v is None else Decimal(str(v))

    return ReconciliationRecord(
        import_run_id=import_run_id,
        measured=True,
        source_records=int(row[0]),
        accepted_clean=int(row[1]),
        accepted_with_quarantine=int(row[2]),
        rejected_row_level=int(row[3]),
        malformed_records=int(row[4]),
        excluded_by_selection=int(row[5]),
        loaded_records=int(row[6]),
        reconciled=row[7],
        difference_detail=None if row[8] is None else str(row[8]),
        measured_at=row[9],
        reporting_currency=None if row[10] is None else str(row[10]),
        measured_column_business_id=(
            None if row[11] is None else str(row[11])
        ),
        unparseable_value_count=int(row[12]),
        amounts={
            "source_amount_total": dec(row[13]),
            "accepted_amount_total": dec(row[14]),
            "rejected_amount_total": dec(row[15]),
            "loaded_amount_total": dec(row[16]),
        },
    )


def distinct_states(cur: _ReadCursor) -> tuple[str, ...]:
    """The states actually present, for the filter control.

    Read from the data rather than hardcoded: a filter offering a state
    no run has is noise, and one missing a state that exists hides runs.
    """
    cur.execute(
        "SELECT DISTINCT state FROM sap_config.import_run_claim "
        "ORDER BY state"
    )
    return tuple(str(r[0]) for r in (cur.fetchall() or ()))


def distinct_datasets(cur: _ReadCursor) -> tuple[str, ...]:
    """Dataset ids that have at least one import run."""
    cur.execute(
        "SELECT DISTINCT dataset_id FROM sap_config.import_run_claim "
        "ORDER BY dataset_id"
    )
    return tuple(str(r[0]) for r in (cur.fetchall() or ()))


def evidence_scopes_of(
    cur: _ReadCursor, import_run_id: str
) -> tuple[dict[str, str | None], ...]:
    """EVERY (source_system, company_code, t_code) a run's evidence spans.

    WHY A RUN HAS MORE THAN ONE SCOPE
    ---------------------------------
    A first version of this returned ONE scope per run and `None` for
    any dimension that was not unique, so a mixed run was refused raw
    evidence entirely. Measured 2026-12-06 on run `DEMO9F46BB30`: its
    102 events span **2 companies** (6400 and 1885), so the single-scope
    model refused the authorized inspector as well as the unauthorized
    one - the gate was unreachable rather than restrictive, and a
    control nobody can pass is not a control.

    Authorization therefore resolves **per scope present in the data**.
    The caller is granted raw evidence for the scopes they hold, and the
    RLS policy independently restricts which rows they see at all. A
    caller holding 6400 sees 6400 events with raw values and never sees
    the 1885 event.

    `t_code` comes from `sap_config.dataset` and is `None` when the
    claim's `dataset_id` has no dataset row - measured: `DS_E2E` and
    `DS_FENCE` are claimed by 838 runs while `sap_config.dataset` holds
    only `FBL1N_6400`, so the join is genuinely dangling for fixture
    runs. A `None` t_code cannot match a grant, so such a run's raw
    evidence stays withheld. That is the correct direction: an
    unidentifiable dataset is not an authorized one.
    """
    cur.execute(
        """
        SELECT DISTINCT q.source_system, q.company_code, d.t_code
          FROM sap_config.import_quarantine_event q
          LEFT JOIN sap_config.import_run_claim c
                 ON c.import_run_id = q.import_run_id
          LEFT JOIN sap_config.dataset d
                 ON d.dataset_id = c.dataset_id
         WHERE q.import_run_id = %s
         ORDER BY 1, 2, 3
        """,
        (import_run_id,),
    )
    return tuple(
        {
            "source_system": None if r[0] is None else str(r[0]),
            "company_code": None if r[1] is None else str(r[1]),
            "t_code": None if r[2] is None else str(r[2]),
        }
        for r in (cur.fetchall() or ())
    )
