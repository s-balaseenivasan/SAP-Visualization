"""Attachment availability must come from evidence, not from a flag.

Each test here corresponds to a sentence in owner instruction section 7.
They are written as refusals, because every one of them is a thing the
application could plausibly do wrong and look correct while doing it.
"""
from __future__ import annotations

import pytest

from app.attachments.availability import (
    MEASURED_GAPS,
    AttachmentGapReport,
    Availability,
    AvailabilityEvidence,
    GapPopulation,
    PopulationCount,
    SourceStatus,
    decide,
)

ALL_GOOD = AvailabilityEvidence(
    physical_file_exists=True,
    document_relationship_verified=True,
    integrity_verified=True,
    source_identity_verified=True,
    user_authorized=True,
    source_status=SourceStatus.DONE,
)


def _with(**kw: object) -> AvailabilityEvidence:
    base = {
        "physical_file_exists": True,
        "document_relationship_verified": True,
        "integrity_verified": True,
        "source_identity_verified": True,
        "user_authorized": True,
    }
    base.update(kw)
    return AvailabilityEvidence(**base)  # type: ignore[arg-type]


class TestAFlagIsNotProof:
    """'A DONE or EXPORTED flag alone does not prove the file is available.'"""

    @pytest.mark.parametrize(
        "status", [SourceStatus.DONE, SourceStatus.EXPORTED]
    )
    def test_a_positive_flag_with_no_verified_file_is_not_available(
        self, status: SourceStatus
    ) -> None:
        verdict = decide(AvailabilityEvidence(source_status=status))
        assert verdict.availability is Availability.UNVERIFIED
        assert not verdict.is_viewable

    def test_a_done_flag_cannot_override_a_missing_file(self) -> None:
        verdict = decide(
            _with(physical_file_exists=False, source_status=SourceStatus.DONE)
        )
        assert verdict.availability is Availability.NOT_DELIVERED

    def test_a_failed_flag_does_not_block_a_fully_verified_file(self) -> None:
        """The flag is provenance in BOTH directions.

        A stale FAILED status must not hide a file that is physically
        present and verified - that would discard a real attachment on the
        strength of a workbook cell.
        """
        verdict = decide(_with(source_status=SourceStatus.FAILED))
        assert verdict.availability is Availability.AVAILABLE


class TestAllFiveChecksAreRequired:
    @pytest.mark.parametrize(
        "field",
        [
            "physical_file_exists",
            "document_relationship_verified",
            "integrity_verified",
            "source_identity_verified",
            "user_authorized",
        ],
    )
    def test_an_unchecked_dimension_yields_unverified(self, field: str) -> None:
        verdict = decide(_with(**{field: None}))
        assert verdict.availability is Availability.UNVERIFIED
        assert field in verdict.evidence.unchecked()

    def test_all_five_verified_is_available(self) -> None:
        assert decide(ALL_GOOD).availability is Availability.AVAILABLE
        assert decide(ALL_GOOD).is_viewable

    def test_unchecked_is_distinct_from_checked_false(self) -> None:
        """`None` and `False` must not collapse into one verdict."""
        unchecked = decide(_with(physical_file_exists=None))
        absent = decide(_with(physical_file_exists=False))
        assert unchecked.availability is Availability.UNVERIFIED
        assert absent.availability is Availability.NOT_DELIVERED
        assert unchecked.availability is not absent.availability


class TestAuthorizationDoesNotLeakExistence:
    def test_unauthorized_is_reported_before_anything_else(self) -> None:
        """An unauthorised caller must not learn the file is missing."""
        verdict = decide(_with(user_authorized=False, physical_file_exists=False))
        assert verdict.availability is Availability.NOT_AUTHORIZED
        assert "not authorized" in verdict.message.lower()
        assert "decommissioned" not in verdict.message

    def test_unauthorized_beats_unverified(self) -> None:
        verdict = decide(
            AvailabilityEvidence(user_authorized=False)
        )
        assert verdict.availability is Availability.NOT_AUTHORIZED


class TestVerdictsNeverPromiseRecovery:
    """'Do not require SAP connectivity... Do not promise SAP-side recovery.'"""

    @pytest.mark.parametrize(
        "evidence",
        [
            _with(physical_file_exists=False),
            _with(document_relationship_verified=False),
            _with(integrity_verified=False),
            _with(source_identity_verified=False),
        ],
    )
    def test_no_message_suggests_a_retry_or_sap_contact(
        self, evidence: AvailabilityEvidence
    ) -> None:
        message = decide(evidence).message.lower()
        for forbidden in ("retry", "try again", "basis", "contact sap",
                          "reconnect", "will be available"):
            assert forbidden not in message

    def test_the_permanent_case_says_decommissioned(self) -> None:
        verdict = decide(_with(physical_file_exists=False))
        assert "decommissioned" in verdict.message

    def test_a_mismatched_relationship_is_refused_not_served(self) -> None:
        """Serving an unprovable link could show another party's document."""
        verdict = decide(_with(document_relationship_verified=False))
        assert verdict.availability is Availability.NOT_DELIVERED
        assert not verdict.is_viewable


class TestCorruptIsItsOwnVerdict:
    def test_failed_integrity_is_corrupt_not_missing(self) -> None:
        verdict = decide(_with(integrity_verified=False))
        assert verdict.availability is Availability.CORRUPT
        assert verdict.availability is not Availability.NOT_DELIVERED


class TestPopulationsAreNeverSummed:
    """'Do not add the counts together and claim a unique total.'"""

    def test_the_report_offers_no_total(self) -> None:
        assert not hasattr(MEASURED_GAPS, "total")
        assert not hasattr(MEASURED_GAPS, "total_missing")
        assert not hasattr(MEASURED_GAPS, "unique_total")

    def test_populations_stay_separate(self) -> None:
        counts = MEASURED_GAPS.counts_by_population()
        assert counts[GapPopulation.LINKED_NOT_FETCHED.value]["count"] == 24_944
        assert (
            counts[GapPopulation.FETCH_REFUSED_BY_ARCHIVE.value]["count"] == 2_241
        )

    def test_counting_units_differ_and_are_recorded(self) -> None:
        """The units are the evidence that the counts are not comparable."""
        units = {p.counting_unit for p in MEASURED_GAPS.populations}
        assert len(units) > 1

    def test_the_reconciliation_notice_explains_the_refusal(self) -> None:
        notice = MEASURED_GAPS.reconciliation_notice().lower()
        assert "not additive" in notice
        assert "reconciliation" in notice

    def test_each_population_names_its_scope(self) -> None:
        for p in MEASURED_GAPS.populations:
            assert p.scope.strip()
            assert p.evidence.strip()

    def test_the_fbl1n_population_is_scoped_to_that_dataset(self) -> None:
        """2,241 is an FBL1N_1885 measurement, not an archive-wide one."""
        fetch_refused = next(
            p for p in MEASURED_GAPS.populations
            if p.population is GapPopulation.FETCH_REFUSED_BY_ARCHIVE
        )
        assert "FBL1N_1885" in fetch_refused.scope

    def test_a_population_cannot_be_declared_twice(self) -> None:
        dup = PopulationCount(
            population=GapPopulation.STALE_FLAG, count=1,
            counting_unit="rows", scope="s", evidence="e",
        )
        with pytest.raises(ValueError, match="declared twice"):
            AttachmentGapReport((dup, dup))


class TestPopulationCountRefusesUnevidencedClaims:
    def test_a_count_requires_a_counting_unit(self) -> None:
        with pytest.raises(ValueError, match="counting_unit is required"):
            PopulationCount(
                population=GapPopulation.STALE_FLAG, count=5,
                counting_unit="  ", scope="s", evidence="e",
            )

    def test_a_count_requires_evidence(self) -> None:
        with pytest.raises(ValueError, match="evidence is required"):
            PopulationCount(
                population=GapPopulation.STALE_FLAG, count=5,
                counting_unit="rows", scope="s", evidence="",
            )

    def test_a_negative_count_is_refused(self) -> None:
        with pytest.raises(ValueError, match="cannot be negative"):
            PopulationCount(
                population=GapPopulation.STALE_FLAG, count=-1,
                counting_unit="rows", scope="s", evidence="e",
            )
