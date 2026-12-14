"""Wave 5.1 - centralized registry resolution.

ONE place that turns a stable `business_column_id` plus a dataset into a
physical column identifier. Every consumer - selection configuration, the
query builder, exports, the API layer - goes through here, so there is one
answer per question and no module grows its own naming.

What this module refuses to do is the point of it:

* It never resolves an UNAPPROVED mapping. A proposal is not a mapping.
* It never accepts a SAP technical field name as a public input.
* It never returns a physical identifier assembled from registry text -
  callers receive a validated identifier they must bind as a parameter or
  look up in an allow-list, never interpolate.
* A valid business column id alone does not authorize use for a dataset:
  the id must be mapped FOR THAT DATASET, approved, and non-excluded.

All of this runs against synthetic fixtures until real mappings are
approved; `ResolutionSource` records which it was.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Final

#: A physical column identifier we are willing to emit. Deliberately
#: stricter than PostgreSQL allows: snake_case, starts with a letter. Any
#: identifier that fails this never reaches SQL construction.
_SAFE_IDENTIFIER: Final = re.compile(r"^[a-z][a-z0-9_]{0,62}$")


class MappingStatus(str, Enum):
    PROVISIONAL = "PROVISIONAL"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXCLUDED = "EXCLUDED"


class ResolutionSource(str, Enum):
    SYNTHETIC_FIXTURE = "SYNTHETIC_FIXTURE"
    REAL_APPROVED = "REAL_APPROVED"


class ResolutionRefusal(str, Enum):
    """Why a resolution was refused. One per failure mode, because a
    caller that cannot tell them apart will retry the wrong one."""

    UNKNOWN_BUSINESS_COLUMN = "UNKNOWN_BUSINESS_COLUMN"
    NOT_MAPPED_FOR_DATASET = "NOT_MAPPED_FOR_DATASET"
    MAPPING_NOT_APPROVED = "MAPPING_NOT_APPROVED"
    MAPPING_EXCLUDED = "MAPPING_EXCLUDED"
    BLOCKED_PENDING_QUESTION = "BLOCKED_PENDING_QUESTION"
    SAP_FIELD_NAME_REJECTED = "SAP_FIELD_NAME_REJECTED"
    UNSAFE_IDENTIFIER = "UNSAFE_IDENTIFIER"
    DATASET_NOT_PROFILED = "DATASET_NOT_PROFILED"
    LAYOUT_UNVERIFIED = "LAYOUT_UNVERIFIED"


class ResolutionError(LookupError):
    """A resolution was refused. Carries the machine-readable reason."""

    def __init__(self, refusal: ResolutionRefusal, detail: str) -> None:
        super().__init__(f"[{refusal.value}] {detail}")
        self.refusal = refusal
        self.detail = detail


@dataclass(frozen=True)
class BusinessColumn:
    """A stable registry concept. `business_column_id` is the reference
    consumers store - never a copy of the name, so a rename cannot orphan
    a selection configuration (Q26)."""

    business_column_id: int
    canonical_name: str
    display_label: str
    data_type: str
    currency_basis_column: str | None = None
    quantity_basis_column: str | None = None
    is_identifier: bool = False


@dataclass(frozen=True)
class ColumnMapping:
    """One (dataset, business column) -> physical column binding."""

    business_column_id: int
    dataset_id: str
    physical_column: str
    source_position: int
    source_header: str
    sap_field_name: str | None
    status: MappingStatus
    provenance: str
    blocked_by: str | None = None


@dataclass(frozen=True)
class ResolvedColumn:
    business_column_id: int
    canonical_name: str
    physical_column: str
    dataset_id: str
    data_type: str
    source: ResolutionSource
    currency_basis_column: str | None = None
    quantity_basis_column: str | None = None


class RegistryResolver:
    """The single resolution entry point.

    `profiled_datasets` is required and not defaulted to "all": fiscal
    semantics are unprofiled for 6 of 8 datasets (R-48), and a resolver
    that silently serves an unprofiled dataset would re-open that risk.
    """

    def __init__(
        self,
        *,
        columns: dict[int, BusinessColumn],
        mappings: list[ColumnMapping],
        profiled_datasets: frozenset[str],
        source: ResolutionSource,
        verified_layouts: frozenset[str] | None = None,
    ) -> None:
        self._columns = dict(columns)
        self._by_key: dict[tuple[int, str], ColumnMapping] = {}
        for m in mappings:
            key = (m.business_column_id, m.dataset_id)
            if key in self._by_key:
                raise ValueError(
                    f"duplicate mapping for business column "
                    f"{m.business_column_id} in dataset {m.dataset_id}: a "
                    f"concept must bind to exactly one physical column per "
                    f"dataset"
                )
            self._by_key[key] = m
        self._profiled = frozenset(profiled_datasets)
        self._source = source
        self._verified = (
            frozenset(verified_layouts)
            if verified_layouts is not None
            else frozenset(profiled_datasets)
        )

    @property
    def source(self) -> ResolutionSource:
        return self._source

    def resolve(
        self, *, business_column_id: int, dataset_id: str
    ) -> ResolvedColumn:
        """A stable id plus a dataset -> a physical column, or a refusal."""
        col = self._columns.get(business_column_id)
        if col is None:
            raise ResolutionError(
                ResolutionRefusal.UNKNOWN_BUSINESS_COLUMN,
                f"no business column with id {business_column_id}",
            )

        if dataset_id not in self._profiled:
            raise ResolutionError(
                ResolutionRefusal.DATASET_NOT_PROFILED,
                f"dataset {dataset_id} is not profiled; period and column "
                f"selection stay gated off (R-48)",
            )

        if dataset_id not in self._verified:
            raise ResolutionError(
                ResolutionRefusal.LAYOUT_UNVERIFIED,
                f"dataset {dataset_id} has no verified source layout; a "
                f"mapping cannot be trusted against an unverified layout",
            )

        mapping = self._by_key.get((business_column_id, dataset_id))
        if mapping is None:
            # The §6 rule: a valid id alone does not authorize a dataset.
            raise ResolutionError(
                ResolutionRefusal.NOT_MAPPED_FOR_DATASET,
                f"business column {col.canonical_name!r} "
                f"(id {business_column_id}) has no mapping for dataset "
                f"{dataset_id}; a valid id does not authorize an unrelated "
                f"dataset",
            )

        if mapping.blocked_by:
            raise ResolutionError(
                ResolutionRefusal.BLOCKED_PENDING_QUESTION,
                f"{col.canonical_name!r} in {dataset_id} is blocked by "
                f"{mapping.blocked_by}",
            )

        if mapping.status is MappingStatus.EXCLUDED:
            raise ResolutionError(
                ResolutionRefusal.MAPPING_EXCLUDED,
                f"{col.canonical_name!r} is excluded for {dataset_id} "
                f"({mapping.provenance})",
            )

        if mapping.status is not MappingStatus.APPROVED:
            raise ResolutionError(
                ResolutionRefusal.MAPPING_NOT_APPROVED,
                f"{col.canonical_name!r} in {dataset_id} is "
                f"{mapping.status.value}, not APPROVED; a proposal is not a "
                f"mapping",
            )

        if not _SAFE_IDENTIFIER.match(mapping.physical_column):
            raise ResolutionError(
                ResolutionRefusal.UNSAFE_IDENTIFIER,
                f"physical column {mapping.physical_column!r} is not a safe "
                f"identifier and will not be emitted",
            )

        return ResolvedColumn(
            business_column_id=col.business_column_id,
            canonical_name=col.canonical_name,
            physical_column=mapping.physical_column,
            dataset_id=dataset_id,
            data_type=col.data_type,
            source=self._source,
            currency_basis_column=col.currency_basis_column,
            quantity_basis_column=col.quantity_basis_column,
        )

    def concept(self, business_column_id: int) -> BusinessColumn | None:
        """The registry concept for an id, without resolving a mapping.

        Exists so consumers that need the *label* (the API field-metadata
        generator) do not have to reach into private state, and so they
        cannot accidentally obtain one for a dataset the concept is not
        approved for - this returns the concept only, never a physical
        column. Resolution still goes through `resolve`.
        """
        return self._columns.get(business_column_id)

    def all_concepts(self) -> tuple[BusinessColumn, ...]:
        """Every registry concept, for naming-conformance checks.

        The approved vocabulary has to come from the persisted registry:
        owner instruction 2026-12-05 §3 makes it the authoritative
        runtime naming source and forbids an independent naming
        dictionary, so a hard-coded copy of these names elsewhere would
        BE that forbidden dictionary.

        Returns concepts only - never a physical column, and never a
        dataset mapping. Resolution still goes through `resolve`.
        """
        return tuple(self._columns.values())

    def resolve_by_name(
        self, *, canonical_name: str, dataset_id: str
    ) -> ResolvedColumn:
        """Resolve by canonical English name, as a public API filter would.

        Refuses a SAP technical field name outright: Q17 forbids any SAP
        name as an application-facing identifier, and accepting one here
        would make the API surface inconsistent with the exports.
        """
        from app.columns.validation import SAP_TECHNICAL_FIELD_NAMES

        # The blocklist is stored lowercase. Compare case-insensitively so a
        # lowercase `bukrs` filter is refused exactly like `BUKRS` - an
        # earlier `.upper()` comparison silently matched nothing and let
        # the check fall through to a generic "unknown column" refusal.
        if canonical_name.strip().lower() in SAP_TECHNICAL_FIELD_NAMES:
            raise ResolutionError(
                ResolutionRefusal.SAP_FIELD_NAME_REJECTED,
                f"{canonical_name!r} is a SAP technical field name; public "
                f"filters use English business names only (Q17)",
            )

        for col in self._columns.values():
            if col.canonical_name == canonical_name:
                return self.resolve(
                    business_column_id=col.business_column_id,
                    dataset_id=dataset_id,
                )
        raise ResolutionError(
            ResolutionRefusal.UNKNOWN_BUSINESS_COLUMN,
            f"no business column named {canonical_name!r}",
        )

    def approved_columns_for(self, dataset_id: str) -> tuple[ResolvedColumn, ...]:
        """Every column a dataset may legitimately expose, in name order.

        Used to build a default report column set WITHOUT silently omitting
        a blocked field: callers compare this against the mandatory set and
        report the gap rather than shortening the output quietly.
        """
        out = []
        for (bcid, ds) in self._by_key:
            if ds != dataset_id:
                continue
            try:
                out.append(self.resolve(business_column_id=bcid, dataset_id=ds))
            except ResolutionError:
                continue
        return tuple(sorted(out, key=lambda r: r.canonical_name))

    def blocked_columns_for(self, dataset_id: str) -> tuple[tuple[str, str], ...]:
        """(canonical_name, reason) for every column this dataset cannot
        expose. The companion to `approved_columns_for`: a report that
        cannot be complete must say so, never omit silently."""
        out: list[tuple[str, str]] = []
        for bcid, ds in self._by_key:
            if ds != dataset_id:
                continue
            try:
                self.resolve(business_column_id=bcid, dataset_id=ds)
            except ResolutionError as exc:
                col = self._columns.get(bcid)
                name = col.canonical_name if col else f"id:{bcid}"
                out.append((name, exc.refusal.value))
        return tuple(sorted(out))
