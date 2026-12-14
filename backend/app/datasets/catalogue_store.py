"""Durable dataset registration and publication state (owner §6, §7).

This module is **persistence only**. Every lifecycle RULE stays in
`app/datasets/publication.py` - the transition table, the nine
publication verifications, `VISIBLE_STATES`, the refusal to offer a
`force` parameter. §6 forbids a second dataset catalogue or mapping
registry, so this stores the existing model and resolves it back; it
does not re-decide anything.

WHY THIS EXISTS

`PublicationLedger` modelled the lifecycle in a Python dictionary.
Measured before migration `0022`: no table in any `sap_*` schema
matched `%dataset%`. So publication state did not outlive the process,
and `QuerySpec.dataset_version_id` - the predicate that stops retrieval
returning unpublished rows - filtered on a value no table defined.

THE DIVISION OF LABOUR

* `publication.verify_publishable` decides whether a version MAY be
  published. Called before any row moves.
* `publish_version` here performs the state change, and the DATABASE
  guarantees at most one published version per dataset via the partial
  unique index `dataset_version_one_published_idx`.

That second point is deliberate. The in-memory ledger's atomic swap is
a single dict assignment, which is atomic only within one process; two
API workers could each believe their swap won. A unique index is
evaluated by PostgreSQL, so the second publish is refused however many
processes race.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Final

from app.datasets.completeness import DatasetCompleteness
from app.datasets.publication import (
    DatasetVersion,
    PublicationError,
    assert_transition_allowed,
    verify_publishable,
)
from app.importer.loading import LoadState

__all__ = [
    "DatasetRegistration",
    "RegisteredDataset",
    "already_imported",
    "insert_history",
    "load_version",
    "published_version_for",
    "publish_version",
    "record_import_result",
    "register_dataset",
    "register_version",
    "retire_registration",
    "resolve_catalogue",
    "set_version_state",
    "version_row",
]


@dataclass(frozen=True)
class DatasetRegistration:
    """Everything §6 requires to register a dataset identity.

    `business_table` is schema-qualified so a synthetic pilot table can
    never be confused with a future real one.
    """

    dataset_id: str
    t_code: str
    source_system: str
    company_code: str
    business_table: str
    title: str
    module: str
    coverage_start: date | None = None
    coverage_end: date | None = None
    supports_date_range: bool = False
    supports_fiscal_period: bool = False
    is_synthetic: bool = False

    def __post_init__(self) -> None:
        if "." not in self.business_table:
            raise ValueError(
                f"business_table must be schema-qualified, got "
                f"{self.business_table!r}. An unqualified name resolves "
                f"through search_path, so retrieval could read a "
                f"different table than registration recorded."
            )
        if (
            self.coverage_start is not None
            and self.coverage_end is not None
            and self.coverage_start > self.coverage_end
        ):
            raise ValueError(
                f"coverage_start {self.coverage_start} is after "
                f"coverage_end {self.coverage_end}"
            )


@dataclass(frozen=True)
class RegisteredDataset:
    """A dataset as the catalogue resolves it, with its published
    version if any.

    `published_version_id` is None when nothing is published. The
    catalogue must then offer no records - §7 step 3: *"Unpublished
    records remain inaccessible."*
    """

    dataset_id: str
    t_code: str
    source_system: str
    company_code: str
    business_table: str
    title: str
    module: str
    coverage_start: date | None
    coverage_end: date | None
    supports_date_range: bool
    supports_fiscal_period: bool
    is_synthetic: bool
    published_version_id: str | None
    published_record_count: int | None

    @property
    def is_published(self) -> bool:
        return self.published_version_id is not None


_INSERT_DATASET: Final[str] = """
INSERT INTO sap_config.dataset (
    dataset_id, t_code, source_system, company_code, business_table,
    title, module, coverage_start, coverage_end,
    supports_date_range, supports_fiscal_period, is_synthetic
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (dataset_id) DO UPDATE SET
    business_table = EXCLUDED.business_table,
    title = EXCLUDED.title,
    module = EXCLUDED.module,
    coverage_start = EXCLUDED.coverage_start,
    coverage_end = EXCLUDED.coverage_end,
    supports_date_range = EXCLUDED.supports_date_range,
    supports_fiscal_period = EXCLUDED.supports_fiscal_period,
    is_synthetic = EXCLUDED.is_synthetic,
    updated_at = now()
"""

_INSERT_VERSION: Final[str] = """
INSERT INTO sap_config.dataset_version (
    dataset_version_id, dataset_id, extraction_run, source_manifest,
    source_checksum, layout_fingerprint, mapping_version, state,
    layout_verified, source_manifest_verified, mapping_approved,
    quarantine_policy_approved, import_run_id
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""

_INSERT_HISTORY: Final[str] = """
INSERT INTO sap_config.dataset_version_history (
    dataset_version_id, from_state, to_state, actor, reason
) VALUES (%s, %s, %s, %s, %s)
"""

_SELECT_VERSION: Final[str] = """
SELECT dataset_version_id, dataset_id, extraction_run, source_manifest,
       source_checksum, layout_fingerprint, mapping_version, state,
       layout_verified, source_manifest_verified, mapping_approved,
       quarantine_policy_approved, import_acknowledged,
       checkpoint_consistent, reconciled, source_record_count,
       loaded_record_count, quarantined_record_count, import_run_id,
       published_at, retired_at, retired_reason
  FROM sap_config.dataset_version
 WHERE dataset_version_id = %s
"""

#: Resolves the catalogue from REGISTERED METADATA, not from a static
#: Python dict. §10: *"The catalogue must resolve it from the actual
#: registered and published dataset metadata."*
#:
#: The join is LEFT: a registered-but-unpublished dataset still appears,
#: with `published_version_id` NULL, so the UI can show it as having no
#: retrievable records rather than hiding its existence from an
#: authorized user.
_SELECT_CATALOGUE: Final[str] = """
SELECT d.dataset_id, d.t_code, d.source_system, d.company_code,
       d.business_table, d.title, d.module,
       d.coverage_start, d.coverage_end,
       d.supports_date_range, d.supports_fiscal_period, d.is_synthetic,
       v.dataset_version_id, v.loaded_record_count
  FROM sap_config.dataset d
  LEFT JOIN sap_config.dataset_version v
         ON v.dataset_id = d.dataset_id
        AND v.state = 'PUBLISHED'
 ORDER BY d.t_code, d.company_code
"""

_UPDATE_STATE: Final[str] = """
UPDATE sap_config.dataset_version
   SET state = %s, updated_at = now()
 WHERE dataset_version_id = %s
"""

_PUBLISH: Final[str] = """
UPDATE sap_config.dataset_version
   SET state = 'PUBLISHED', published_at = now(), updated_at = now()
 WHERE dataset_version_id = %s
"""

_SUPERSEDE: Final[str] = """
UPDATE sap_config.dataset_version
   SET state = 'SUPERSEDED', updated_at = now()
 WHERE dataset_id = %s AND state = 'PUBLISHED'
   AND dataset_version_id <> %s
RETURNING dataset_version_id
"""

_RECORD_RESULT: Final[str] = """
UPDATE sap_config.dataset_version
   SET source_record_count = %s,
       loaded_record_count = %s,
       quarantined_record_count = %s,
       reconciled = %s,
       checkpoint_consistent = %s,
       import_acknowledged = %s,
       state = %s,
       updated_at = now()
 WHERE dataset_version_id = %s
"""


def register_dataset(cur: Any, reg: DatasetRegistration) -> None:
    """Record a dataset identity (§6). Idempotent by `dataset_id`."""
    cur.execute(
        _INSERT_DATASET,
        (
            reg.dataset_id, reg.t_code, reg.source_system,
            reg.company_code, reg.business_table, reg.title, reg.module,
            reg.coverage_start, reg.coverage_end,
            reg.supports_date_range, reg.supports_fiscal_period,
            reg.is_synthetic,
        ),
    )


def insert_history(
    cur: Any,
    dataset_version_id: str,
    from_state: str | None,
    to_state: str,
    actor: str,
    reason: str = "",
) -> None:
    """Append one transition. There is no update or delete path."""
    cur.execute(
        _INSERT_HISTORY,
        (dataset_version_id, from_state, to_state, actor, reason),
    )


def register_version(
    cur: Any,
    version: DatasetVersion,
    *,
    dataset_id: str,
    extraction_run: str,
    source_manifest: str,
    source_checksum: str,
    layout_fingerprint: str,
    import_run_id: str | None = None,
    actor: str = "importer",
) -> None:
    """Persist a `DatasetVersion` and its first history entry.

    `extraction_run` is required, not optional: grouping source files by
    bare stem across runs silently discarded 6,328,349 real KE5Z rows,
    so a version is always scoped to the run that produced it.
    """
    if not extraction_run:
        raise ValueError(
            "extraction_run is required: a file name is scoped to its "
            "extraction run, and cross-run grouping has already "
            "silently discarded 6,328,349 real rows"
        )
    if not source_checksum:
        raise ValueError(
            "source_checksum is required: replay protection and "
            "provenance both key on it"
        )
    if not layout_fingerprint:
        raise ValueError(
            "layout_fingerprint is required: the delivered header is "
            "the only authority on the delivered layout"
        )
    cur.execute(
        _INSERT_VERSION,
        (
            version.dataset_version_id, dataset_id, extraction_run,
            source_manifest, source_checksum, layout_fingerprint,
            version.mapping_version, version.state.value,
            version.layout_verified, version.source_manifest_verified,
            version.mapping_approved,
            version.quarantine_policy_approved, import_run_id,
        ),
    )
    insert_history(
        cur, version.dataset_version_id, None, version.state.value,
        actor, "registered",
    )


def version_row(cur: Any, dataset_version_id: str) -> dict[str, Any]:
    """Read one version back as a dict, or raise."""
    cur.execute(_SELECT_VERSION, (dataset_version_id,))
    row = cur.fetchone()
    if row is None:
        raise PublicationError(
            f"unknown dataset version {dataset_version_id!r}"
        )
    names = (
        "dataset_version_id", "dataset_id", "extraction_run",
        "source_manifest", "source_checksum", "layout_fingerprint",
        "mapping_version", "state", "layout_verified",
        "source_manifest_verified", "mapping_approved",
        "quarantine_policy_approved", "import_acknowledged",
        "checkpoint_consistent", "reconciled", "source_record_count",
        "loaded_record_count", "quarantined_record_count",
        "import_run_id", "published_at",
        # Added by `0047`. ⚠ This tuple is zipped against
        # `_SELECT_VERSION` with `strict=True`, so the two lists
        # must change together - and a column present in the
        # TABLE but absent from BOTH is silently invisible to
        # every caller. Measured 2026-12-07: `retire_registration`
        # guarded on `row.get("retired_at")`, which was dead code
        # until this line existed, so an already-retired version
        # could be retired again and overwrite its reason.
        "retired_at", "retired_reason",
    )
    return dict(zip(names, row, strict=True))


def load_version(
    cur: Any,
    dataset_version_id: str,
    *,
    completeness: DatasetCompleteness | None = None,
) -> DatasetVersion:
    """Rebuild the in-memory model from the stored row.

    Returning the project's own `DatasetVersion` is the point: the
    publication RULES then apply to persisted state without being
    restated here.
    """
    row = version_row(cur, dataset_version_id)
    return DatasetVersion(
        dataset_version_id=row["dataset_version_id"],
        dataset_id=row["dataset_id"],
        mapping_version=row["mapping_version"],
        state=LoadState(row["state"]),
        completeness=completeness,
        reconciled=row["reconciled"],
        checkpoint_consistent=row["checkpoint_consistent"],
        layout_verified=row["layout_verified"],
        source_manifest_verified=row["source_manifest_verified"],
        mapping_approved=row["mapping_approved"],
        quarantine_policy_approved=row["quarantine_policy_approved"],
        import_acknowledged=row["import_acknowledged"],
    )


def set_version_state(
    cur: Any,
    dataset_version_id: str,
    target: LoadState,
    *,
    actor: str = "importer",
    reason: str = "",
) -> None:
    """Move a version's state, checking the transition table first.

    The guard is `publication.assert_transition_allowed`, so the legal
    transitions are defined in exactly one place.
    """
    current = LoadState(version_row(cur, dataset_version_id)["state"])
    assert_transition_allowed(current, target)
    cur.execute(_UPDATE_STATE, (target.value, dataset_version_id))
    insert_history(
        cur, dataset_version_id, current.value, target.value, actor,
        reason,
    )


def record_import_result(
    cur: Any,
    dataset_version_id: str,
    *,
    source_records: int,
    loaded_records: int,
    quarantined_records: int,
    reconciled: bool | None,
    checkpoint_consistent: bool | None,
    acknowledged: bool,
    target: LoadState,
    actor: str = "importer",
    reason: str = "",
) -> None:
    """Store the measured populations and advance the state.

    The three counts are stored SEPARATELY and never merged: counts of
    different scope must not be combined, and a single "records" figure
    cannot answer "how many were quarantined?".

    `reconciled=None` is stored as NULL, meaning NOT MEASURED. It must
    never be coerced to False, which would read as "a difference was
    detected".
    """
    current = LoadState(version_row(cur, dataset_version_id)["state"])
    assert_transition_allowed(current, target)
    cur.execute(
        _RECORD_RESULT,
        (
            source_records, loaded_records, quarantined_records,
            reconciled, checkpoint_consistent, acknowledged,
            target.value, dataset_version_id,
        ),
    )
    insert_history(
        cur, dataset_version_id, current.value, target.value, actor,
        reason or f"loaded {loaded_records} of {source_records}",
    )


def already_imported(
    cur: Any, *, dataset_id: str, extraction_run: str, checksum: str
) -> str | None:
    """The version id that already imported this exact source, if any.

    Replay protection keys on (dataset, extraction run, checksum) -
    never on a bare file stem, which is what discarded 6,328,349 rows.

    RETIRED registrations are excluded (`0047`). A retired registration
    has deliberately released its source identity, so it no longer
    blocks a re-import - but it keeps its row, its history and its
    provenance, so *what happened to it* stays answerable.

    ⚠ This query is the COURTEOUS refusal, not the control. The control
    is `dataset_version_source_unique_live`, a PARTIAL unique index
    carrying the same `retired_at IS NULL` predicate. Measured
    2026-12-07: before `0047` the constraint was unconditional, so a
    re-import was impossible in the DATABASE whatever this function
    returned. The two predicates must stay identical - if this one were
    widened alone the chain would proceed and then fail mid-import on a
    unique violation at an arbitrary row.
    """
    cur.execute(
        "SELECT dataset_version_id FROM sap_config.dataset_version "
        " WHERE dataset_id = %s AND extraction_run = %s "
        "   AND source_checksum = %s AND retired_at IS NULL",
        (dataset_id, extraction_run, checksum),
    )
    row = cur.fetchone()
    return None if row is None else str(row[0])


def is_interrupted_import(cur: Any, dataset_version_id: str) -> bool:
    """Is this registration an INTERRUPTED run rather than a completed import?

    `already_imported` answers "do these bytes already have a version?",
    and every import chain registers its version in the claim's own
    transaction, before the first batch. So the version of a run that was
    killed mid-load matches too. Measured 2026-12-07 by killing a real
    process after its first batch in each chain (controlling, purchasing,
    logistics, FI): every re-run after the lease lapsed was refused with
    "already imported", so a stopped import could never be resumed.

    Only `IMPORTING` qualifies. A version that reached `LOADED` or beyond
    finished, and replaying it would duplicate every record. Whether the
    run may be taken over is still decided by the claim, whose lapse test
    PostgreSQL evaluates, so a LIVE run is never resumed from here.
    """
    return version_row(cur, dataset_version_id)["state"] == "IMPORTING"


def resumable_prior_rows(
    cur: Any,
    *,
    table_sql: str,
    import_run_id: str,
    dataset_version_id: str,
    resumed_from: int,
) -> int:
    """Rows a taken-over run already committed, verified before resuming.

    Refuses (`ValueError`) unless every row of the run carries the resumed
    version id, its record numbers are distinct, and none lies beyond the
    checkpoint. A resume continues after `resumed_from`, so a row past it
    would be loaded twice. `table_sql` must already be validated and quoted
    (`qualified_table`); both values are bound.
    """
    cur.execute(
        "SELECT count(*), count(DISTINCT source_record_number),"  # noqa: S608
        "       coalesce(max(source_record_number), 0),"
        "       count(*) FILTER (WHERE dataset_version_id IS DISTINCT FROM %s)"
        f"  FROM {table_sql} WHERE import_run_id = %s",
        (dataset_version_id, import_run_id),
    )
    rows, distinct, highest, foreign = (int(v) for v in cur.fetchone())
    if foreign:
        raise ValueError(
            f"run {import_run_id}: {foreign:,} committed row(s) carry a version "
            f"other than {dataset_version_id}; provenance disagrees with itself"
        )
    if distinct != rows:
        raise ValueError(
            f"run {import_run_id}: {rows - distinct:,} duplicate source record "
            f"number(s) among its committed rows"
        )
    if highest > resumed_from:
        raise ValueError(
            f"run {import_run_id}: a committed row has record number {highest:,}, "
            f"beyond the checkpoint {resumed_from:,}; resuming would load it twice"
        )
    return rows


MIN_RETIREMENT_REASON = 20


def retire_registration(
    cur: Any,
    dataset_version_id: str,
    *,
    actor: str,
    reason: str,
) -> None:
    """Release a registration's reservation on its source identity.

    After this the same source bytes may be imported again, because both
    `already_imported` and the partial unique index
    `dataset_version_source_unique_live` ignore retired rows (`0047`).
    Nothing is deleted: the version row, its history and its provenance
    all remain, so the retirement is auditable rather than a gap.

    WHY THIS EXISTS (measured 2026-12-07)
    -------------------------------------
    ME2K_6400 loaded 626,621 records that reconcile cent-exact, through
    a chain that never advanced the durable checkpoint. The rows were
    sound; the claim metadata was not, and `ClaimStore.advance`
    documents itself as *"Must run in the data's txn"* - so advancing a
    checkpoint after the fact would record a resume position that was
    never atomic with its rows. Deleting the registration instead was
    IMPOSSIBLE in two layers: an append-only history holds a `NO ACTION`
    foreign key to the version, and replay protection was an
    unconditional database constraint. The project therefore had no way
    to retire a registration at all, and all three import chains refuse
    a replay unconditionally.

    ⚠ NOT a lifecycle state, deliberately. `SUPERSEDED` is TERMINAL -
    `publication._ALLOWED` gives it no successors - so superseding a
    version to retire it closes the only route that needs no deletion.
    Retirement is orthogonal: it speaks about replay protection, not
    about where the version sits in the publication lifecycle.

    ⚠ A retired version's ROWS REMAIN in the fact table. Retrieval
    serves only the PUBLISHED version, so they are unreachable there -
    but the measured hazard *"a re-import doubles every unscoped
    reader"* applies unchanged. Retirement does not fix that.

    Raises:
        ValueError: the reason is too short to be evidence, or the
            version is PUBLISHED. Both are also enforced by CHECK
            constraints; these raise first so the caller gets the real
            reason rather than a constraint name.
    """
    if len(reason.strip()) < MIN_RETIREMENT_REASON:
        raise ValueError(
            f"a retirement reason must be at least "
            f"{MIN_RETIREMENT_REASON} characters: a retirement with no "
            f"recorded reason is indistinguishable from a weakened gate"
        )

    row = version_row(cur, dataset_version_id)
    if row["state"] == LoadState.PUBLISHED.value:
        raise ValueError(
            f"version {dataset_version_id} is PUBLISHED and must not be "
            f"retired: releasing its source identity while it serves "
            f"live retrieval would permit two live versions of one "
            f"source, which is what replay protection prevents"
        )
    if row.get("retired_at") is not None:
        raise ValueError(
            f"version {dataset_version_id} is already retired; "
            f"retiring it again would overwrite the recorded reason"
        )

    cur.execute(
        "UPDATE sap_config.dataset_version "
        "   SET retired_at = now(), retired_reason = %s, updated_at = now() "
        " WHERE dataset_version_id = %s",
        (reason.strip(), dataset_version_id),
    )
    # Recorded in the append-only history, so a retirement leaves the
    # same kind of trail a state change does. `from` and `to` are the
    # SAME state because retirement does not move the version - writing
    # a fake transition would misdescribe what happened.
    insert_history(
        cur, dataset_version_id, row["state"], row["state"], actor,
        f"RETIRED: {reason.strip()}",
    )


def publish_version(
    cur: Any,
    dataset_version_id: str,
    *,
    actor: str,
    completeness: DatasetCompleteness | None = None,
) -> DatasetVersion:
    """Verify, then publish, superseding any previous published version.

    There is deliberately **no** `force` parameter, matching
    `PublicationLedger.publish`. §7: *"Do not manually toggle database
    flags to bypass the publication workflow."*

    Order of operations matters. Verification runs BEFORE any UPDATE, so
    a refusal leaves the previously published version serving untouched
    - which is §7's requirement that a failed replacement cannot replace
    a valid published version.
    """
    version = load_version(
        cur, dataset_version_id, completeness=completeness
    )

    # Checked first, for the reason given in PublicationLedger.publish:
    # verification and the transition guard would both fire on an
    # already-published version and report something true but
    # misleading, and a confusing diagnostic on a no-op invites a retry
    # with force.
    if version.state is LoadState.PUBLISHED:
        raise PublicationError(
            f"version {dataset_version_id} is already published; "
            f"publishing it again would be a no-op"
        )

    verification = verify_publishable(version)
    if not verification.passed:
        raise PublicationError(
            f"version {dataset_version_id} is not publishable:\n"
            + "\n".join(f"  - {f}" for f in verification.failures)
            + "\n\nThere is no force-publish option."
        )
    assert_transition_allowed(version.state, LoadState.PUBLISHED)

    # Supersede the incumbent first, then publish. The partial unique
    # index permits only one PUBLISHED row per dataset, so doing it the
    # other way round would be refused by PostgreSQL - the constraint
    # dictates the order, which is the point of having it.
    cur.execute(_SUPERSEDE, (version.dataset_id, dataset_version_id))
    superseded = [str(r[0]) for r in cur.fetchall()]
    for old in superseded:
        insert_history(
            cur, old, LoadState.PUBLISHED.value,
            LoadState.SUPERSEDED.value, actor,
            f"superseded by {dataset_version_id}",
        )

    cur.execute(_PUBLISH, (dataset_version_id,))
    insert_history(
        cur, dataset_version_id, version.state.value,
        LoadState.PUBLISHED.value, actor,
        f"published (previous: {superseded or 'none'})",
    )
    return replace(version, state=LoadState.PUBLISHED)


def published_version_for(cur: Any, dataset_id: str) -> str | None:
    """The published version id of a dataset, or None.

    None means retrieval must return nothing for this dataset. It is not
    an error state: a registered dataset mid-import legitimately has no
    published version.
    """
    cur.execute(
        "SELECT dataset_version_id FROM sap_config.dataset_version "
        " WHERE dataset_id = %s AND state = 'PUBLISHED'",
        (dataset_id,),
    )
    row = cur.fetchone()
    return None if row is None else str(row[0])


def resolve_catalogue(cur: Any) -> tuple[RegisteredDataset, ...]:
    """Every registered dataset with its published version, if any.

    This is what §10 requires the T-Code catalogue to be built from.
    Authorization is applied by the CALLER as a filter, so a dataset the
    user may not see is absent entirely rather than flagged - returning
    it with `authorized: false` would enumerate the archive.
    """
    cur.execute(_SELECT_CATALOGUE)
    out: list[RegisteredDataset] = []
    for row in cur.fetchall():
        out.append(
            RegisteredDataset(
                dataset_id=row[0], t_code=row[1], source_system=row[2],
                company_code=row[3], business_table=row[4],
                title=row[5], module=row[6],
                coverage_start=row[7], coverage_end=row[8],
                supports_date_range=row[9],
                supports_fiscal_period=row[10],
                is_synthetic=row[11],
                published_version_id=row[12],
                published_record_count=row[13],
            )
        )
    return tuple(out)
