"""Wave C1: dataset registration.

What a registration is, and what it is not
------------------------------------------
C1 asks for datasets, extraction runs, authoritative source manifests,
source schemas, mapping versions, parsing configuration, reconciliation
rules and publication requirements - plus one prohibition that shapes the
whole module:

    "Use the existing Global Business Column Registry. Do not create
     another independent mapping system."

So a `DatasetRegistration` holds **no column names and no mappings**. It
references `business_column_id` values and a `mapping_version`, and the
authority on what those mean stays `app.columns.resolution`. The same
applies to the seven completeness dimensions: they live in
`app.datasets.completeness` and are referenced, not restated. Anything
duplicated here would drift, and a drifted copy of a mapping is how a
report ends up showing the wrong column.

What registration DOES decide is the identity of the thing being imported:
which files, from which extraction runs, under which schema and mapping
version. That identity is what makes an import idempotent (D2) and what a
reconciliation attaches to (D3).

Why registration cannot authorize an import
-------------------------------------------
Registering a dataset is bookkeeping. `import_readiness()` returns the
reasons an import may NOT proceed, and it is deliberately impossible to
construct a registration that reports ready while its mappings are
unapproved or its layout unverified. The owner's instruction is explicit
that mapping activation and real historical import are separate approval
gates, so this module can describe readiness and never grant it.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Final

from app.inventory.tool_provenance import ProvenanceRecord, unknown_provenance

#: Used wherever a value is not established. Mirrors the provenance module
#: rather than inventing a second sentinel.
UNKNOWN: Final[str] = "UNKNOWN"


class SourceFormat(str, Enum):
    """The physical format of a delivered file.

    Separate from the file extension on purpose: the archive's `.txt`
    files are TAB-separated with a header row (measured), which is a
    different parsing contract from `.csv`, and `.XLSX` is a different
    one again. C3 dispatches on this, never on the extension.
    """

    DELIMITED_TEXT = "delimited_text"
    EXCEL_WORKBOOK = "excel_workbook"
    FIXED_WIDTH = "fixed_width"
    UNKNOWN = "unknown"


class PublicationRequirement(str, Enum):
    """A condition that must hold before a dataset may be published.

    Enumerated so a publication decision cites requirements rather than
    a reviewer's recollection. D4 consumes these.
    """

    LAYOUT_VERIFIED = "layout_verified"
    MAPPINGS_APPROVED = "mappings_approved"
    RECORD_COUNT_RECONCILED = "record_count_reconciled"
    FINANCIAL_TOTAL_RECONCILED = "financial_total_reconciled"
    QUARANTINE_REVIEWED = "quarantine_reviewed"
    COMPANY_AUTHORIZATION_ENFORCED = "company_authorization_enforced"
    OWNER_APPROVAL_RECORDED = "owner_approval_recorded"


#: Every dataset must satisfy these. A registration cannot opt out: the
#: field is computed, not supplied.
BASELINE_REQUIREMENTS: Final[frozenset[PublicationRequirement]] = frozenset({
    PublicationRequirement.LAYOUT_VERIFIED,
    PublicationRequirement.MAPPINGS_APPROVED,
    PublicationRequirement.RECORD_COUNT_RECONCILED,
    PublicationRequirement.QUARANTINE_REVIEWED,
    PublicationRequirement.COMPANY_AUTHORIZATION_ENFORCED,
    PublicationRequirement.OWNER_APPROVAL_RECORDED,
})


@dataclass(frozen=True)
class SourceFile:
    """One authoritative file in a dataset's manifest.

    `relative_path` is relative to the archive root and is never joined
    to anything by this module - registration records identity, it does
    not open files.
    """

    relative_path: str
    extraction_run: str
    source_format: SourceFormat
    size_bytes: int | None = None
    sha256: str | None = None
    #: Verified row count EXCLUDING any header. None until counted.
    record_count: int | None = None
    #: Why this file is authoritative - a Wave B4 resolution reason.
    selection_reason: str = UNKNOWN

    @property
    def integrity_verified(self) -> bool:
        return self.sha256 is not None


@dataclass(frozen=True)
class ExtractionRun:
    """One extraction run delivering part of a dataset.

    Runs are NEVER merged or ranked against each other here. The measured
    KE5Z case: two runs split one fiscal year at the 31.03.2019 boundary
    and BOTH are required - 6,328,349 rows live in the second half. A
    registration that treated runs as rival versions would discard them.
    """

    run_id: str
    #: Inclusive coverage, as delivered. Strings, not dates: these are
    #: identities from directory names, not business values to compute on.
    coverage_from: str = UNKNOWN
    coverage_to: str = UNKNOWN
    provenance: ProvenanceRecord = field(
        default_factory=unknown_provenance
    )
    note: str = ""


@dataclass(frozen=True)
class SourceSchema:
    """The approved physical layout a delivered file must match.

    Holds POSITIONS and HEADERS - the physical facts - and
    `business_column_ids`, which are references into the Global Business
    Column Registry. It deliberately holds no canonical names: those live
    in the registry, and a copy here would be a second mapping system.

    `layout_fingerprint` is what C2 compares against. A fingerprint over
    the header row is the only thing that distinguishes two parser
    versions' output when the column COUNT happens to match - which is
    exactly the KE5Z situation (98 fields in both members).
    """

    schema_id: str
    schema_version: str
    column_count: int
    #: Header text by zero-based position, as delivered.
    headers: tuple[str, ...] = ()
    #: Registry references, parallel to `headers` where known. `None`
    #: marks a column with no approved mapping - which is the normal
    #: state and must not be filled in with a guess.
    business_column_ids: tuple[int | None, ...] = ()
    layout_fingerprint: str | None = None

    def __post_init__(self) -> None:
        if self.headers and len(self.headers) != self.column_count:
            raise ValueError(
                f"schema {self.schema_id!r} declares "
                f"column_count={self.column_count} but carries "
                f"{len(self.headers)} headers. Measured precedent: "
                "FBL1N_1885's columns.tsv describes 177 columns while its "
                "deliverable has 182, so a count that disagrees with the "
                "headers is a real and recurring defect, not a typo."
            )
        if self.business_column_ids and self.headers and (
            len(self.business_column_ids) != len(self.headers)
        ):
            raise ValueError(
                f"schema {self.schema_id!r}: "
                f"{len(self.business_column_ids)} registry references for "
                f"{len(self.headers)} headers. They must be parallel, or "
                "a reference silently describes the wrong column."
            )

    @property
    def mapped_column_count(self) -> int:
        return sum(1 for b in self.business_column_ids if b is not None)

    def duplicate_headers(self) -> dict[str, tuple[int, ...]]:
        """Headers appearing at more than one position.

        Measured and expected, not exceptional: ME2N_6400 has 14
        duplicate-label groups (`item_category` three times), and
        FBL1N_6400 collapses three distinct SAP fields onto one label
        each, which is what created Q20. C2 needs them enumerated.
        """
        seen: dict[str, list[int]] = {}
        for i, h in enumerate(self.headers):
            seen.setdefault(h.strip().lower(), []).append(i)
        return {h: tuple(v) for h, v in seen.items() if len(v) > 1}

    def blank_header_positions(self) -> tuple[int, ...]:
        """Positions with an empty header.

        SAP inserts blank-headed columns when a TAB splits a text field -
        the mechanism behind the KE5Z defect - so these carry meaning and
        must never be silently dropped.
        """
        return tuple(
            i for i, h in enumerate(self.headers) if not h.strip()
        )


@dataclass(frozen=True)
class ParsingConfig:
    """Source-specific parsing rules for one dataset.

    Every field defaults to the SAFE choice rather than the common one.
    `date_formats` is empty by default because the archive carries at
    least three formats, varying PER COLUMN, and the extraction tool
    confirms the format came from the extracting user's SU01 profile. A
    default of `DD.MM.YYYY` would silently misread `MM/DD/YYYY` dates for
    every day of the month below 13 - wrong, and invisible.
    """

    delimiter: str | None = None
    quote_char: str = '"'
    encoding: str = "utf-8"
    has_header: bool = True
    #: Verified formats, tried in order. EMPTY means "not established".
    date_formats: tuple[str, ...] = ()
    #: Decimal separator as delivered.
    decimal_separator: str = "."
    thousands_separator: str | None = None
    #: Columns whose leading zeros are significant. CLAUDE.md: "Leading
    #: zeros matter" - `lifnr` is stored unpadded and a zero-padded query
    #: returns 0 rows.
    preserve_leading_zeros: frozenset[str] = frozenset()
    #: True when a quoted field may contain a newline. C3 must not use
    #: naive line splitting where this holds.
    multiline_quoted_fields: bool = True

    @property
    def date_parsing_established(self) -> bool:
        return bool(self.date_formats)


@dataclass(frozen=True)
class ReconciliationRule:
    """One check a dataset must satisfy, with its expected value.

    `expected` is a string so an exact decimal survives round-tripping
    without ever becoming a float. The protected reference is
    `sum(dmshb) = -1,091,062,891.25`; representing that as a float would
    be a rounding decision taken silently.
    """

    rule_id: str
    description: str
    #: Exact expected value as text, or None when not yet established.
    expected: str | None = None
    #: The business column this applies to, by registry reference.
    business_column_id: int | None = None
    #: For a monetary rule: the currency the expectation is stated in.
    #: `dmshb` has one local currency (INR) so a single aggregate is
    #: valid; `wrshb` spans 15 document currencies and needs a
    #: per-currency breakdown, so a bare total there would be meaningless.
    currency_code: str | None = None
    tolerance: str = "0"

    def __post_init__(self) -> None:
        if self.tolerance != "0":
            raise ValueError(
                f"rule {self.rule_id!r}: tolerance must be exactly '0'. "
                "D3: \"A financial reconciliation difference must not be "
                "hidden by rounding.\" A non-zero tolerance is how a real "
                "discrepancy becomes invisible."
            )


@dataclass(frozen=True)
class DatasetRegistration:
    """Everything that identifies one importable dataset.

    Holds no column names and no mappings - see the module docstring.
    """

    dataset_id: str
    t_code: str
    #: Verified company code, or None. NEVER derived from the directory
    #: name: measured, `QM03_DR509` and `ZLO04_9004_9009_Export` carry a
    #: trailing token that is not a company code, and CJI3_6400 holds
    #: 5,218 records belonging to OTHER companies. Authorization reads the
    #: business column, not this field.
    company_code: str | None = None
    extraction_runs: tuple[ExtractionRun, ...] = ()
    source_manifest: tuple[SourceFile, ...] = ()
    source_schema: SourceSchema | None = None
    #: Identity of the approved mapping set, from the registry. A change
    #: here is a different import (D2).
    mapping_version: str = UNKNOWN
    parsing_config: ParsingConfig = field(default_factory=ParsingConfig)
    reconciliation_rules: tuple[ReconciliationRule, ...] = ()
    #: Dataset-specific requirements ON TOP OF the baseline.
    extra_publication_requirements: frozenset[PublicationRequirement] = (
        frozenset()
    )
    #: Open questions blocking this dataset, e.g. "Q20".
    blocked_by: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        runs = [r.run_id for r in self.extraction_runs]
        if len(runs) != len(set(runs)):
            raise ValueError(
                f"dataset {self.dataset_id!r} lists a duplicate "
                "extraction run; runs are distinct deliveries"
            )
        known = set(runs)
        orphans = sorted(
            {
                f.extraction_run
                for f in self.source_manifest
                if f.extraction_run not in known
            }
        )
        if orphans:
            raise ValueError(
                f"dataset {self.dataset_id!r}: manifest files reference "
                f"unregistered extraction run(s) {orphans}. A file whose "
                "run is unknown cannot be placed in historical coverage, "
                "and the measured KE5Z case shows run identity is what "
                "stops two halves of a fiscal year being treated as "
                "rival versions."
            )

    @property
    def publication_requirements(self) -> frozenset[PublicationRequirement]:
        """Baseline plus dataset-specific. The baseline is not optional."""
        return BASELINE_REQUIREMENTS | self.extra_publication_requirements

    @property
    def record_count_established(self) -> bool:
        return bool(self.source_manifest) and all(
            f.record_count is not None for f in self.source_manifest
        )

    @property
    def declared_record_count(self) -> int | None:
        """Sum of verified per-file counts, or None if any is unknown.

        Returns None rather than a partial sum: a partial total that
        looks like a total is precisely how a short import reports
        success.
        """
        if not self.record_count_established:
            return None
        return sum(f.record_count or 0 for f in self.source_manifest)

    @property
    def integrity_verified(self) -> bool:
        return bool(self.source_manifest) and all(
            f.integrity_verified for f in self.source_manifest
        )

    def files_for_run(self, run_id: str) -> tuple[SourceFile, ...]:
        return tuple(
            f for f in self.source_manifest if f.extraction_run == run_id
        )

    def import_readiness(self) -> tuple[str, ...]:
        """Reasons an import may NOT proceed. Empty means no reason found.

        An empty tuple is NOT an authorization. Mapping activation and
        real historical import are separate owner approval gates, and
        `PublicationRequirement.OWNER_APPROVAL_RECORDED` is in the
        baseline precisely so that stays explicit.
        """
        reasons: list[str] = []
        if not self.source_manifest:
            reasons.append("no authoritative source file is registered")
        if self.source_schema is None:
            reasons.append(
                "no source schema registered, so no layout can be verified"
            )
        elif self.source_schema.layout_fingerprint is None:
            reasons.append(
                "source schema has no layout fingerprint; C2 cannot prove "
                "the delivered file matches the approved layout"
            )
        if self.mapping_version == UNKNOWN:
            reasons.append(
                "mapping_version is UNKNOWN; a dataset cannot be imported "
                "under an unidentified mapping set"
            )
        if not self.record_count_established:
            unknown = [
                f.relative_path for f in self.source_manifest
                if f.record_count is None
            ]
            reasons.append(
                f"{len(unknown)} source file(s) have no verified record "
                "count, so a short import could not be detected"
            )
        if not self.parsing_config.date_parsing_established:
            reasons.append(
                "no verified date format; the archive carries at least "
                "three formats varying per column, so parsing dates "
                "without a verified format would misread them silently"
            )
        if not self.reconciliation_rules:
            reasons.append(
                "no reconciliation rule registered; an import with "
                "nothing to reconcile against cannot be shown correct"
            )
        for blocker in self.blocked_by:
            reasons.append(f"blocked by open question {blocker}")
        return tuple(reasons)

    @property
    def ready_for_import(self) -> bool:
        return not self.import_readiness()

    def to_row(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "t_code": self.t_code,
            "company_code": self.company_code,
            "extraction_runs": [r.run_id for r in self.extraction_runs],
            "source_file_count": len(self.source_manifest),
            "schema_id": (
                self.source_schema.schema_id if self.source_schema else None
            ),
            "schema_version": (
                self.source_schema.schema_version
                if self.source_schema else None
            ),
            "mapping_version": self.mapping_version,
            "declared_record_count": self.declared_record_count,
            "integrity_verified": self.integrity_verified,
            "reconciliation_rule_count": len(self.reconciliation_rules),
            "publication_requirements": sorted(
                r.value for r in self.publication_requirements
            ),
            "blocked_by": list(self.blocked_by),
            "import_readiness": list(self.import_readiness()),
            "ready_for_import": self.ready_for_import,
        }


class DatasetRegistry:
    """The registered datasets. One per `dataset_id`."""

    def __init__(self, registrations: Iterable[DatasetRegistration] = ()):
        self._by_id: dict[str, DatasetRegistration] = {}
        for reg in registrations:
            self.register(reg)

    def register(self, registration: DatasetRegistration) -> None:
        """Add a dataset. Re-registering the same id is refused.

        Silently replacing would make the registry order-dependent, and
        two registrations for one dataset means two different ideas of
        what it is.
        """
        existing = self._by_id.get(registration.dataset_id)
        if existing is not None:
            raise ValueError(
                f"dataset {registration.dataset_id!r} is already "
                "registered. Registration is additive: a dataset's "
                "identity is not redefined in place (archived data is "
                "immutable, and T-Code onboarding is additive)."
            )
        self._by_id[registration.dataset_id] = registration

    def get(self, dataset_id: str) -> DatasetRegistration:
        try:
            return self._by_id[dataset_id]
        except KeyError:
            raise KeyError(
                f"dataset {dataset_id!r} is not registered. Registering a "
                "dataset is a deliberate act; this is not a default."
            ) from None

    def __contains__(self, dataset_id: object) -> bool:
        return dataset_id in self._by_id

    def __len__(self) -> int:
        return len(self._by_id)

    def dataset_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_id))

    def all(self) -> tuple[DatasetRegistration, ...]:
        return tuple(self._by_id[k] for k in sorted(self._by_id))

    def importable(self) -> tuple[DatasetRegistration, ...]:
        return tuple(r for r in self.all() if r.ready_for_import)

    def blocked(self) -> dict[str, tuple[str, ...]]:
        return {
            r.dataset_id: r.import_readiness()
            for r in self.all() if not r.ready_for_import
        }

    def files_in_run(self, run_id: str) -> tuple[SourceFile, ...]:
        out: list[SourceFile] = []
        for reg in self.all():
            out.extend(reg.files_for_run(run_id))
        return tuple(out)


def duplicate_paths(
    registrations: Sequence[DatasetRegistration],
) -> dict[str, tuple[str, ...]]:
    """Source paths claimed by more than one dataset.

    A file registered to two datasets would be imported twice, so this
    is reported rather than resolved: which dataset owns it is a
    selection decision (Wave B4), not something to settle by order.
    """
    owners: dict[str, list[str]] = {}
    for reg in registrations:
        for f in reg.source_manifest:
            owners.setdefault(f.relative_path, []).append(reg.dataset_id)
    return {
        path: tuple(sorted(ds))
        for path, ds in owners.items() if len(set(ds)) > 1
    }
