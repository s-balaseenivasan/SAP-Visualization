"""Wave C5 - PostgreSQL bulk loading via COPY.

C4 hands this module typed business values. C5 writes them into
PostgreSQL using `COPY ... FROM STDIN`, in transactional batches, with
durable checkpoints, field- and row-level quarantine, and cancellation.

Three measured facts shape the whole design.

**1. The worker CANNOT COPY directly into the fact table.** Measured
2026-12-05 against `sap_provision_test`:

    SET LOCAL ROLE sap_worker;
    INSERT INTO sap_synthetic.fbl1n_line_item_synthetic ...
    -- ERROR: new row violates row-level security policy

The fact table has `ENABLE` *and* `FORCE ROW LEVEL SECURITY`, one policy
scoped `FOR SELECT`, and **no role holds `rolbypassrls`**. So a direct
COPY is not a design choice that was rejected - it is refused by the
database. The remedies that would "fix" it are all forbidden: granting
`BYPASSRLS`, dropping `FORCE`, or adding a permissive INSERT policy
would each reintroduce R-52. Instead the loader COPYs into a
**per-run staging table the worker owns**, then transfers into the
protected target through a controlled, authorized step (§9).

**2. Checkpoints are keyed to logical source records, never byte or line
offsets.** A quoted field may contain a newline, so a physical offset
does not identify a record: `splitlines()` on a 4-line CSV with one
multiline field reports 3 data rows where there are 2. Resuming from a
line offset would silently skip or repeat records (§10).

**3. Field-level quarantine is mandatory, not a nicety.** Measured over
all 1,392,252 FBL1N_6400 rows: 231 invalid date field occurrences fall
in only **96 records**, and those 96 carry **-26,718,793.56** - **2.45%**
of the -1,091,062,891.25 total. Rejecting them at row level would
understate an exact financial reference by 2.45%. So a bad OPTIONAL date
withholds the date and keeps the record (and its amount) in
reconciliation; a bad CRITICAL field rejects the record. The policy is
declared per concept per dataset, never globally (§3).

What this module refuses to do:

* It never interpolates an untrusted identifier. Table and column names
  are validated against the registry's own pattern and quoted, and the
  COPY target is composed only from allow-listed parts (§5).
* It never weakens a security control to make a load succeed or a
  benchmark look better (§8, §9).
* It never advances a checkpoint before the batch it describes is
  committed (§7).
* It never reports success from a return value alone. Counters are
  measured, and `LoadResult` has no `success` flag (§7, §8).
* It never writes to a protected database. `app.db.migration_safety`
  guards that independently, and `assert_target_is_disposable` makes the
  refusal explicit here too.
"""
from __future__ import annotations

import re
import threading
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Final, Protocol

from app.importer.conversion import (
    ConvertedRow,
    ConvertedValue,
    ValueStatus,
)

#: Identifier shape we are willing to emit into SQL. Deliberately
#: stricter than PostgreSQL allows and identical in spirit to
#: `app.columns.resolution._SAFE_IDENTIFIER`: an identifier failing this
#: never reaches SQL construction.
_SAFE_IDENTIFIER: Final = re.compile(r"^[a-z][a-z0-9_]{0,62}$")

#: Databases this loader must never write to. Mirrors
#: `app.db.migration_safety.PROTECTED_DATABASES`; duplicated on purpose
#: so a refactor of one does not silently unguard the other.
PROTECTED_DATABASES: Final[frozenset[str]] = frozenset({"sap_bench"})

#: COPY text-format sentinel for SQL NULL. A literal `\N`, which is why
#: every text value must escape a backslash.
COPY_NULL: Final[str] = r"\N"

#: Provenance columns stamped on every loaded row, in the order
#: `transfer_params` supplies their values. NOT business columns: they
#: answer "which import run produced this row", which a document number
#: cannot - two runs of the same source carry identical document
#: numbers, so a business value can never prove provenance.
PROVENANCE_COLUMNS: Final[tuple[str, ...]] = (
    "dataset_version_id",
    "import_run_id",
    "source_file_id",
    "mapping_version",
)

#: Batch sizes the owner named as BENCHMARK CANDIDATES (§8). Not
#: production defaults - the default is chosen from measurement.
BENCHMARK_BATCH_SIZES: Final[tuple[int, ...]] = (
    1_000,
    5_000,
    10_000,
    25_000,
    50_000,
)


class QuarantineLevel(str, Enum):
    """Whether a validation failure costs a field or the whole record."""

    FIELD = "FIELD"
    ROW = "ROW"


class FieldCriticality(str, Enum):
    """Why a field might be critical, so the reason is auditable.

    `OPTIONAL` is NOT the default anywhere: `FieldPolicy` requires an
    explicit criticality, because defaulting to optional would silently
    permit a NULL in a partitioning or authorization column.
    """

    IDENTITY = "IDENTITY"
    AUTHORIZATION = "AUTHORIZATION"
    PARTITIONING = "PARTITIONING"
    RECONCILIATION = "RECONCILIATION"
    OPTIONAL = "OPTIONAL"


CRITICAL_KINDS: Final[frozenset[FieldCriticality]] = frozenset(
    {
        FieldCriticality.IDENTITY,
        FieldCriticality.AUTHORIZATION,
        FieldCriticality.PARTITIONING,
        FieldCriticality.RECONCILIATION,
    }
)


class LoadState(str, Enum):
    """Import-run lifecycle. Mirrors the owner's §13 state list so D4
    reuses these names rather than inventing a competing model."""

    REGISTERED = "REGISTERED"
    IMPORTING = "IMPORTING"
    INTERRUPTED = "INTERRUPTED"
    FAILED = "FAILED"
    LOADED = "LOADED"
    VALIDATING = "VALIDATING"
    RECONCILIATION_FAILED = "RECONCILIATION_FAILED"
    READY_FOR_APPROVAL = "READY_FOR_APPROVAL"
    PUBLISHED = "PUBLISHED"
    SUPERSEDED = "SUPERSEDED"


#: States from which an interrupted run may resume. A FAILED or
#: RECONCILIATION_FAILED run must be diagnosed, not silently continued.
RESUMABLE_STATES: Final[frozenset[LoadState]] = frozenset(
    {LoadState.IMPORTING, LoadState.INTERRUPTED}
)


class LoadError(RuntimeError):
    """A load was refused or failed. Carries no partial success."""


class CancelledError(LoadError):
    """The operator cancelled the load. Distinct from a failure: an
    interrupted run is resumable, a failed one needs diagnosis."""


def quote_identifier(name: str) -> str:
    """Validate then double-quote a single SQL identifier.

    Validation first, quoting second. Quoting alone makes injection
    awkward rather than impossible, and a name that fails the registry's
    own pattern has no business reaching SQL at all.
    """
    if not isinstance(name, str) or not _SAFE_IDENTIFIER.match(name):
        raise LoadError(
            f"unsafe SQL identifier {name!r}: must match "
            f"{_SAFE_IDENTIFIER.pattern}. Identifiers are validated, "
            f"never interpolated from untrusted input."
        )
    return f'"{name}"'


def qualified_table(schema: str, table: str) -> str:
    """A schema-qualified table name, both parts validated."""
    return f"{quote_identifier(schema)}.{quote_identifier(table)}"


def assert_target_is_disposable(database: str) -> None:
    """Refuse a protected database as a load target.

    `sap_bench` holds the benchmark evidence - 1,392,252 real rows summing
    to -1,091,062,891.25. A loader that can write to it can destroy the
    only independent check on every financial claim in the project.
    """
    if database in PROTECTED_DATABASES:
        raise LoadError(
            f"{database!r} is PROTECTED and must never be a load target. "
            f"It holds the benchmark reference that every financial "
            f"claim is checked against."
        )


def encode_copy_text(value: str | int | Decimal | date | None) -> str:
    """Render one value for COPY's text format.

    Text format, not binary: it is driver-portable and inspectable, and
    a malformed field fails loudly instead of being misread as the next
    column's bytes.

    Escaping is NOT optional. A line-item text containing a TAB would
    otherwise become an extra column - and 202 real MB51 rows contain
    exactly that. A backslash must be escaped FIRST, or escaping the
    others would double-escape it.
    """
    if value is None:
        return COPY_NULL
    if isinstance(value, Decimal):
        # str(Decimal) never uses exponent notation for our scale and
        # preserves the exact digits. float() would not.
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        # Before int: bool is a subclass of int, and `True` must not
        # become `1` in a boolean column.
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    text = text.replace("\\", "\\\\")
    text = text.replace("\t", "\\t")
    text = text.replace("\n", "\\n")
    text = text.replace("\r", "\\r")
    return text


@dataclass(frozen=True)
class FieldPolicy:
    """What to do when ONE business column fails validation.

    `criticality` has no default: see `FieldCriticality`.
    """

    business_column_id: int
    physical_column: str
    criticality: FieldCriticality
    #: True only when the dataset policy explicitly permits a NULL in
    #: this column after a field-level quarantine (§3).
    null_substitution_permitted: bool = False

    def __post_init__(self) -> None:
        quote_identifier(self.physical_column)
        if self.criticality in CRITICAL_KINDS and (
            self.null_substitution_permitted
        ):
            raise ValueError(
                f"{self.physical_column!r}: null substitution permitted "
                f"on a {self.criticality.value} field. A NULL in an "
                f"identity, authorization, partitioning or "
                f"reconciliation column is a row-level failure, not a "
                f"recoverable field (owner decision 2026-12-05 §3)."
            )

    @property
    def level(self) -> QuarantineLevel:
        if self.criticality in CRITICAL_KINDS:
            return QuarantineLevel.ROW
        return QuarantineLevel.FIELD


@dataclass(frozen=True)
class LoadTarget:
    """Where a batch is written, and under what identity.

    The four identity fields are required, not optional: without them a
    loaded row cannot be tied to the file, mapping and run that produced
    it, and D2's replay protection has nothing to key on.
    """

    schema: str
    table: str
    staging_schema: str
    columns: tuple[str, ...]
    dataset_version_id: str
    mapping_version: str
    source_file_id: str
    import_run_id: str

    def __post_init__(self) -> None:
        if not self.columns:
            raise ValueError(
                "a load target with no columns would COPY nothing and "
                "report success"
            )
        for c in self.columns:
            quote_identifier(c)
        if len(set(self.columns)) != len(self.columns):
            dupes = sorted(
                {c for c in self.columns if self.columns.count(c) > 1}
            )
            raise ValueError(
                f"duplicate target columns {dupes}: COPY would silently "
                f"write one of them twice"
            )
        quote_identifier(self.schema)
        quote_identifier(self.table)
        quote_identifier(self.staging_schema)
        for name, val in (
            ("dataset_version_id", self.dataset_version_id),
            ("mapping_version", self.mapping_version),
            ("source_file_id", self.source_file_id),
            ("import_run_id", self.import_run_id),
        ):
            if not val:
                raise ValueError(
                    f"{name} is required: a loaded row that cannot be "
                    f"tied to its file, mapping and run cannot be "
                    f"reconciled or replay-protected"
                )

    @property
    def staging_table(self) -> str:
        """A per-run staging table name, so two runs never collide."""
        suffix = re.sub(r"[^a-z0-9]+", "_", self.import_run_id.lower())
        name = f"stg_{self.table}_{suffix}"[:63]
        quote_identifier(name)
        return name

    def staging_fqn(self) -> str:
        return qualified_table(self.staging_schema, self.staging_table)

    def target_fqn(self) -> str:
        return qualified_table(self.schema, self.table)

    def copy_statement(self) -> str:
        """`COPY ... FROM STDIN` against the STAGING table.

        Every identifier here has passed `quote_identifier`. The column
        list is explicit: a bare `COPY table FROM STDIN` binds to the
        table's current column ORDER, so adding a column later would
        silently shift every value by one.
        """
        cols = ", ".join(quote_identifier(c) for c in self.columns)
        return (
            f"COPY {self.staging_fqn()} ({cols}) "
            f"FROM STDIN WITH (FORMAT text)"
        )


class QuarantineClassification(str, Enum):
    """The seven outcomes migration `0025` stores, one per §2 member.

    `VALID_ABSENT_VALUE` and `UNMAPPED_SOURCE_FIELD` are deliberately
    present and deliberately NOT defects: the owner's §2 is explicit
    that *"valid absent values and unmapped fields must not
    automatically be counted as defects."* That is the same error class
    that made 4,056 SAP null-date sentinels look like 4,056 defects and
    buried the 139 that were real.

    `counts_as_defect` is a GENERATED column in the database, derived
    from this value, so a caller cannot record a sentinel as a defect
    even by mistake. `is_defect` here mirrors that derivation and a
    test pins the two against each other.
    """

    ROW_LEVEL_REJECTION = "ROW_LEVEL_REJECTION"
    FIELD_LEVEL_QUARANTINE = "FIELD_LEVEL_QUARANTINE"
    INVALID_SOURCE_FIELD_OCCURRENCE = "INVALID_SOURCE_FIELD_OCCURRENCE"
    VALID_ABSENT_VALUE = "VALID_ABSENT_VALUE"
    UNMAPPED_SOURCE_FIELD = "UNMAPPED_SOURCE_FIELD"
    UNPARSEABLE_VALUE = "UNPARSEABLE_VALUE"
    MALFORMED_RECORD = "MALFORMED_RECORD"

    @property
    def is_defect(self) -> bool:
        return self not in _NOT_DEFECTS


_NOT_DEFECTS: Final[frozenset[QuarantineClassification]] = frozenset(
    {
        QuarantineClassification.VALID_ABSENT_VALUE,
        QuarantineClassification.UNMAPPED_SOURCE_FIELD,
    }
)


@dataclass(frozen=True)
class QuarantineEvent:
    """ONE durable quarantine event, ready to persist (Q-DUR).

    WHY THIS EXISTS

    `RowOutcome.reasons` was a tuple of FORMATTED STRINGS -
    `"clearing_date: DATE_IMPLAUSIBLE_YEAR"`. That is readable and
    useless: the business column id, the source position, the original
    value and the absence kind had all been discarded into prose by the
    time anything could store them. Measured consequence: quarantine
    evidence existed only in memory and died with the worker process
    (blocker Q-DUR).

    So the planner now emits structured events as well. The strings are
    RETAINED alongside, because `RowOutcome.reasons` is already read by
    the reconciliation engine and the stats counters - replacing them
    would have been a second change riding along with this one.

    `original_source_value` is the exact delivered text. A
    reconciliation dispute is settled by comparing the stored value
    against the source, and re-reading a 7 GiB file to recover it is
    not a plan. The COMPLETE record is deliberately not duplicated.
    """

    source_record_number: int
    classification: QuarantineClassification
    validation_reason_code: str
    applied_handling_policy: str
    business_column_id: int | None = None
    business_column_name: str | None = None
    source_column_position: int | None = None
    source_line: int | None = None
    field_criticality: str | None = None
    absence_kind: str | None = None
    original_source_value: str | None = None
    company_code: str | None = None
    source_system: str | None = None
    financial_contribution: Decimal | None = None
    currency_code: str | None = None

    def __post_init__(self) -> None:
        if not self.validation_reason_code:
            raise ValueError(
                f"record {self.source_record_number}: a quarantine "
                f"event without a reason code cannot be acted on"
            )
        if not self.applied_handling_policy:
            raise ValueError(
                f"record {self.source_record_number}: a quarantine "
                f"event must say what was DONE about it, not only "
                f"what was wrong"
            )
        # Mirrors the database CHECK. An amount with no currency basis
        # is not a financial figure, and this project does not
        # aggregate across currencies.
        if (
            self.financial_contribution is not None
            and self.currency_code is None
        ):
            raise ValueError(
                f"record {self.source_record_number}: a financial "
                f"contribution requires its currency basis"
            )
        # Mirrors `quarantine_mapped_has_business_name`.
        unmapped = (
            self.classification
            is QuarantineClassification.UNMAPPED_SOURCE_FIELD
        )
        if unmapped and self.business_column_id is not None:
            raise ValueError(
                f"record {self.source_record_number}: an unmapped "
                f"source field cannot carry a business column id"
            )
        if not unmapped and not self.business_column_name:
            raise ValueError(
                f"record {self.source_record_number}: a mapped "
                f"quarantine event must name its English business "
                f"column"
            )

    @property
    def is_defect(self) -> bool:
        return self.classification.is_defect

    @property
    def evidence_scope(self) -> str:
        """`RESTRICTED` when the company could not be established.

        §3: a record whose company scope cannot be established gets a
        restricted administrative scope and is never served through
        ordinary historical retrieval. Defaulting it to the run's
        company would assert an authorization fact nobody read from
        the record.
        """
        return "COMPANY_SCOPED" if self.company_code else "RESTRICTED"


@dataclass(frozen=True)
class RowOutcome:
    """What happened to ONE source record."""

    source_record_number: int
    loaded: bool
    level: QuarantineLevel | None = None
    reasons: tuple[str, ...] = ()
    nulled_columns: tuple[str, ...] = ()
    #: Structured, persistable counterpart of `reasons`. Empty for a
    #: clean record. See `QuarantineEvent`.
    events: tuple[QuarantineEvent, ...] = ()

    def __post_init__(self) -> None:
        if not self.loaded and self.level is not QuarantineLevel.ROW:
            raise ValueError(
                f"record {self.source_record_number}: not loaded but not "
                f"row-quarantined. A record that is neither loaded nor "
                f"quarantined has been silently discarded."
            )
        if self.level is not None and not self.reasons:
            raise ValueError(
                f"record {self.source_record_number}: quarantined "
                f"without a reason"
            )


@dataclass
class Checkpoint:
    """Durable resume position, in LOGICAL source records.

    Deliberately not a byte or line offset: a quoted field may contain a
    newline, so a physical offset does not identify a record (§10).

    `source_layout_fingerprint` and `mapping_version` are carried so a
    resume can REFUSE when the source or mapping changed underneath it.
    """

    import_run_id: str
    source_file_id: str
    source_layout_fingerprint: str
    mapping_version: str
    records_committed: int = 0
    batches_committed: int = 0
    state: LoadState = LoadState.REGISTERED

    def advance(self, *, records: int) -> None:
        if records < 0:
            raise LoadError("a checkpoint cannot move backwards")
        self.records_committed += records
        self.batches_committed += 1

    def may_resume_from(
        self, *, fingerprint: str, mapping_version: str
    ) -> None:
        """Refuse an incompatible resume. Raises, never warns.

        A changed source file or mapping version must not silently
        continue: the already-committed records were produced under the
        OLD layout, so continuing mixes two interpretations of the same
        table (§10).
        """
        if self.state not in RESUMABLE_STATES:
            raise LoadError(
                f"run {self.import_run_id} is in state "
                f"{self.state.value}, which is not resumable "
                f"({sorted(s.value for s in RESUMABLE_STATES)}). A "
                f"failed run needs diagnosis, not continuation."
            )
        if fingerprint != self.source_layout_fingerprint:
            raise LoadError(
                f"source layout changed: checkpoint recorded "
                f"{self.source_layout_fingerprint!r}, file now "
                f"{fingerprint!r}. The {self.records_committed} "
                f"committed records were read under the OLD layout; "
                f"continuing would mix two interpretations."
            )
        if mapping_version != self.mapping_version:
            raise LoadError(
                f"mapping version changed: checkpoint recorded "
                f"{self.mapping_version!r}, now {mapping_version!r}. "
                f"Committed records used the old mapping."
            )


@dataclass
class LoadStats:
    """Mutually exclusive counters (§12).

    No `success` flag, by the same reasoning as `ConversionStats`: the
    owner's §8 says not to rely on PASS labels or success messages.
    """

    records_discovered: int = 0
    records_accepted_clean: int = 0
    records_accepted_with_field_quarantine: int = 0
    records_rejected_row_level: int = 0
    records_copied: int = 0
    batches_committed: int = 0
    field_quarantine_occurrences: int = 0
    nulls_substituted: int = 0
    by_reason: dict[str, int] = field(default_factory=dict)
    amount_total_accepted: Decimal = Decimal("0")
    amount_total_rejected: Decimal = Decimal("0")

    @property
    def records_accepted(self) -> int:
        return (
            self.records_accepted_clean
            + self.records_accepted_with_field_quarantine
        )

    @property
    def accounted_for(self) -> int:
        """Every discovered record must land in exactly one bucket."""
        return self.records_accepted + self.records_rejected_row_level

    def reconciles(self) -> bool:
        """True when no record was silently lost.

        This is a COUNTING identity, not a financial reconciliation, and
        deliberately not named `success`.
        """
        return self.accounted_for == self.records_discovered

    def note(self, reason: str) -> None:
        self.by_reason[reason] = self.by_reason.get(reason, 0) + 1


class _Cursor(Protocol):
    """The cursor surface this module uses.

    `fetchall` is declared because `assert_policies_match_schema` reads
    `information_schema`. mypy caught its absence - a Protocol that
    omits a method the code calls gives false confidence, not safety.
    """

    def execute(self, query: str, params: Any = ..., /) -> Any: ...
    def copy(self, statement: str, /) -> Any: ...
    def fetchall(self) -> Sequence[Any]: ...


class _FenceCursor(Protocol):
    """The cursor surface a FENCE uses - narrower than `_Cursor`.

    `ImportFence.advance` declared its parameter as `_Cursor`, which
    requires `copy()`. A fence never copies: `ClaimStore.advance` runs
    one UPDATE and reads `rowcount`. The over-wide requirement made
    `ClaimStore` structurally incompatible with the very Protocol it
    exists to satisfy, so mypy rejected
    `CopyLoader(..., fence=ClaimStore())` - correctly. The integration
    suite passed it regardless because `mypy app` does not check
    `tests/`, so the mismatch stayed invisible until a module inside
    `app/` wired the two together (`app/importer/worker.py`).

    Declaring what the fence actually needs is the fix. Widening
    `ClaimStore` with a `copy` method it would never use, or silencing
    the call with `# type: ignore`, would both have hidden a genuine
    statement about which capabilities the fence requires - and a
    `# type: ignore` is a review flag in this project, having already
    concealed one crash.
    """

    def execute(self, query: str, params: Any = ..., /) -> Any: ...
    @property
    def rowcount(self) -> int: ...


class ImportFence(Protocol):
    """Ownership proof that must be revalidated on every durable write.

    WHY THIS IS A PROTOCOL AND NOT A CONCRETE CLASS

    `app.importer.claims.ClaimStore` implements it. Declaring it
    structurally here keeps `loading` from importing `claims`, which
    would be circular: `claims` already needs nothing from this module,
    and the dependency direction matters more than the convenience.

    WHY THE LOADER NEEDS ONE AT ALL

    `Checkpoint.advance()` is an in-memory call. It cannot refuse a
    worker whose ownership was taken over, so a loader without a fence
    will happily COPY and transfer business records on behalf of a stale
    worker - the checkpoint being refused afterwards does not un-commit
    the rows.

    The fence's `advance` runs INSIDE the batch transaction, so a stale
    token makes the whole batch - COPY, transfer and counters - roll
    back together. That is what makes "a stale worker must not be able
    to commit business records" true rather than merely intended.
    """

    def advance(
        self,
        cur: _FenceCursor,
        *,
        import_run_id: str,
        fencing_token: int,
        records: int,
    ) -> None: ...


class QuarantineSink(Protocol):
    """Durable quarantine evidence and durable counters (Q-DUR).

    Structural, like `ImportFence`, so `loading` does not import
    `quarantine_store` - which imports `loading` for
    `QuarantineEvent` and `RowOutcome`. The dependency direction
    matters more than the convenience.

    A loader built WITHOUT a sink still loads correctly but records no
    durable evidence, which is the state blocker Q-DUR describes: the
    counts exist in `LoadStats` and die with the process. Production
    callers must pass one.
    """

    def persist_events(
        self,
        cur: Any,
        events: Sequence[Any],
        *,
        dataset_version_id: str,
        source_file_id: str,
        mapping_version: str,
        import_run_id: str,
    ) -> int: ...

    def advance_counters(
        self, cur: Any, delta: Any, *, import_run_id: str
    ) -> None: ...


class CancellationToken:
    """Cooperative cancellation (§5).

    Thread-safe because a cancel arrives from a different thread than the
    load loop. A load observes it at BATCH boundaries, so cancellation
    never leaves a half-written batch: the current batch either commits
    whole or rolls back whole.
    """

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise CancelledError(
                "load cancelled by operator; the in-flight batch was "
                "rolled back and the checkpoint was not advanced"
            )


@dataclass(frozen=True)
class BatchPlan:
    """One batch's rows, already split field/row quarantine."""

    copy_payload: str
    outcomes: tuple[RowOutcome, ...]
    record_count: int

    @property
    def loadable(self) -> int:
        return sum(1 for o in self.outcomes if o.loaded)


class RowPlanner:
    """Applies the per-concept quarantine policy to converted rows.

    Separated from the database so the policy is testable without
    PostgreSQL, and so a policy change cannot accidentally depend on
    connection state.
    """

    def __init__(
        self,
        target: LoadTarget,
        policies: Sequence[FieldPolicy],
        *,
        amount_column_id: int | None = None,
    ) -> None:
        if not policies:
            raise LoadError(
                "no field policies: every target column needs an "
                "explicit criticality, or a NULL could reach a "
                "partitioning or authorization column unnoticed"
            )
        by_id: dict[int, FieldPolicy] = {}
        for p in policies:
            if p.business_column_id in by_id:
                raise LoadError(
                    f"duplicate policy for business column "
                    f"{p.business_column_id}"
                )
            by_id[p.business_column_id] = p
        missing = set(target.columns) - {
            p.physical_column for p in policies
        }
        if missing:
            raise LoadError(
                f"target columns without a field policy: "
                f"{sorted(missing)}. An unpoliced column cannot be "
                f"quarantined correctly."
            )
        self._target = target
        self._by_id = by_id
        self._policies = tuple(policies)
        self._order = tuple(
            next(
                p
                for p in policies
                if p.physical_column == c
            )
            for c in target.columns
        )
        self._amount_column_id = amount_column_id

    @property
    def policies(self) -> tuple[FieldPolicy, ...]:
        return self._policies

    def plan_row(
        self, row: ConvertedRow, *, record_number: int
    ) -> tuple[RowOutcome, str | None]:
        """Decide one record's fate and render its COPY line.

        Returns `(outcome, copy_line_or_None)`. A row-quarantined record
        yields `None` for the line but still returns an outcome, so it
        is counted and reported rather than vanishing.
        """
        by_id = row.by_id()
        reasons: list[str] = []
        nulled: list[str] = []
        fields: list[str] = []
        events: list[QuarantineEvent] = []
        fatal = False

        # Scope is read from the RECORD, not assumed from the run. A
        # record whose company failed to convert has no company to
        # authorise against, so `QuarantineEvent.evidence_scope`
        # becomes RESTRICTED rather than inheriting the run's company
        # (§3). Filter and authorise on company code, never plant code.
        company = self._scope_value(by_id, "company_code")
        source_system = self._scope_value(by_id, "source_system")
        amount = self.amount_of(row)
        currency = self._scope_value(by_id, "transaction_currency_code")

        def record(
            policy: FieldPolicy,
            cv: ConvertedValue | None,
            classification: QuarantineClassification,
            reason_code: str,
            handling: str,
        ) -> None:
            """Append one structured event for this field."""
            events.append(
                QuarantineEvent(
                    source_record_number=record_number,
                    classification=classification,
                    validation_reason_code=reason_code,
                    applied_handling_policy=handling,
                    business_column_id=policy.business_column_id,
                    business_column_name=policy.physical_column,
                    source_column_position=(
                        cv.source_position if cv is not None else None
                    ),
                    source_line=row.source_line,
                    field_criticality=policy.criticality.value,
                    absence_kind=(
                        cv.absence.value
                        if cv is not None and cv.absence
                        else None
                    ),
                    original_source_value=(
                        cv.raw if cv is not None else None
                    ),
                    company_code=company,
                    source_system=source_system,
                    # The financial contribution travels only with a
                    # ROW-level rejection: that is the unit in which a
                    # record's amount is lost. Attaching it to every
                    # field event would double-count a record with two
                    # bad fields.
                    financial_contribution=(
                        amount
                        if classification
                        is QuarantineClassification.ROW_LEVEL_REJECTION
                        and currency
                        else None
                    ),
                    currency_code=(
                        currency
                        if classification
                        is QuarantineClassification.ROW_LEVEL_REJECTION
                        else None
                    ),
                )
            )

        for policy in self._order:
            cv = by_id.get(policy.business_column_id)
            if cv is None:
                # A mapped column absent from the converted row is a
                # mapping/layout inconsistency, not a data defect.
                fatal = True
                reasons.append(
                    f"{policy.physical_column}: no converted value "
                    f"(mapping inconsistency)"
                )
                record(
                    policy,
                    None,
                    QuarantineClassification.MALFORMED_RECORD,
                    "NO_CONVERTED_VALUE",
                    "QUARANTINE_ROW",
                )
                fields.append(COPY_NULL)
                continue

            if cv.status is ValueStatus.CONVERTED:
                fields.append(encode_copy_text(cv.value))
                continue

            if cv.status is ValueStatus.ABSENT:
                if policy.level is QuarantineLevel.ROW:
                    fatal = True
                    reasons.append(
                        f"{policy.physical_column}: absent "
                        f"({cv.absence.value if cv.absence else '?'}) "
                        f"in a {policy.criticality.value} field"
                    )
                    record(
                        policy,
                        cv,
                        QuarantineClassification.ROW_LEVEL_REJECTION,
                        f"ABSENT_IN_{policy.criticality.value}_FIELD",
                        "QUARANTINE_ROW",
                    )
                else:
                    # NOT a defect. An empty source field is not a
                    # data-quality problem, and an SAP null-date
                    # sentinel is recorded as ABSENT rather than
                    # quarantined - 4,056 of them counted as defects
                    # would bury the 139 that are real.
                    record(
                        policy,
                        cv,
                        QuarantineClassification.VALID_ABSENT_VALUE,
                        (
                            cv.absence.value
                            if cv.absence
                            else "ABSENT_UNSPECIFIED"
                        ),
                        "RECORD_AS_ABSENT",
                    )
                fields.append(COPY_NULL)
                continue

            # QUARANTINED
            reason = cv.reason.value if cv.reason else "UNKNOWN"
            if policy.level is QuarantineLevel.ROW:
                fatal = True
                reasons.append(
                    f"{policy.physical_column}: {reason} in a "
                    f"{policy.criticality.value} field"
                )
                record(
                    policy,
                    cv,
                    QuarantineClassification.ROW_LEVEL_REJECTION,
                    reason,
                    "QUARANTINE_ROW",
                )
                fields.append(COPY_NULL)
                continue
            if not policy.null_substitution_permitted:
                fatal = True
                reasons.append(
                    f"{policy.physical_column}: {reason} and null "
                    f"substitution is NOT permitted for this column"
                )
                record(
                    policy,
                    cv,
                    QuarantineClassification.ROW_LEVEL_REJECTION,
                    reason,
                    "QUARANTINE_ROW_SUBSTITUTION_FORBIDDEN",
                )
                fields.append(COPY_NULL)
                continue
            reasons.append(f"{policy.physical_column}: {reason}")
            nulled.append(policy.physical_column)
            record(
                policy,
                cv,
                QuarantineClassification.FIELD_LEVEL_QUARANTINE,
                reason,
                "SUBSTITUTE_NULL",
            )
            fields.append(COPY_NULL)

        if fatal:
            # A rejected record's FIELD-level events are dropped: the
            # record is not loaded, so "accepted with a nulled field"
            # never happened to it. Keeping them would double-count the
            # record as both rejected and field-quarantined, which the
            # counter CHECK `records_accounted_for` would then refuse.
            return (
                RowOutcome(
                    source_record_number=record_number,
                    loaded=False,
                    level=QuarantineLevel.ROW,
                    reasons=tuple(reasons),
                    events=tuple(
                        e
                        for e in events
                        if e.classification
                        is not QuarantineClassification
                        .FIELD_LEVEL_QUARANTINE
                    ),
                ),
                None,
            )

        return (
            RowOutcome(
                source_record_number=record_number,
                loaded=True,
                level=(
                    QuarantineLevel.FIELD if nulled else None
                ),
                reasons=tuple(reasons) if nulled else (),
                nulled_columns=tuple(nulled),
                events=tuple(events),
            ),
            "\t".join(fields),
        )

    def _scope_value(
        self, by_id: Mapping[int, ConvertedValue], canonical: str
    ) -> str | None:
        """A successfully CONVERTED scope value, or None.

        None means "could not be established from this record", which
        is why it drives `RESTRICTED` evidence scope rather than being
        filled in from the run.
        """
        policy = next(
            (
                p
                for p in self._policies
                if p.physical_column == canonical
            ),
            None,
        )
        if policy is None:
            return None
        cv = by_id.get(policy.business_column_id)
        if cv is None or cv.status is not ValueStatus.CONVERTED:
            return None
        return str(cv.value) if cv.value is not None else None

    def amount_of(self, row: ConvertedRow) -> Decimal:
        """The record's reconciliation amount, or 0 when not applicable.

        Used to measure the financial contribution of quarantined
        records (§12), which is how the 2.45% figure was established.
        """
        if self._amount_column_id is None:
            return Decimal("0")
        cv = row.by_id().get(self._amount_column_id)
        if cv is None or cv.status is not ValueStatus.CONVERTED:
            return Decimal("0")
        if isinstance(cv.value, Decimal):
            return cv.value
        return Decimal("0")

    def plan_batch(
        self,
        rows: Sequence[ConvertedRow],
        *,
        first_record_number: int,
    ) -> BatchPlan:
        lines: list[str] = []
        outcomes: list[RowOutcome] = []
        for offset, row in enumerate(rows):
            outcome, line = self.plan_row(
                row, record_number=first_record_number + offset
            )
            outcomes.append(outcome)
            if line is not None:
                lines.append(line)
        payload = "".join(f"{line}\n" for line in lines)
        return BatchPlan(
            copy_payload=payload,
            outcomes=tuple(outcomes),
            record_count=len(rows),
        )


@dataclass(frozen=True)
class LoadResult:
    """Outcome of a load. No `success` flag - read the counters."""

    stats: LoadStats
    checkpoint: Checkpoint
    state: LoadState

    @property
    def counts_reconcile(self) -> bool:
        return self.stats.reconciles()


def batched(
    rows: Iterable[ConvertedRow], size: int
) -> Iterator[list[ConvertedRow]]:
    """Group a stream into batches without materialising it.

    `size` is validated: a zero or negative batch size would loop
    forever or commit nothing while reporting success.
    """
    if size <= 0:
        raise LoadError(f"batch size must be positive, got {size}")
    chunk: list[ConvertedRow] = []
    for row in rows:
        chunk.append(row)
        if len(chunk) >= size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def staging_ddl(target: LoadTarget) -> str:
    """DDL for the per-run staging table.

    `LIKE ... INCLUDING DEFAULTS` copies column types from the real
    target so staging cannot drift from it, but deliberately NOT
    `INCLUDING CONSTRAINTS` or `INCLUDING INDEXES`: staging holds rows
    mid-validation, and a constraint failure there would abort the COPY
    for the whole batch instead of letting the controlled transfer
    report which rows failed.

    `UNLOGGED` because staging is rebuilt on resume, never recovered -
    which also removes its WAL cost from the load (§8, measured).
    """
    # `INCLUDING IDENTITY` is not decoration. Measured: once the fact
    # table gained `fact_id bigint GENERATED ALWAYS AS IDENTITY`
    # (revision 0021), a bare `LIKE ... INCLUDING DEFAULTS` copied that
    # column's NOT NULL **without** its generator, and every COPY failed
    # with "null value in column fact_id violates not-null constraint" -
    # a staging table that can never accept a row.
    #
    # With IDENTITY included, staging mints its own surrogate values.
    # They are never transferred: `transfer_sql` lists the business and
    # provenance columns explicitly, so the TARGET generates the keys it
    # keeps and staging's are discarded with the table.
    return (
        f"CREATE UNLOGGED TABLE IF NOT EXISTS {target.staging_fqn()} "
        f"(LIKE {target.target_fqn()} "
        f"INCLUDING DEFAULTS INCLUDING IDENTITY)"
    )


def transfer_sql(target: LoadTarget) -> str:
    """Authorized staging -> protected target transfer (§9).

    This is the controlled step that replaces a direct COPY, which the
    database refuses: measured 2026-12-05, `sap_worker` inserting into
    the RLS-FORCED fact table raises
    "new row violates row-level security policy".

    The transfer does not bypass RLS - it runs as a role permitted to
    insert, with the company and source scope set, so every row is still
    policy-checked. Nothing here grants BYPASSRLS or drops FORCE.
    """
    cols = ", ".join(quote_identifier(c) for c in target.columns)
    # Provenance is stamped HERE rather than encoded into every COPY
    # line. Two reasons: the values are constant for the whole run, so
    # repeating them per row would add four strings to each of
    # 1.4 million lines; and the identity lives on `LoadTarget`, which
    # already validates that all four are non-empty, so a row cannot
    # acquire provenance the target does not have.
    #
    # Values are BOUND, not interpolated - see the %s placeholders and
    # `transfer_params`. A dataset version id is caller-supplied data.
    prov = ", ".join(
        quote_identifier(c) for c in PROVENANCE_COLUMNS
    )
    # noqa justification (S608): every component of this statement is a
    # SQL IDENTIFIER that has already passed `quote_identifier` - which
    # validates against ^[a-z][a-z0-9_]{0,62}$ and THEN quotes. No VALUE
    # is interpolated anywhere: row data reaches the database only
    # through COPY's typed stream, and the four provenance values are
    # bound parameters. Identifiers cannot be bound as parameters in
    # PostgreSQL, so validated composition is the correct construction
    # here, not a shortcut around one.
    return (
        f"INSERT INTO {target.target_fqn()} "  # noqa: S608
        f"({cols}, {prov}) "
        f"SELECT {cols}, %s, %s, %s, %s FROM {target.staging_fqn()}"
    )


def transfer_params(target: LoadTarget) -> tuple[str, str, str, str]:
    """Bound values for `transfer_sql`, in the same order.

    Kept beside the statement so the two cannot drift apart: a
    mismatched order would stamp an import run id into the mapping
    version column, which type-checks and is wrong.
    """
    return (
        target.dataset_version_id,
        target.import_run_id,
        target.source_file_id,
        target.mapping_version,
    )


def truncate_staging_sql(target: LoadTarget) -> str:
    return f"TRUNCATE {target.staging_fqn()}"


def drop_staging_sql(target: LoadTarget) -> str:
    """DDL to remove a run's staging table once it is finished with.

    WHY THIS IS NEEDED

    Staging tables are per-run, so without a drop they accumulate one
    per import forever. Measured: 57 orphaned tables in
    `sap_staging` after one test session, which also inflated an
    unrelated conformance count from 18 tables to 75 - a leak that
    showed up first as a confusing number somewhere else.

    WHY IT IS NOT AUTOMATIC

    `CopyLoader.load` deliberately does NOT call this. A run that was
    interrupted still owns its staging table, and the resume path calls
    `prepare()` expecting it to exist. Dropping on exit would mean a
    crash mid-load destroys the structure the resume needs, so the drop
    belongs at the point where the caller knows the run is finished -
    after reconciliation, or when abandoning a failed run.

    It is UNLOGGED and per-run, so dropping it loses no durable data:
    every committed row is already in the target table.
    """
    return f"DROP TABLE IF EXISTS {target.staging_fqn()}"


NULLABILITY_SQL: Final[str] = """
SELECT column_name, is_nullable
  FROM information_schema.columns
 WHERE table_schema = %s AND table_name = %s
"""


def assert_policies_match_schema(
    cur: _Cursor,
    target: LoadTarget,
    policies: Sequence[FieldPolicy],
) -> None:
    """Refuse a policy that the database schema contradicts.

    Found by execution, 2026-12-05: a `FieldPolicy` declaring
    `null_substitution_permitted=True` for `document_date` passed every
    unit test and then failed mid-COPY with

        null value in column "document_date" violates not-null constraint

    A policy that promises a recoverable field-level quarantine on a
    `NOT NULL` column is not a lenient policy - it is a **row-level
    rejection discovered at the worst possible moment**, after the batch
    has been encoded and sent. Worse, the failure aborts the whole batch,
    so one bad optional date would reject thousands of sound records.

    So the policy is checked against `information_schema` before any
    load. The remedy is never to drop the constraint: if the schema says
    a column is mandatory, the correct policy is `ROW` level, and making
    it nullable is a schema decision requiring a migration and approval.
    """
    cur.execute(NULLABILITY_SQL, (target.schema, target.table))
    rows = cur.fetchall()
    nullable = {str(name): (flag == "YES") for name, flag in rows}
    if not nullable:
        raise LoadError(
            f"{target.target_fqn()} has no columns in "
            f"information_schema: the target table does not exist, so a "
            f"load would create nothing while reporting success"
        )

    problems: list[str] = []
    for p in policies:
        if p.physical_column not in nullable:
            problems.append(
                f"{p.physical_column}: not a column of "
                f"{target.target_fqn()}"
            )
            continue
        if p.null_substitution_permitted and not nullable[
            p.physical_column
        ]:
            problems.append(
                f"{p.physical_column}: policy permits null substitution "
                f"but the column is NOT NULL. Field-level quarantine "
                f"would abort the whole batch at COPY time. Use "
                f"criticality ROW, or change the schema by migration "
                f"with approval - never drop the constraint to make a "
                f"load pass."
            )
    if problems:
        raise LoadError(
            "field policies contradict the database schema:\n  "
            + "\n  ".join(problems)
        )


class CopyLoader:
    """Loads batches with COPY, committing each batch atomically.

    The commit order is the whole point of §7: records, provenance,
    quarantine evidence and counters are written, THEN the checkpoint is
    advanced, THEN the transaction commits. A crash anywhere leaves the
    batch absent and the checkpoint unmoved - never a checkpoint ahead of
    its data.
    """

    def __init__(
        self,
        target: LoadTarget,
        planner: RowPlanner,
        *,
        database: str,
        batch_size: int = 10_000,
        token: CancellationToken | None = None,
        fence: ImportFence | None = None,
        quarantine: QuarantineSink | None = None,
    ) -> None:
        assert_target_is_disposable(database)
        if batch_size <= 0:
            raise LoadError(
                f"batch size must be positive, got {batch_size}"
            )
        self._target = target
        self._planner = planner
        self._database = database
        self._batch_size = batch_size
        self._token = token or CancellationToken()
        self._fence = fence
        self._quarantine = quarantine
        self.stats = LoadStats()

    @property
    def fence(self) -> ImportFence | None:
        """The ownership fence, or None when unfenced.

        A loader built WITHOUT a fence can still COPY business records
        after its ownership was taken over - the in-memory
        `Checkpoint.advance()` cannot refuse anything. Production callers
        must pass one; `load_batch` says so when they do not.
        """
        return self._fence

    @property
    def token(self) -> CancellationToken:
        return self._token

    @property
    def batch_size(self) -> int:
        return self._batch_size

    def prepare(self, cur: _Cursor) -> None:
        """Validate the policy against the live schema, then create
        staging. Idempotent, so a resume is safe.

        The schema check runs FIRST and unconditionally: a policy that
        contradicts a NOT NULL constraint must fail before any data is
        encoded, not mid-COPY where it would abort a whole batch.
        """
        assert_policies_match_schema(
            cur, self._target, self._planner.policies
        )
        cur.execute(staging_ddl(self._target))

    def finish(self, cur: _Cursor) -> None:
        """Release this run's staging table.

        Call after the run is genuinely finished - reconciliation done,
        or the run abandoned. NOT called by `load`: an interrupted run
        still needs its staging table for the resume, so dropping it on
        exit would turn a recoverable interruption into a lost one. See
        `drop_staging_sql`.
        """
        cur.execute(drop_staging_sql(self._target))

    def _apply_outcomes(
        self, plan: BatchPlan, rows: Sequence[ConvertedRow]
    ) -> None:
        for outcome, row in zip(plan.outcomes, rows, strict=True):
            self.stats.records_discovered += 1
            amount = self._planner.amount_of(row)
            for reason in outcome.reasons:
                self.stats.note(reason)
            if not outcome.loaded:
                self.stats.records_rejected_row_level += 1
                self.stats.amount_total_rejected += amount
                continue
            if outcome.nulled_columns:
                self.stats.records_accepted_with_field_quarantine += 1
                self.stats.field_quarantine_occurrences += len(
                    outcome.reasons
                )
                self.stats.nulls_substituted += len(
                    outcome.nulled_columns
                )
            else:
                self.stats.records_accepted_clean += 1
            self.stats.amount_total_accepted += amount

    def load_batch(
        self,
        conn: Any,
        rows: Sequence[ConvertedRow],
        checkpoint: Checkpoint,
        *,
        first_record_number: int,
        fencing_token: int = 1,
    ) -> BatchPlan:
        """One batch: all nine owner-§5 effects, one transaction.

        The ORDER is the owner's §5, exactly:

          1. validate ownership and fencing token
          2. COPY accepted records into staging
          3. transfer accepted records into the target table
          4. persist source provenance
          5. persist row-level quarantine evidence
          6. persist field-level quarantine evidence
          7. update durable import counters
          8. update the logical-record checkpoint
          9. commit

        Uses `app.db.transaction.transaction`, so a failure in ANY
        mandatory step rolls the whole batch back - staging rows
        included, because they are written inside the same transaction.

        ⚠ Ownership is validated FIRST and the checkpoint advances
        LAST. The earlier version did the fence advance *after* the
        transfer and used that one statement as both the ownership
        check and the checkpoint write. It passed every test, because
        a stale token still rolled the batch back - but it could not
        satisfy §5's step 1: there was no ownership validation before
        the COPY, so a stale worker did all the work of a batch before
        being refused, and with Q-DUR it would also have written
        quarantine evidence first. `validate_ownership` now runs
        before any write.

        `fencing_token` is ignored when the loader has no fence, which
        is why a production caller must supply one: see `ImportFence`.
        """
        from app.db.transaction import transaction

        self._token.raise_if_cancelled()
        plan = self._planner.plan_batch(
            rows, first_record_number=first_record_number
        )

        with transaction(conn):
            cur = conn.cursor()

            # --- 1. OWNERSHIP, before any write: validate, then
            # --- DECLARE the token to PostgreSQL so migration 0026's
            # --- triggers accept this transaction's protected writes.
            # --- Declaring without validating would be weaker than it
            # --- looks - the trigger compares against the claim, so a
            # --- stale declaration is refused - but validating first
            # --- gives the caller a precise error instead of a
            # --- constraint violation from an arbitrary row.
            if self._fence is not None:
                validate = getattr(
                    self._fence, "validate_ownership", None
                )
                if validate is not None:
                    validate(
                        cur,
                        import_run_id=self._target.import_run_id,
                        fencing_token=fencing_token,
                    )
                declare = getattr(self._fence, "declare_token", None)
                if declare is not None:
                    declare(cur, fencing_token=fencing_token)

            # --- 2/3. Staging COPY, then transfer into the target.
            cur.execute(truncate_staging_sql(self._target))
            if plan.copy_payload:
                with cur.copy(self._target.copy_statement()) as cp:
                    cp.write(plan.copy_payload)
                # --- 4. Source provenance is stamped by the transfer
                # --- itself, with BOUND parameters, not per COPY line.
                cur.execute(
                    transfer_sql(self._target),
                    transfer_params(self._target),
                )

            # --- 5/6. Quarantine evidence, row-level and field-level,
            # --- in the SAME transaction as the rows it describes.
            # --- Without this a killed worker lost the evidence for
            # --- batches it had already committed (blocker Q-DUR).
            if self._quarantine is not None:
                from app.importer.quarantine_store import (
                    counter_delta_for,
                )

                events = tuple(
                    e for o in plan.outcomes for e in o.events
                )
                self._quarantine.persist_events(
                    cur,
                    events,
                    dataset_version_id=self._target.dataset_version_id,
                    source_file_id=self._target.source_file_id,
                    mapping_version=self._target.mapping_version,
                    import_run_id=self._target.import_run_id,
                )
                # --- 7. Durable counters, DERIVED from the outcomes
                # --- and never supplied by the caller.
                self._quarantine.advance_counters(
                    cur,
                    counter_delta_for(plan.outcomes),
                    import_run_id=self._target.import_run_id,
                )

            # --- 8. The DURABLE checkpoint, carrying the fencing
            # --- token. A stale token makes this UPDATE hit zero rows
            # --- and raise, rolling back everything above it: the
            # --- COPY, the transfer, the evidence and the counters.
            # --- `Checkpoint.advance()` below is an in-memory mirror
            # --- and can refuse nothing on its own.
            if self._fence is not None:
                self._fence.advance(
                    cur,
                    import_run_id=self._target.import_run_id,
                    fencing_token=fencing_token,
                    records=plan.record_count,
                )
            checkpoint.advance(records=plan.record_count)
            checkpoint.state = LoadState.IMPORTING
            # --- 9. commit, on leaving the `with`.

        self._apply_outcomes(plan, rows)
        self.stats.records_copied += plan.loadable
        self.stats.batches_committed += 1
        return plan

    def load(
        self,
        conn: Any,
        rows: Iterable[ConvertedRow],
        checkpoint: Checkpoint,
        *,
        skip_records: int = 0,
        fencing_token: int = 1,
    ) -> LoadResult:
        """Load a stream in batches, resuming after `skip_records`.

        `skip_records` counts LOGICAL records, taken from the
        checkpoint - never a line or byte offset.

        `fencing_token` is passed to every batch, so ownership is
        revalidated per batch rather than once at the start. A takeover
        that happens mid-load stops the next batch, not merely the next
        run.
        """
        cur = conn.cursor()
        self.prepare(cur)
        conn.commit()

        record_number = skip_records + 1
        state = LoadState.IMPORTING
        try:
            for chunk in batched(rows, self._batch_size):
                self.load_batch(
                    conn,
                    chunk,
                    checkpoint,
                    first_record_number=record_number,
                    fencing_token=fencing_token,
                )
                record_number += len(chunk)
            state = LoadState.LOADED
        except CancelledError:
            checkpoint.state = LoadState.INTERRUPTED
            raise
        except Exception:
            checkpoint.state = LoadState.FAILED
            raise

        checkpoint.state = state
        return LoadResult(
            stats=self.stats, checkpoint=checkpoint, state=state
        )
