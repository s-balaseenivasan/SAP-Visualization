"""Dataset and extraction completeness metadata (owner instruction section 8).

Why this module exists
----------------------
A delivered dataset is not simply "complete" or "incomplete". The audit of
2026-12-05 found datasets that are complete in one dimension and not in
another, and collapsing those into one flag loses exactly the information a
user needs:

* **FBL1N_1885** - transaction records verified complete (17/17 periods, counts
  sum to 11,688), while **2,239 of 12,287 documents (18.2%)** have archived
  attachments the SAP content repository never delivered.
* **ZFI111_6400** - date coverage `fully covered` and 102 of 103 runs
  reconcile, but **2 lines are unexplained** in one month of a billing and
  sales-tax register.
* **ZQM36_6400** - **2 of 239,954** production orders were not downloaded.

One boolean would have to call each of these "incomplete", which would be
true and useless. Seven independent dimensions keep them distinguishable.

Design rules this module enforces
---------------------------------
* **Transaction completeness and attachment completeness never merge.** They
  are separate fields and there is no combined property that averages them.
* **A dimension defaults to UNVERIFIED, never to VERIFIED_COMPLETE.** Absence
  of evidence is not evidence of completeness.
* **A financial reconciliation difference blocks publication** until approved,
  because a plausible-looking wrong total is worse than a visible gap.
* **An archive limitation is not an application blocker.** `ZQM36_6400` is
  missing 2 orders of 239,954; its other 239,952 remain retrievable.

The source system is gone (the SAP validity period has ended), so these
states describe a **fixed historical archive**. Nothing here assumes a future
re-extraction, an ArchiveLink retry or SAP connectivity.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class CompletenessState(str, Enum):
    """One dimension's state. Ordered loosely worst-to-best for display."""

    #: Measured, reconciled, and matching the source's own counts.
    VERIFIED_COMPLETE = "VERIFIED_COMPLETE"
    #: Some of the population is present and the shortfall is quantified.
    PARTIAL = "PARTIAL"
    #: A reconciliation difference exists. Distinct from PARTIAL: nothing is
    #: known to be absent, but the numbers do not agree.
    RECONCILIATION_DIFFERENCE = "RECONCILIATION_DIFFERENCE"
    #: Specific records are known and named to be absent.
    KNOWN_MISSING_RECORDS = "KNOWN_MISSING_RECORDS"
    #: Not measured. The default - never assume completeness.
    UNVERIFIED = "UNVERIFIED"
    #: The dimension does not apply (e.g. attachments for a master extract).
    NOT_APPLICABLE = "NOT_APPLICABLE"


#: States that must not be published without explicit owner approval.
#: A reconciliation difference in financial data produces plausible-looking
#: wrong totals, which is the failure mode this project treats as worst.
_PUBLICATION_BLOCKING: frozenset[CompletenessState] = frozenset({
    CompletenessState.RECONCILIATION_DIFFERENCE,
})


@dataclass(frozen=True)
class DimensionStatus:
    """One dimension's state plus the evidence for it.

    `evidence` is required and must be non-empty: a state without evidence
    is an assertion, and this project does not record assertions as
    measurements.
    """

    state: CompletenessState
    evidence: str
    #: Quantified shortfall, where one is known. Both or neither.
    affected_count: int | None = None
    population_count: int | None = None

    def __post_init__(self) -> None:
        if not self.evidence.strip():
            raise ValueError(
                "a completeness state requires evidence; an unevidenced "
                "state must be UNVERIFIED with that stated"
            )
        if (self.affected_count is None) != (self.population_count is None):
            raise ValueError(
                "affected_count and population_count must be given together: "
                "a shortfall without its population cannot be interpreted"
            )
        for name, val in (
            ("affected_count", self.affected_count),
            ("population_count", self.population_count),
        ):
            if val is not None and val < 0:
                raise ValueError(f"{name} must not be negative")
        if (
            self.affected_count is not None
            and self.population_count is not None
            and self.affected_count > self.population_count
        ):
            raise ValueError(
                "affected_count cannot exceed population_count"
            )

    @property
    def affected_share(self) -> float | None:
        """Affected fraction, or None when not quantified."""
        if self.affected_count is None or not self.population_count:
            return None
        return self.affected_count / self.population_count

    def describe(self) -> str:
        """One user-facing line. Never hides a shortfall."""
        if self.affected_count is None:
            return f"{self.state.value}: {self.evidence}"
        share = self.affected_share
        pct = f" ({share:.1%})" if share is not None else ""
        return (
            f"{self.state.value}: {self.affected_count:,} of "
            f"{self.population_count:,}{pct} — {self.evidence}"
        )


_UNVERIFIED = DimensionStatus(
    CompletenessState.UNVERIFIED, "not measured"
)


@dataclass(frozen=True)
class DatasetCompleteness:
    """Seven independent dimensions for one dataset.

    Every dimension defaults to UNVERIFIED. There is deliberately **no**
    single `is_complete` property: callers must say which dimension they
    mean, which is the whole point of separating them.
    """

    dataset_id: str
    t_code: str
    company_code: str

    transaction_records: DimensionStatus = _UNVERIFIED
    source_layout_verification: DimensionStatus = _UNVERIFIED
    column_mapping_approval: DimensionStatus = _UNVERIFIED
    reconciliation: DimensionStatus = _UNVERIFIED
    attachment_availability: DimensionStatus = _UNVERIFIED
    import_processing: DimensionStatus = _UNVERIFIED
    publication_readiness: DimensionStatus = _UNVERIFIED

    #: Named, permanent gaps in the delivered archive. The SAP source is
    #: gone, so these are not expected to be filled.
    archive_limitations: tuple[str, ...] = field(default=())

    def dimensions(self) -> tuple[tuple[str, DimensionStatus], ...]:
        return (
            ("transaction_records", self.transaction_records),
            ("source_layout_verification", self.source_layout_verification),
            ("column_mapping_approval", self.column_mapping_approval),
            ("reconciliation", self.reconciliation),
            ("attachment_availability", self.attachment_availability),
            ("import_processing", self.import_processing),
            ("publication_readiness", self.publication_readiness),
        )

    @property
    def requires_publication_approval(self) -> bool:
        """True when some dimension must not be published unapproved."""
        return any(
            s.state in _PUBLICATION_BLOCKING for _, s in self.dimensions()
        )

    @property
    def blocking_dimensions(self) -> tuple[str, ...]:
        return tuple(
            name for name, s in self.dimensions()
            if s.state in _PUBLICATION_BLOCKING
        )

    def notices(self) -> tuple[str, ...]:
        """Lines a T-Code catalogue entry and a report header must carry.

        Only dimensions that are not VERIFIED_COMPLETE produce a notice, so
        a clean dataset is not cluttered - but an UNVERIFIED one still
        speaks up, because silence would read as "fine".
        """
        out: list[str] = []
        for name, s in self.dimensions():
            if s.state is CompletenessState.VERIFIED_COMPLETE:
                continue
            if s.state is CompletenessState.NOT_APPLICABLE:
                continue
            out.append(f"{name.replace('_', ' ')} — {s.describe()}")
        out.extend(f"Archive limitation — {x}" for x in self.archive_limitations)
        if self.requires_publication_approval:
            out.append(
                "PUBLICATION REQUIRES OWNER APPROVAL: unresolved "
                f"reconciliation difference in {', '.join(self.blocking_dimensions)}"
            )
        return tuple(out)
