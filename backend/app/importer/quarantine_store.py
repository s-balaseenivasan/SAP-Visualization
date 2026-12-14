"""Durable quarantine evidence and durable import counters (Q-DUR).

WHY THIS MODULE EXISTS
----------------------
Measured 2026-12-05: there was no quarantine table in any `sap_*`
schema. Quarantine counts lived in `LoadStats` - in the worker's
memory - so a worker killed after committing batches lost the evidence
for those batches entirely, and a resumed run's reconciliation
UNDERCOUNTED quarantine for everything before the crash.

Migration `0025` adds the storage. This module writes it, and it is
deliberately a thin SQL layer: the CLASSIFICATION decisions live in
`RowPlanner.plan_row`, which already holds the approved policy, and
duplicating that reasoning here would create a second policy that
could drift from the first.

WHY IT TAKES A CURSOR AND NOT A CONNECTION
------------------------------------------
Owner §5 lists nine effects that must land in ONE transaction, with
quarantine evidence at steps 5 and 6, between the target-table transfer
and the checkpoint. A module that opened its own connection would
commit separately - which is precisely the ordering §5 forbids:
*"Do not commit business rows separately from quarantine evidence or
checkpoints."*

So every method here takes the cursor the batch is already running on.

WHY THE COUNTERS ARE READ-MODIFY-WRITE INSIDE THE TRANSACTION
-------------------------------------------------------------
`import_counter` carries CHECK constraints that must hold at every
commit - `source_records_processed` must equal the sum of its three
buckets, and `committed_record_checkpoint` must equal
`source_records_processed`. An UPDATE that incremented one column at a
time would violate them mid-statement, so all columns advance in one
statement. PostgreSQL evaluates the CHECKs at statement end, so the
invariant holds for every committed state and no intermediate state is
ever visible.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final, Protocol

from app.importer.loading import (
    QuarantineClassification,
    QuarantineEvent,
    RowOutcome,
)

__all__ = [
    "BatchCounterDelta",
    "EvidenceContext",
    "QuarantineStore",
    "counter_delta_for",
]


class _Cursor(Protocol):
    """Execute plus the affected row count. No `copy`, no fetch.

    Narrow on purpose: this module writes. A wider Protocol would
    demand capabilities it never uses, which has already made one
    concrete class incompatible with the Protocol it was written for.
    """

    def execute(self, query: str, params: Any = ..., /) -> Any: ...
    @property
    def rowcount(self) -> int: ...


class _ReadCursor(_Cursor, Protocol):
    def fetchone(self) -> Any: ...


@dataclass(frozen=True)
class EvidenceContext:
    """The identities §3 requires, which `LoadTarget` does not carry.

    `LoadTarget` has `dataset_version_id`, `mapping_version`,
    `source_file_id` and `import_run_id` but NOT `dataset_id`,
    `source_checksum` or `processing_policy_version`. Widening a frozen
    dataclass that every caller constructs would have been a second,
    unrelated change riding along with this one, so the extra
    identities arrive explicitly - and being required rather than
    defaulted means a caller cannot accidentally record evidence with
    no checksum to tie it back to the source bytes.
    """

    dataset_id: str
    source_checksum: str
    processing_policy_version: str
    #: Which id space `business_column_id` belongs to. Measured: the
    #: application registry uses 1001-1021 and the synthetic pilot uses
    #: 7000-7013, which are DISJOINT (0 overlap) - a synthetic pilot id
    #: must never be mistaken for an approved registry concept.
    business_column_id_space: str = "UNSPECIFIED"

    def __post_init__(self) -> None:
        if not self.dataset_id:
            raise ValueError("evidence requires a dataset identity")
        if len(self.source_checksum) != 64:
            raise ValueError(
                f"source_checksum must be a sha256 hex digest, got "
                f"{len(self.source_checksum)} characters. Evidence "
                f"that cannot be tied back to the exact source bytes "
                f"cannot settle a reconciliation dispute."
            )
        if not self.processing_policy_version:
            raise ValueError(
                "evidence must record WHICH policy version judged it: "
                "a reprocessing under a revised policy must be "
                "distinguishable from the original judgement"
            )
        if self.business_column_id_space not in _ID_SPACES:
            raise ValueError(
                f"unknown business column id space "
                f"{self.business_column_id_space!r}; expected one of "
                f"{sorted(_ID_SPACES)}"
            )


#: `REAL_FI` is the real archived FI datasets' own space
#: (`real_chain.REAL_ID_BASE`, 8000+), disjoint from the application
#: registry's 1001-1021 and the synthetic pilot's 7000-7013. It exists
#: because recording real evidence as `UNSPECIFIED` would say "the id
#: space is unknown" about ids this project assigns deliberately, and
#: recording it as `REGISTRY` would claim these are owner-approved
#: registry concepts. They are layout-verified, not approved.
_ID_SPACES: Final[frozenset[str]] = frozenset(
    {"REGISTRY", "SYNTHETIC_PILOT", "REAL_FI", "UNSPECIFIED"}
)


@dataclass(frozen=True)
class BatchCounterDelta:
    """How one batch moves each §6 counting unit.

    Separate units, because this project has already recorded how
    easily they are conflated - 153, 231, 4,056 and 2,183 all described
    different things in earlier reports.

    `affected_record_numbers` is a SET of record numbers rather than a
    count: distinct affected records cannot be summed across batches
    from per-batch counts if a record could appear in two batches. It
    cannot here (a record belongs to exactly one batch), but carrying
    the identities means the durable count is derived from identities
    rather than from an assumption about batching.
    """

    source_records_processed: int
    accepted_clean_records: int
    accepted_with_field_issues: int
    row_level_rejected_records: int
    invalid_field_occurrences: int
    valid_absent_values: int
    loaded_business_records: int
    affected_record_numbers: frozenset[int]

    def __post_init__(self) -> None:
        total = (
            self.accepted_clean_records
            + self.accepted_with_field_issues
            + self.row_level_rejected_records
        )
        if total != self.source_records_processed:
            raise ValueError(
                f"counting identity broken: "
                f"{self.source_records_processed} records processed "
                f"but {total} accounted for. A record that is neither "
                f"accepted nor rejected has been silently discarded."
            )
        if self.loaded_business_records != (
            self.accepted_clean_records
            + self.accepted_with_field_issues
        ):
            raise ValueError(
                "loaded records must equal accepted records: a "
                "row-level rejection is never loaded"
            )
        if len(self.affected_record_numbers) > (
            self.invalid_field_occurrences
        ):
            raise ValueError(
                "more distinct affected records than invalid field "
                "occurrences, which is arithmetically impossible"
            )


def counter_delta_for(
    outcomes: Sequence[RowOutcome],
) -> BatchCounterDelta:
    """Derive one batch's counter movement from its outcomes.

    Derived, never passed in: a caller that supplied its own figures
    could report a batch as clean while loading a rejection, and the
    whole point of durable counters is that they describe what was
    committed.
    """
    clean = with_issues = rejected = 0
    occurrences = absent = 0
    affected: set[int] = set()

    for outcome in outcomes:
        if not outcome.loaded:
            rejected += 1
        elif outcome.nulled_columns:
            with_issues += 1
        else:
            clean += 1
        for event in outcome.events:
            if event.is_defect:
                occurrences += 1
                affected.add(event.source_record_number)
            elif (
                event.classification
                is QuarantineClassification.VALID_ABSENT_VALUE
            ):
                absent += 1

    return BatchCounterDelta(
        source_records_processed=len(outcomes),
        accepted_clean_records=clean,
        accepted_with_field_issues=with_issues,
        row_level_rejected_records=rejected,
        invalid_field_occurrences=occurrences,
        valid_absent_values=absent,
        loaded_business_records=clean + with_issues,
        affected_record_numbers=frozenset(affected),
    )


_INSERT_EVENT: Final[str] = """
INSERT INTO sap_config.import_quarantine_event (
    import_run_id, dataset_id, dataset_version_id, source_file_id,
    source_checksum, mapping_version, processing_policy_version,
    source_record_number, source_line, source_column_position,
    business_column_id, business_column_id_space,
    business_column_name, source_header,
    quarantine_classification, validation_reason_code,
    applied_handling_policy, field_criticality, absence_kind,
    original_source_value, original_value_length,
    company_code, source_system, evidence_scope,
    financial_contribution, currency_code, source_currency_code
) VALUES (
    %s, %s, %s, %s, %s, %s, %s,
    %s, %s, %s,
    %s, %s,
    %s, %s,
    %s::sap_config.quarantine_classification, %s,
    %s, %s, %s,
    %s, %s,
    %s, %s, %s::sap_config.evidence_scope,
    %s, %s, %s
)
ON CONFLICT (
    dataset_version_id, import_run_id, source_file_id,
    source_record_number, COALESCE(source_column_position, -1),
    quarantine_classification
) DO NOTHING
"""

#: Create-or-advance in ONE statement.
#:
#: All columns move together because the CHECK constraints relate them:
#: `source_records_processed` must equal its three buckets and
#: `committed_record_checkpoint` must equal `source_records_processed`.
#: Incrementing one column per statement would violate the checks
#: between statements.
#:
#: `distinct_affected_records` is NOT incremented here - it is
#: recomputed from the event table, because distinct counts do not sum.
_UPSERT_COUNTERS: Final[str] = """
INSERT INTO sap_config.import_counter AS c (
    import_run_id,
    source_records_processed, accepted_clean_records,
    accepted_with_field_issues, row_level_rejected_records,
    invalid_field_occurrences, valid_absent_values,
    loaded_business_records, committed_record_checkpoint,
    distinct_affected_records, batches_committed, updated_at
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, now())
ON CONFLICT (import_run_id) DO UPDATE SET
    source_records_processed =
        c.source_records_processed + EXCLUDED.source_records_processed,
    accepted_clean_records =
        c.accepted_clean_records + EXCLUDED.accepted_clean_records,
    accepted_with_field_issues =
        c.accepted_with_field_issues
        + EXCLUDED.accepted_with_field_issues,
    row_level_rejected_records =
        c.row_level_rejected_records
        + EXCLUDED.row_level_rejected_records,
    -- Evidence-derived, therefore ASSIGNED not added: both are
    -- recomputed run-wide from the event table in the same
    -- transaction. See `_COUNT_FROM_EVIDENCE`.
    invalid_field_occurrences = EXCLUDED.invalid_field_occurrences,
    valid_absent_values = EXCLUDED.valid_absent_values,
    loaded_business_records =
        c.loaded_business_records + EXCLUDED.loaded_business_records,
    committed_record_checkpoint =
        c.committed_record_checkpoint
        + EXCLUDED.committed_record_checkpoint,
    distinct_affected_records = EXCLUDED.distinct_affected_records,
    batches_committed = c.batches_committed + 1,
    updated_at = now()
"""

#: Occurrences AND distinct affected records, both recomputed from the
#: evidence itself, for the WHOLE run.
#:
#: MEASURED DEFECT, fixed here. The first version summed occurrences
#: per batch while recomputing distinct-affected across the whole run,
#: and PostgreSQL refused the result:
#:
#:     new row for relation "import_counter" violates check constraint
#:     "import_counter_affected_within_occurrences"
#:     Failing row contains (QDURDIAG3, 5, 5, 0, 0, 0, 2, 5, 5, 0, ...)
#:
#: 0 occurrences and 2 distinct affected records - arithmetically
#: impossible, and it happened because the two figures were scoped
#: differently. Mixing a batch-scoped increment with a run-scoped
#: recomputation is the same error class as a reconciliation over an
#: unscoped `count(*)`: a count is meaningless until you say what it
#: counts over.
#:
#: Both are now run-scoped and both come from the event table, so the
#: counters are DERIVED from the evidence rather than tracked
#: alongside it. That also makes them correct after a resume, where
#: the pre-crash batches' events are already stored and the resumed
#: worker never saw them - a per-batch sum would have undercounted by
#: exactly the pre-crash batches, which is the Q-DUR defect returning
#: through the back door.
_COUNT_FROM_EVIDENCE: Final[str] = """
SELECT count(*) FILTER (WHERE counts_as_defect),
       count(DISTINCT source_record_number)
           FILTER (WHERE counts_as_defect),
       count(*) FILTER (
           WHERE quarantine_classification = 'VALID_ABSENT_VALUE'
       )
  FROM sap_config.import_quarantine_event
 WHERE import_run_id = %s
"""

_PREVENTED_REPLAY: Final[str] = """
UPDATE sap_config.import_counter
   SET prevented_source_replays = prevented_source_replays + %s,
       updated_at = now()
 WHERE import_run_id = %s
"""


class QuarantineStore:
    """Writes durable quarantine evidence and durable counters."""

    def __init__(self, context: EvidenceContext) -> None:
        self._ctx = context

    @property
    def context(self) -> EvidenceContext:
        return self._ctx

    def persist_events(
        self,
        cur: _Cursor,
        events: Sequence[QuarantineEvent],
        *,
        dataset_version_id: str,
        source_file_id: str,
        mapping_version: str,
        import_run_id: str,
    ) -> int:
        """Store one batch's events. Returns the number inserted.

        `ON CONFLICT DO NOTHING` against the identity index, so a
        replayed batch records no duplicate evidence (§4). The return
        value is therefore rows actually inserted, not rows offered -
        which is how replay prevention becomes observable rather than
        assumed.
        """
        inserted = 0
        for event in events:
            raw = event.original_source_value
            cur.execute(
                _INSERT_EVENT,
                (
                    import_run_id,
                    self._ctx.dataset_id,
                    dataset_version_id,
                    source_file_id,
                    self._ctx.source_checksum,
                    mapping_version,
                    self._ctx.processing_policy_version,
                    event.source_record_number,
                    event.source_line,
                    event.source_column_position,
                    event.business_column_id,
                    self._ctx.business_column_id_space,
                    event.business_column_name,
                    None,
                    event.classification.value,
                    event.validation_reason_code,
                    event.applied_handling_policy,
                    event.field_criticality,
                    event.absence_kind,
                    raw,
                    None if raw is None else len(raw),
                    event.company_code,
                    event.source_system,
                    event.evidence_scope,
                    event.financial_contribution,
                    event.currency_code,
                    None,
                ),
            )
            inserted += cur.rowcount
        return inserted

    def advance_counters(
        self,
        cur: _ReadCursor,
        delta: BatchCounterDelta,
        *,
        import_run_id: str,
    ) -> None:
        """Advance the durable counters for one committed batch.

        Must run in the batch's own transaction. The distinct
        affected-record count is read back from the event table rather
        than summed, because distinct counts do not sum.
        """
        # Read the evidence back, run-wide, INSIDE this transaction -
        # so it already includes the events this batch just wrote and
        # every event from earlier batches, including those a crashed
        # predecessor committed.
        cur.execute(_COUNT_FROM_EVIDENCE, (import_run_id,))
        row = cur.fetchone()
        occurrences, distinct_affected, absent = (
            (int(row[0]), int(row[1]), int(row[2]))
            if row
            else (0, 0, 0)
        )

        cur.execute(
            _UPSERT_COUNTERS,
            (
                import_run_id,
                delta.source_records_processed,
                delta.accepted_clean_records,
                delta.accepted_with_field_issues,
                delta.row_level_rejected_records,
                occurrences,
                absent,
                delta.loaded_business_records,
                # The checkpoint advances over committed REJECTED
                # records as well as accepted ones (§6), so it moves by
                # records PROCESSED - never by rows loaded.
                delta.source_records_processed,
                distinct_affected,
            ),
        )

    def note_prevented_replay(
        self, cur: _Cursor, *, import_run_id: str, count: int = 1
    ) -> None:
        """Record that a replay was refused (§6)."""
        if count < 0:
            raise ValueError("a prevented-replay count cannot be negative")
        cur.execute(_PREVENTED_REPLAY, (count, import_run_id))


def measure_counters(cur: _ReadCursor, import_run_id: str) -> dict[str, Any]:
    """Read the durable counters back. For verification, not for writing.

    Deliberately returns what the DATABASE holds, with no fallback to
    an in-memory figure: §5 says persisted state is authoritative and
    in-memory counters are for progress display only.
    """
    cur.execute(
        """
        SELECT source_records_processed, accepted_clean_records,
               accepted_with_field_issues, row_level_rejected_records,
               invalid_field_occurrences, distinct_affected_records,
               loaded_business_records, valid_absent_values,
               prevented_source_replays, committed_record_checkpoint,
               batches_committed
          FROM sap_config.import_counter
         WHERE import_run_id = %s
        """,
        (import_run_id,),
    )
    row = cur.fetchone()
    if row is None:
        return {}
    names = (
        "source_records_processed",
        "accepted_clean_records",
        "accepted_with_field_issues",
        "row_level_rejected_records",
        "invalid_field_occurrences",
        "distinct_affected_records",
        "loaded_business_records",
        "valid_absent_values",
        "prevented_source_replays",
        "committed_record_checkpoint",
        "batches_committed",
    )
    return {n: int(v) for n, v in zip(names, row, strict=True)}


def measure_financial_contribution(
    cur: _ReadCursor, import_run_id: str
) -> dict[str, Decimal]:
    """Per-currency financial contribution of rejected records.

    Per currency, never one aggregate: a single total across currencies
    is not a financial figure.
    """
    cur.execute(
        """
        SELECT currency_code, sum(financial_contribution)
          FROM sap_config.import_quarantine_event
         WHERE import_run_id = %s
           AND financial_contribution IS NOT NULL
         GROUP BY currency_code
         ORDER BY currency_code
        """,
        (import_run_id,),
    )
    rows = cur.fetchall() if hasattr(cur, "fetchall") else []
    return {str(c): Decimal(str(a)) for c, a in rows}
