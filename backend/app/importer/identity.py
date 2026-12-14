"""Phase D2: import idempotency and duplicate classification.

TWO DIFFERENT QUESTIONS, DELIBERATELY NOT MERGED
------------------------------------------------
The owner's §8 says: *"Keep source replay protection separate from
business-record duplicate detection."* They are different questions with
different answers, and conflating them is how real data gets deleted.

1. **Source replay** - "have we already imported THIS file version under
   THIS mapping?" Answered from import identity alone: dataset version,
   source file, content hash, mapping version. A replay is *prevented*,
   because importing the same bytes twice duplicates every record in it.
   This is mechanical and safe to enforce automatically.

2. **Business-record duplication** - "are these two rows the same business
   event?" NEVER answered automatically here. The archive legitimately
   contains identical-looking records, and SAP itself permits them. This
   module *classifies* and *reports*; it does not delete.

The distinction is already load-bearing elsewhere: `app.inventory.selection`
keeps file-level duplication apart from business-record duplication for the
same reason, and that separation is what stopped a measured near-miss.

WHY THERE IS NO UNIVERSAL BUSINESS KEY
--------------------------------------
§8: *"Do not impose a universal business-key uniqueness constraint across
all T-Codes"* and *"Do not use a row hash alone as the universal
deduplication key."*

Both prohibitions are grounded in measured facts from this archive:

* A row hash cannot be the key. `KE5Z` has **88 rows** whose only
  difference from their corrected counterparts is column 59 (`SGTXT`)
  being populated instead of empty - and the two files are byte-identical
  in LENGTH. Two rows hashing differently there are the SAME business
  event; two rows hashing identically elsewhere may be two real postings.

* A business key cannot be universal. `EBELN` is a purchasing document,
  not a purchase order: `BSTYP` in ME2N_6400 carries `F` (1,173,726) and
  `L` (25,255), so 25,255 rows are scheduling agreements. A uniqueness
  constraint assuming one document type per key would reject them.

* The upstream extraction tool - which PRODUCED this archive - already
  settled the policy question in the only place with SAP's own semantics
  in view. Its duplicate handling is three-tier and **deletes nothing**:
  `SAME_KEY_OTHER_VALUES` keeps all members, and
  `POSSIBLE_DUPLICATE_POSTING` keeps them too, annotated *"legitimate in
  SAP"*. §8 says to use that as supporting evidence. This module mirrors
  its refusal to delete, without copying its per-T-Code key choices,
  which were specific to ME2K/COOIS/CJI3/FBL1N.

So a business key here is **per dataset, declared, and optional**. A
dataset with no declared key gets `UNRESOLVED_DUPLICATE_RELATIONSHIP` for
value-identical rows - reported, loaded, never dropped.

WHY EXTRACTION RUN IS PART OF IDENTITY
--------------------------------------
Measured: `KE5Z_final_FY2019.csv` exists in three places across two runs.
Keying replay protection on a bare filename marked run 2's half of FY2019
as already-imported and would have silently discarded **6,328,349 rows**.
`SourceVersion` therefore carries `extraction_run`, and two files with the
same name in different runs are different source versions - always.
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Final

__all__ = [
    "BusinessKey",
    "DuplicateClass",
    "DuplicateFinding",
    "ImportClaim",
    "IdentityError",
    "ReplayDecision",
    "ReplayVerdict",
    "SourceVersion",
    "classify_duplicates",
    "decide_replay",
    "row_digest",
]


class IdentityError(RuntimeError):
    """Raised when import identity is unusable or a claim is unsafe."""


class DuplicateClass(str, Enum):
    """The seven classifications required by §8.

    Each means something different about WHAT to do, which is why one
    "duplicate" label would be useless:

    * `EXACT_SOURCE_REPLAY` - the same file version again. Prevent.
    * `DUPLICATE_SOURCE_REPRESENTATION` - same content, different
      filename or format. Choose one file; do not import both.
    * `SAME_KEY_OTHER_VALUES` - one declared business key, differing
      non-key values. Keep ALL. Mirrors the extraction tool's tier.
    * `POSSIBLE_DUPLICATE_POSTING` - key and values agree on a dataset
      whose key is NOT declared unique. Keep; annotate. The extraction
      tool's own note: legitimate in SAP.
    * `LEGITIMATE_DUPLICATE_VALUES` - value-identical rows a dataset has
      explicitly declared legitimate. Keep, unannotated.
    * `SUPERSEDED_EXTRACTION` - an overlay replaces a prior file. Only
      KE5Z@6400 is known to need this, and it is decided by a documented
      rule, never by size or mtime.
    * `UNRESOLVED_DUPLICATE_RELATIONSHIP` - cannot be classified from
      available evidence. The honest default. Load and report.
    """

    EXACT_SOURCE_REPLAY = "EXACT_SOURCE_REPLAY"
    DUPLICATE_SOURCE_REPRESENTATION = "DUPLICATE_SOURCE_REPRESENTATION"
    SAME_KEY_OTHER_VALUES = "SAME_KEY_OTHER_VALUES"
    POSSIBLE_DUPLICATE_POSTING = "POSSIBLE_DUPLICATE_POSTING"
    LEGITIMATE_DUPLICATE_VALUES = "LEGITIMATE_DUPLICATE_VALUES"
    SUPERSEDED_EXTRACTION = "SUPERSEDED_EXTRACTION"
    UNRESOLVED_DUPLICATE_RELATIONSHIP = "UNRESOLVED_DUPLICATE_RELATIONSHIP"


#: Classes that must NEVER cause a record to be dropped. This is every
#: business-record class: the module deletes nothing. Only the two
#: FILE-level classes gate an import, and they act on files, not rows.
NEVER_DROP: Final[frozenset[DuplicateClass]] = frozenset({
    DuplicateClass.SAME_KEY_OTHER_VALUES,
    DuplicateClass.POSSIBLE_DUPLICATE_POSTING,
    DuplicateClass.LEGITIMATE_DUPLICATE_VALUES,
    DuplicateClass.UNRESOLVED_DUPLICATE_RELATIONSHIP,
})


class ReplayVerdict(str, Enum):
    """What to do with a submitted import of a source version."""

    PROCEED = "PROCEED"
    #: Already fully imported under this identity. Do nothing.
    ALREADY_IMPORTED = "ALREADY_IMPORTED"
    #: A prior run stopped partway. Resume it; do not start a new one.
    RESUME_EXISTING = "RESUME_EXISTING"
    #: Another worker holds a live claim. Do not import concurrently.
    HELD_BY_ANOTHER_WORKER = "HELD_BY_ANOTHER_WORKER"
    #: Identity differs from the recorded one in a way that forbids
    #: continuing silently - changed content or mapping.
    REFUSED_IDENTITY_CHANGED = "REFUSED_IDENTITY_CHANGED"


@dataclass(frozen=True)
class SourceVersion:
    """The identity of one importable file version.

    `extraction_run` is REQUIRED and part of identity. See the module
    docstring: dropping it from the key is the measured 6,328,349-row
    defect. `content_sha256` is required too - a filename is not a
    version, and the KE5Z overlay pair is byte-identical in length, so
    only a hash distinguishes the members.
    """

    dataset_id: str
    extraction_run: str
    relative_path: str
    content_sha256: str
    mapping_version: str
    #: Layout fingerprint, so a re-headered file is a different version.
    layout_fingerprint: str

    def __post_init__(self) -> None:
        for name in (
            "dataset_id",
            "extraction_run",
            "relative_path",
            "content_sha256",
            "mapping_version",
            "layout_fingerprint",
        ):
            if not str(getattr(self, name)).strip():
                raise IdentityError(
                    f"{name} is required in a source version: an import "
                    f"identity missing any component cannot be "
                    f"replay-protected, and a bare filename is not a "
                    f"version (measured: KE5Z_final_FY2019.csv exists in "
                    f"three places across two extraction runs)"
                )

    @property
    def source_file_id(self) -> str:
        """Stable id for the FILE within its run, ignoring content.

        Two versions of the same file (a re-extraction) share this and
        differ in `version_key`. That is the distinction §8 needs between
        "same file again" and "same file, new content".
        """
        return _digest(
            self.dataset_id, self.extraction_run, self.relative_path
        )

    @property
    def version_key(self) -> str:
        """Full identity including content and mapping.

        Equality here is what makes an import an exact replay.
        """
        return _digest(
            self.dataset_id,
            self.extraction_run,
            self.relative_path,
            self.content_sha256,
            self.mapping_version,
            self.layout_fingerprint,
        )

    def same_file_as(self, other: SourceVersion) -> bool:
        return self.source_file_id == other.source_file_id

    def describe(self) -> str:
        return (
            f"{self.dataset_id}/{self.extraction_run}/"
            f"{self.relative_path} @ {self.content_sha256[:12]} "
            f"map={self.mapping_version}"
        )


@dataclass(frozen=True)
class ImportClaim:
    """A durable claim on a source version by one worker.

    Concurrency protection is the DATABASE's job (§9: *"Do not rely only
    on an in-memory Python lock"*). This dataclass is the value object
    that a unique constraint on `version_key` enforces; the enforcement
    lives in `app.importer.claims`.

    `lease_expires_at` and `heartbeat_at` are epoch seconds. A claim whose
    lease has lapsed is recoverable - a worker can die holding one, and a
    source version no live worker is importing must not stay locked
    forever.
    """

    version_key: str
    import_run_id: str
    worker_id: str
    claimed_at: float
    lease_expires_at: float
    heartbeat_at: float
    state: str = "IMPORTING"
    #: Monotonic ownership counter. A stale worker whose lease was taken
    #: over must not keep writing: its fencing token is now behind.
    fencing_token: int = 1

    def __post_init__(self) -> None:
        if self.lease_expires_at < self.claimed_at:
            raise IdentityError(
                "a claim's lease cannot expire before it was claimed"
            )
        if self.fencing_token < 1:
            raise IdentityError("fencing tokens start at 1")

    def is_live(self, *, now: float) -> bool:
        return now < self.lease_expires_at

    def is_stale(self, *, now: float) -> bool:
        return not self.is_live(now=now)


@dataclass(frozen=True)
class ReplayDecision:
    """The verdict plus the reason, so a refusal can be explained."""

    verdict: ReplayVerdict
    reason: str
    duplicate_class: DuplicateClass | None = None
    existing_run_id: str | None = None
    records_already_committed: int = 0

    @property
    def may_import(self) -> bool:
        return self.verdict in (
            ReplayVerdict.PROCEED,
            ReplayVerdict.RESUME_EXISTING,
        )


#: Prior-run states meaning the import finished and must not be repeated.
_COMPLETED_STATES: Final[frozenset[str]] = frozenset({
    "LOADED", "VALIDATING", "READY_FOR_APPROVAL", "PUBLISHED",
})
#: Prior-run states meaning a run stopped partway and should resume.
_RESUMABLE_STATES: Final[frozenset[str]] = frozenset({
    "IMPORTING", "INTERRUPTED",
})


def decide_replay(
    submitted: SourceVersion,
    *,
    prior_claims: Sequence[ImportClaim] = (),
    prior_versions: Sequence[SourceVersion] = (),
    now: float,
) -> ReplayDecision:
    """Decide whether an import of `submitted` may start.

    Pure: takes the recorded state, returns a verdict. The database
    supplies `prior_claims`; this function never reads one, so its
    reasoning is testable without a server and cannot be bypassed by a
    caller that forgets to look.

    Order matters. A live claim wins over everything, because two workers
    importing one version duplicates records even if the identity is
    otherwise fine.
    """
    key = submitted.version_key

    for claim in prior_claims:
        if claim.version_key != key:
            continue
        if claim.is_live(now=now) and claim.state in _RESUMABLE_STATES:
            return ReplayDecision(
                verdict=ReplayVerdict.HELD_BY_ANOTHER_WORKER,
                reason=(
                    f"worker {claim.worker_id} holds a live claim on "
                    f"{submitted.describe()} (run {claim.import_run_id}, "
                    f"lease expires in "
                    f"{claim.lease_expires_at - now:.0f}s). Two workers "
                    f"importing one source version duplicates every "
                    f"record in it."
                ),
                existing_run_id=claim.import_run_id,
            )
        if claim.state in _COMPLETED_STATES:
            return ReplayDecision(
                verdict=ReplayVerdict.ALREADY_IMPORTED,
                reason=(
                    f"{submitted.describe()} was already imported by run "
                    f"{claim.import_run_id} (state {claim.state}). "
                    f"Importing identical bytes again duplicates every "
                    f"record in the file."
                ),
                duplicate_class=DuplicateClass.EXACT_SOURCE_REPLAY,
                existing_run_id=claim.import_run_id,
            )
        if claim.is_stale(now=now) and claim.state in _RESUMABLE_STATES:
            return ReplayDecision(
                verdict=ReplayVerdict.RESUME_EXISTING,
                reason=(
                    f"run {claim.import_run_id} stopped in state "
                    f"{claim.state} and its lease lapsed "
                    f"{now - claim.lease_expires_at:.0f}s ago. Resume it "
                    f"from its checkpoint rather than starting a second "
                    f"run over the same records."
                ),
                existing_run_id=claim.import_run_id,
            )

    # No claim on this exact version. Is it the same FILE with different
    # content or mapping? That is a re-extraction, not a replay, and it
    # must not silently continue a prior run's checkpoint.
    for prior in prior_versions:
        if prior.version_key == key:
            continue
        if prior.same_file_as(submitted):
            changed = []
            if prior.content_sha256 != submitted.content_sha256:
                changed.append(
                    f"content {prior.content_sha256[:12]} -> "
                    f"{submitted.content_sha256[:12]}"
                )
            if prior.layout_fingerprint != submitted.layout_fingerprint:
                changed.append(
                    f"layout {prior.layout_fingerprint} -> "
                    f"{submitted.layout_fingerprint}"
                )
            if prior.mapping_version != submitted.mapping_version:
                changed.append(
                    f"mapping {prior.mapping_version} -> "
                    f"{submitted.mapping_version}"
                )
            return ReplayDecision(
                verdict=ReplayVerdict.REFUSED_IDENTITY_CHANGED,
                reason=(
                    f"{submitted.relative_path} was imported before with "
                    f"a different identity ({'; '.join(changed)}). This "
                    f"is a new source version, not a continuation: the "
                    f"records already loaded were read under the old "
                    f"identity. Register it as a new dataset version."
                ),
                duplicate_class=(
                    DuplicateClass.DUPLICATE_SOURCE_REPRESENTATION
                ),
            )

    return ReplayDecision(
        verdict=ReplayVerdict.PROCEED,
        reason=(
            f"no prior claim or recorded version for "
            f"{submitted.describe()}"
        ),
    )


@dataclass(frozen=True)
class BusinessKey:
    """A dataset's declared duplicate-detection key.

    Explicitly per dataset. `columns` are `business_column_id` values
    resolved through the Global Business Column Registry - never SAP
    technical field names (Q17), and never invented here.

    `unique` says whether the key is known to identify one business
    event. Defaulting to False is the point: on an archive where
    `EBELN` covers two document types, assuming uniqueness rejects real
    records.

    `duplicates_legitimate` records an owner-approved finding that
    value-identical rows in this dataset are genuine. Without it,
    value-identical rows are POSSIBLE_DUPLICATE_POSTING - kept and
    annotated, following the extraction tool's own tier.
    """

    dataset_id: str
    columns: tuple[str, ...]
    unique: bool = False
    duplicates_legitimate: bool = False
    #: Evidence for `unique`/`duplicates_legitimate`. Required when
    #: either is set: this project does not record assertions.
    evidence: str = ""

    def __post_init__(self) -> None:
        if not self.columns:
            raise IdentityError(
                f"business key for {self.dataset_id!r} has no columns; "
                f"omit the key entirely rather than declaring an empty "
                f"one, which would make every row a duplicate of every "
                f"other"
            )
        if len(set(self.columns)) != len(self.columns):
            raise IdentityError(
                f"business key for {self.dataset_id!r} repeats a column"
            )
        if (self.unique or self.duplicates_legitimate) and not (
            self.evidence.strip()
        ):
            raise IdentityError(
                f"business key for {self.dataset_id!r} claims "
                f"unique={self.unique} / "
                f"duplicates_legitimate={self.duplicates_legitimate} "
                f"without evidence. Both claims can cause real records "
                f"to be rejected or silently merged, so neither may rest "
                f"on recollection."
            )

    def key_of(self, row: Mapping[str, object]) -> tuple[str, ...]:
        """The key tuple for a row. Missing columns raise, never default.

        A silently-absent key column would make unrelated rows collide
        on a short key, which is the quiet version of the failure this
        whole module exists to prevent.
        """
        missing = [c for c in self.columns if c not in row]
        if missing:
            raise IdentityError(
                f"row is missing business key column(s) {missing} for "
                f"dataset {self.dataset_id!r}; a short key would make "
                f"unrelated records collide"
            )
        return tuple(_canonical(row[c]) for c in self.columns)


@dataclass(frozen=True)
class DuplicateFinding:
    """One classified group of records. Reported, never acted on."""

    duplicate_class: DuplicateClass
    key: tuple[str, ...]
    record_numbers: tuple[int, ...]
    detail: str

    def __post_init__(self) -> None:
        if len(self.record_numbers) < 2:
            raise IdentityError(
                "a duplicate finding needs at least two records; a "
                "single record is not a duplicate of anything"
            )

    @property
    def drops_records(self) -> bool:
        """Always False. Kept as an explicit, testable assertion."""
        return False


def row_digest(
    row: Mapping[str, object], columns: Sequence[str] | None = None
) -> str:
    """A stable digest of a row's values.

    Used as a *tie-breaker within an already-identified key group*, never
    as the deduplication key - §8 forbids that, and the measured KE5Z
    case shows why: 88 rows differ from their corrected counterparts in
    one text column, so a hash splits records that are the same business
    event. Here the hash only answers "do these two rows that ALREADY
    share a business key also agree on everything else?"
    """
    names = tuple(columns) if columns is not None else tuple(sorted(row))
    return _digest(*(f"{n}={_canonical(row.get(n))}" for n in names))


def classify_duplicates(
    rows: Iterable[Mapping[str, object]],
    *,
    key: BusinessKey | None,
    first_record_number: int = 1,
    compare_columns: Sequence[str] | None = None,
) -> tuple[DuplicateFinding, ...]:
    """Classify value- or key-identical records. Drops nothing.

    With no declared key, value-identical rows are reported as
    `UNRESOLVED_DUPLICATE_RELATIONSHIP`: honest, because without a key
    there is no evidence about whether they are one event or two.
    """
    findings: list[DuplicateFinding] = []
    by_key: dict[tuple[str, ...], list[tuple[int, str]]] = {}

    for offset, row in enumerate(rows):
        number = first_record_number + offset
        digest = row_digest(row, compare_columns)
        group = key.key_of(row) if key is not None else (digest,)
        by_key.setdefault(group, []).append((number, digest))

    for group, members in by_key.items():
        if len(members) < 2:
            continue
        numbers = tuple(n for n, _ in members)
        digests = {d for _, d in members}

        if key is None:
            findings.append(
                DuplicateFinding(
                    duplicate_class=(
                        DuplicateClass.UNRESOLVED_DUPLICATE_RELATIONSHIP
                    ),
                    key=group,
                    record_numbers=numbers,
                    detail=(
                        f"{len(numbers)} value-identical records and no "
                        f"declared business key for this dataset, so "
                        f"whether they are one business event or several "
                        f"is not established. All are loaded."
                    ),
                )
            )
            continue

        if len(digests) > 1:
            findings.append(
                DuplicateFinding(
                    duplicate_class=DuplicateClass.SAME_KEY_OTHER_VALUES,
                    key=group,
                    record_numbers=numbers,
                    detail=(
                        f"{len(numbers)} records share business key "
                        f"{group} but differ in non-key values "
                        f"({len(digests)} distinct value sets). All are "
                        f"kept: the upstream extraction tool's own "
                        f"policy keeps every member of this tier."
                    ),
                )
            )
            continue

        if key.duplicates_legitimate:
            cls = DuplicateClass.LEGITIMATE_DUPLICATE_VALUES
            detail = (
                f"{len(numbers)} value-identical records; this dataset "
                f"has approved evidence that such records are genuine: "
                f"{key.evidence}"
            )
        else:
            cls = DuplicateClass.POSSIBLE_DUPLICATE_POSTING
            detail = (
                f"{len(numbers)} records identical in key and values. "
                f"Kept and annotated, not dropped - the extraction tool "
                f"records this tier as legitimate in SAP. Resolving it "
                f"needs dataset-specific evidence."
            )
        findings.append(
            DuplicateFinding(
                duplicate_class=cls,
                key=group,
                record_numbers=numbers,
                detail=detail,
            )
        )

    return tuple(
        sorted(findings, key=lambda f: (f.record_numbers[0], f.key))
    )


def _canonical(value: object) -> str:
    """Canonical text for hashing and key comparison.

    `None` and empty string are kept DISTINCT: C4 separates absent from
    empty deliberately, and collapsing them here would make a row with a
    missing key column collide with one carrying a blank.
    """
    if value is None:
        return "\x00NULL"
    return str(value)


def _digest(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()
