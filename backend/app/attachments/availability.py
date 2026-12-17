"""Attachment availability, decided from evidence rather than from a flag.

Owner instruction 2026-12-05 section 7, which this module encodes literally:

  "Attachment availability must be based on: Verified physical file
   existence. Verified document relationship. File integrity. Source
   identity. User authorization. A DONE or EXPORTED flag alone does not
   prove the file is available."

That sentence is a specification, so `AvailabilityEvidence` has exactly
those five fields and `decide()` requires all five. A `DONE` status from an
extraction workbook is accepted as *one input* to "the extractor believed
it fetched this", and it is explicitly NOT sufficient on its own - there is
a test asserting a DONE flag with no verified file yields UNAVAILABLE.

Why that caution is justified by measurement, not theory: FBL1N_1885's own
`Attachment_Mapping` sheet records 9,522 DONE, 2,241 FAILED, 518 EXPORTED
and 11 NONE. The 2,241 failures all say "SAP did not deliver the file" -
the extractor asked, and the content repository refused. A row existed for
every one of them. So a link row proves an attachment was *expected*, never
that bytes exist.

Separate populations
--------------------
Section 7 also says: "Keep these populations separate until their scope,
overlap and counting units are verified. Do not add the counts together
and claim a unique missing-attachment total without reconciliation."

`GapPopulation` is therefore a named enum and `AttachmentGapReport` refuses
to produce a grand total. `total()` does not exist; `counts_by_population()`
returns the breakdown. A caller that wants one number has to reconcile the
populations first, and reconciliation is not something this module can fake.

No SAP connectivity
-------------------
"Do not require SAP connectivity for attachment viewing. Do not promise
SAP-side recovery." Nothing here contacts anything. An unavailable
attachment is reported as a permanent property of the archive, and the
remedy text never says "retry" or "ask Basis" to an end user.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final


class Availability(str, Enum):
    """The verdict for one attachment reference."""

    AVAILABLE = "AVAILABLE"
    #: The archive records the attachment but the bytes were never
    #: delivered. Permanent: the source system is decommissioned.
    NOT_DELIVERED = "NOT_DELIVERED"
    #: A file exists but failed an integrity check, so it will not be served.
    CORRUPT = "CORRUPT"
    #: The caller may not see this attachment. Deliberately distinct from
    #: NOT_DELIVERED so the UI does not tell an unauthorised user whether
    #: the file exists.
    NOT_AUTHORIZED = "NOT_AUTHORIZED"
    #: Nobody has checked yet. The honest default.
    UNVERIFIED = "UNVERIFIED"


class GapPopulation(str, Enum):
    """Independently measured populations of missing attachments.

    These are NOT summable. Each was counted from a different source, with
    a different counting unit, over a different scope:

    * `LINKED_NOT_FETCHED` - 24,944, the attachments linked in the archive
      for which no retrieval was attempted (Q5, original scope).
    * `FETCH_REFUSED_BY_ARCHIVE` - 2,241 failures across 2,239 distinct
      documents in FBL1N_1885, where retrieval WAS attempted and the SAP
      content repository refused (D2).
    * `STALE_FLAG` - rows whose recorded status is not supported by a
      verified file.
    * `IDENTIFIER_MISMATCH` - rows whose object identifier did not match
      between padded and unpadded forms.

    Note the counting units already differ in the two measured
    populations: 2,241 *failures* over 2,239 *documents*. Adding 24,944 to
    either would produce a number with no defined meaning.
    """

    LINKED_NOT_FETCHED = "LINKED_NOT_FETCHED"
    FETCH_REFUSED_BY_ARCHIVE = "FETCH_REFUSED_BY_ARCHIVE"
    STALE_FLAG = "STALE_FLAG"
    IDENTIFIER_MISMATCH = "IDENTIFIER_MISMATCH"


#: Extraction-workbook status values. Recorded as provenance; NEVER used
#: alone to decide availability.
class SourceStatus(str, Enum):
    DONE = "DONE"
    EXPORTED = "EXPORTED"
    FAILED = "FAILED"
    NONE = "NONE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class AvailabilityEvidence:
    """The five checks section 7 requires. All five, every time.

    Each is tri-state (`True` / `False` / `None` = not checked) because
    "checked and false" and "never checked" lead to different verdicts:
    the first is NOT_DELIVERED, the second is UNVERIFIED. Collapsing them
    into a bool would turn an unchecked attachment into a confident claim.
    """

    #: The file is physically present in the archive storage.
    physical_file_exists: bool | None = None
    #: The file is linked to THIS business document, verified.
    document_relationship_verified: bool | None = None
    #: Checksum/size verified against what was recorded at extraction.
    integrity_verified: bool | None = None
    #: The source system/company the attachment came from is identified.
    source_identity_verified: bool | None = None
    #: The requesting user is authorized for it.
    user_authorized: bool | None = None

    #: Provenance only. Never decides the verdict on its own.
    source_status: SourceStatus = SourceStatus.UNKNOWN

    def unchecked(self) -> tuple[str, ...]:
        """Which required checks have not been performed."""
        return tuple(
            name
            for name, value in (
                ("physical_file_exists", self.physical_file_exists),
                (
                    "document_relationship_verified",
                    self.document_relationship_verified,
                ),
                ("integrity_verified", self.integrity_verified),
                ("source_identity_verified", self.source_identity_verified),
                ("user_authorized", self.user_authorized),
            )
            if value is None
        )


@dataclass(frozen=True)
class AvailabilityVerdict:
    availability: Availability
    #: Plain English, shown to the user. Never promises recovery.
    message: str
    #: Machine-readable, for the frontend to pick an icon.
    reason_code: str
    evidence: AvailabilityEvidence

    @property
    def is_viewable(self) -> bool:
        return self.availability is Availability.AVAILABLE


_PERMANENT_NOTICE: Final = (
    "This attachment is not available in the historical archive. The "
    "source system has been decommissioned, so it cannot be retrieved."
)


def decide(evidence: AvailabilityEvidence) -> AvailabilityVerdict:
    """Turn evidence into a verdict.

    Order matters and is deliberate:

    1. Authorization first - an unauthorized caller learns nothing about
       whether the file exists.
    2. Unchecked evidence second - UNVERIFIED beats a guess.
    3. Then the substantive failures.

    A `DONE` source status appears nowhere in this function's logic. That
    is the point: it is carried in the evidence for the audit trail and
    ignored for the decision.
    """
    if evidence.user_authorized is False:
        return AvailabilityVerdict(
            Availability.NOT_AUTHORIZED,
            "You are not authorized to view this attachment.",
            "ATTACHMENT_NOT_AUTHORIZED",
            evidence,
        )

    missing = evidence.unchecked()
    if missing:
        return AvailabilityVerdict(
            Availability.UNVERIFIED,
            "Availability of this attachment has not been verified.",
            "ATTACHMENT_UNVERIFIED",
            evidence,
        )

    if evidence.physical_file_exists is False:
        return AvailabilityVerdict(
            Availability.NOT_DELIVERED, _PERMANENT_NOTICE,
            "ATTACHMENT_NOT_DELIVERED", evidence,
        )

    if evidence.document_relationship_verified is False:
        # A file exists but we cannot prove it belongs to this document.
        # Serving it would risk showing one vendor's invoice on another's
        # line item, so this is refused as firmly as a missing file.
        return AvailabilityVerdict(
            Availability.NOT_DELIVERED,
            "This attachment could not be confirmed as belonging to this "
            "document, so it is not displayed.",
            "ATTACHMENT_RELATIONSHIP_UNVERIFIED", evidence,
        )

    if evidence.source_identity_verified is False:
        return AvailabilityVerdict(
            Availability.NOT_DELIVERED,
            "The source of this attachment could not be identified, so it "
            "is not displayed.",
            "ATTACHMENT_SOURCE_UNIDENTIFIED", evidence,
        )

    if evidence.integrity_verified is False:
        return AvailabilityVerdict(
            Availability.CORRUPT,
            "This attachment failed its integrity check and is not "
            "displayed. The stored file is damaged.",
            "ATTACHMENT_CORRUPT", evidence,
        )

    return AvailabilityVerdict(
        Availability.AVAILABLE, "Attachment available.",
        "ATTACHMENT_AVAILABLE", evidence,
    )


@dataclass(frozen=True)
class PopulationCount:
    """One measured population. Carries its own counting unit."""

    population: GapPopulation
    count: int
    #: What is being counted: "attachments", "documents", "link rows".
    #: Two populations with different units cannot be compared, let alone
    #: added - recording the unit is what makes that checkable.
    counting_unit: str
    scope: str
    evidence: str

    def __post_init__(self) -> None:
        if self.count < 0:
            raise ValueError("a population count cannot be negative")
        if not self.counting_unit.strip():
            raise ValueError(
                "counting_unit is required: a count whose unit is unknown "
                "cannot be reconciled against another population"
            )
        if not self.evidence.strip():
            raise ValueError("evidence is required for a population count")


class AttachmentGapReport:
    """The measured attachment gaps, kept apart.

    There is deliberately no `total()` method. Section 7 forbids a summed
    unique total before reconciliation, and the cleanest way to honour that
    is to make the sum unavailable rather than to document that it should
    not be used.
    """

    def __init__(self, populations: tuple[PopulationCount, ...]) -> None:
        seen: set[GapPopulation] = set()
        for p in populations:
            if p.population in seen:
                raise ValueError(
                    f"population {p.population.value} declared twice; each "
                    f"population is measured once"
                )
            seen.add(p.population)
        self._populations = populations

    def counts_by_population(self) -> dict[str, dict[str, object]]:
        return {
            p.population.value: {
                "count": p.count,
                "counting_unit": p.counting_unit,
                "scope": p.scope,
                "evidence": p.evidence,
            }
            for p in self._populations
        }

    @property
    def populations(self) -> tuple[PopulationCount, ...]:
        return self._populations

    def reconciliation_notice(self) -> str:
        """Why no single number is offered."""
        units = {p.counting_unit for p in self._populations}
        return (
            "These attachment gap populations are measured separately and "
            "are not additive: they cover different scopes and use "
            f"different counting units ({', '.join(sorted(units))}). "
            "A unique total requires reconciliation that has not been "
            "performed."
        )


#: The populations measured so far. Both entries are counts this project
#: verified; neither is an estimate.
MEASURED_GAPS: Final = AttachmentGapReport((
    PopulationCount(
        population=GapPopulation.LINKED_NOT_FETCHED,
        count=24_944,
        counting_unit="linked attachments",
        scope="archive-wide, per Q5 as originally raised",
        evidence=(
            "Q5: attachments linked in the archive for which no retrieval "
            "was attempted. Still open with the Extraction Team."
        ),
    ),
    PopulationCount(
        population=GapPopulation.FETCH_REFUSED_BY_ARCHIVE,
        count=2_241,
        counting_unit="failed attachment retrievals",
        scope="FBL1N_1885 only",
        evidence=(
            "Measured 2026-12-05 from FBL1N_1885's Attachment_Mapping "
            "sheet: 2,241 rows with state FAILED across 2,239 distinct "
            "documents (18.2% of 12,292), every one reading 'SAP did not "
            "deliver the file'. Note the counting units differ within this "
            "population itself - 2,241 retrievals over 2,239 documents - "
            "which is why it is not merged with any other population."
        ),
    ),
))
