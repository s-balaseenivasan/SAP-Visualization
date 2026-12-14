"""Extraction-tool provenance (owner decision §2).

Two rules pull in opposite directions and both are tested:

* a provenance claim must never exceed its evidence, and
* unknown provenance must never block an import.

The second is as important as the first. Unknown is the NORMAL case for
this archive, so a module that treated it as a blocker would halt every
dataset - which is why §2 says so explicitly.
"""
from __future__ import annotations

import pytest

from app.inventory.tool_provenance import (
    MEASURED_COPIES,
    UNKNOWN,
    Confidence,
    ParserCapability,
    ProvenanceRecord,
    ToolCopy,
    capability_evidence,
    copies_with,
    copies_without,
    unknown_provenance,
)


class TestConfidenceCannotExceedEvidence:
    """The failure mode §2 warns about: a confident record written by
    someone who had only capability evidence."""

    def test_verified_without_execution_evidence_is_refused(self) -> None:
        with pytest.raises(ValueError, match="requires execution_evidence"):
            ProvenanceRecord(
                parser_version="SAP-ECC-Integration@parser147",
                confidence=Confidence.VERIFIED,
            )

    def test_the_refusal_explains_the_could_did_distinction(self) -> None:
        with pytest.raises(ValueError, match="COULD have"):
            ProvenanceRecord(confidence=Confidence.VERIFIED)

    def test_verified_is_allowed_with_execution_evidence(self) -> None:
        rec = ProvenanceRecord(
            parser_version="x@parser147",
            execution_evidence=(
                "run log 2021-09-14 records the build that produced "
                "job120_ZFI111"
            ),
            confidence=Confidence.VERIFIED,
        )
        assert rec.confidence is Confidence.VERIFIED
        assert rec.tool_version_known

    @pytest.mark.parametrize("blank", [UNKNOWN, ""])
    def test_a_blank_execution_evidence_does_not_count(
        self, blank: str
    ) -> None:
        with pytest.raises(ValueError):
            ProvenanceRecord(
                execution_evidence=blank, confidence=Confidence.VERIFIED
            )


class TestEverythingDefaultsToUnknown:
    """§2: "Use UNKNOWN when the actual executed version cannot be
    established." Defaulting to a plausible value is how a guess becomes
    a cited fact."""

    def test_a_bare_record_claims_nothing(self) -> None:
        rec = ProvenanceRecord()
        assert rec.version_identifier == UNKNOWN
        assert rec.script_identity == UNKNOWN
        assert rec.extraction_run == UNKNOWN
        assert rec.parser_version == UNKNOWN
        assert rec.execution_evidence == UNKNOWN
        assert rec.evidence_reference == UNKNOWN
        assert rec.confidence is Confidence.UNKNOWN
        assert rec.script_checksum is None
        assert not rec.tool_version_known

    def test_all_ten_required_fields_are_present(self) -> None:
        """§2 enumerates ten. A missing one would be invisible in a row
        that still looked complete."""
        row = ProvenanceRecord().to_row()
        for key in (
            "tool_family", "version_identifier", "script_identity",
            "script_checksum", "extraction_run", "parser_version",
            "execution_evidence", "parser_capabilities", "confidence",
            "evidence_reference",
        ):
            assert key in row, key

    def test_the_honest_default_helper_is_family_only(self) -> None:
        rec = unknown_provenance(extraction_run="KE5Z_6400_20090701_20190331")
        assert rec.confidence is Confidence.FAMILY_ONLY
        assert rec.parser_version == UNKNOWN
        assert rec.execution_evidence == UNKNOWN
        assert "not recorded anywhere" in " ".join(rec.notes)


class TestUnknownProvenanceDoesNotBlockImport:
    """§2: "Do not make an unknown extraction-tool version a global
    import blocker if the delivered file itself can be independently
    verified.\""""

    def test_an_unknown_record_does_not_block(self) -> None:
        assert unknown_provenance().blocks_import() is False

    def test_even_a_wholly_empty_record_does_not_block(self) -> None:
        assert ProvenanceRecord().blocks_import() is False

    def test_the_gating_reason_names_what_does_gate(self) -> None:
        """So the asymmetry reads as a decision, not an oversight."""
        why = ProvenanceRecord().gating_reason()
        assert "header" in why
        assert "reconciliation" in why
        assert "not gating" in why


class TestCapabilityEvidenceIsCappedAtSupported:
    """The KE5Z case, which is the reason this cap exists."""

    def _fixed(self) -> ToolCopy:
        return copies_with(ParserCapability.TAB_OVERFLOW_REJOIN)[0]

    def test_the_ke5z_observation_is_supported_not_verified(self) -> None:
        rec = capability_evidence(
            extraction_run="KE5Z_6400_20090701_20190331",
            observed=(
                "88 rows differ between deliverables/ and "
                "deliverables_corrected/, 0 field-count differences"
            ),
            consistent_with=self._fixed(),
            inconsistent_with=copies_without(
                ParserCapability.TAB_OVERFLOW_REJOIN
            ),
            evidence_reference="docs/reports/phase-b-source-inventory-2026-12-05.md",
        )
        assert rec.confidence is Confidence.SUPPORTED
        assert rec.parser_version == UNKNOWN
        assert rec.execution_evidence == UNKNOWN

    def test_it_says_capability_only(self) -> None:
        rec = capability_evidence(
            extraction_run="r", observed="o", consistent_with=self._fixed()
        )
        joined = " ".join(rec.notes)
        assert "CAPABILITY evidence only" in joined
        assert "executed version remains UNKNOWN" in joined

    def test_it_records_which_copies_are_inconsistent(self) -> None:
        rec = capability_evidence(
            extraction_run="r", observed="o",
            consistent_with=self._fixed(),
            inconsistent_with=copies_without(
                ParserCapability.TAB_OVERFLOW_REJOIN
            ),
        )
        joined = " ".join(rec.notes)
        assert "SAP-ECC-Integration-4" in joined

    def test_capability_evidence_still_does_not_block(self) -> None:
        rec = capability_evidence(
            extraction_run="r", observed="o", consistent_with=self._fixed()
        )
        assert rec.blocks_import() is False


class TestTheMeasuredCopies:
    """Facts about CODE, which is the only thing the workspace proves."""

    def test_exactly_one_copy_has_the_tab_rejoin(self) -> None:
        """The measurement that explains the KE5Z 88 rows."""
        having = copies_with(ParserCapability.TAB_OVERFLOW_REJOIN)
        assert len(having) == 1
        assert having[0].directory == "SAP-ECC-Integration"

    def test_the_unfixed_copy_lacks_both_protections(self) -> None:
        """`-4`'s 104-line parser has neither the rejoin nor short-row
        padding - the direct predecessor shape."""
        four = next(
            c for c in MEASURED_COPIES
            if c.directory == "SAP-ECC-Integration-4"
        )
        assert four.parser_lines == 104
        assert ParserCapability.TAB_OVERFLOW_REJOIN not in four.capabilities
        assert ParserCapability.SHORT_ROW_PADDING not in four.capabilities

    def test_the_extractor_only_copy_has_no_parser_recorded(self) -> None:
        """`-3` holds the per-T-Code extractors and no `export_parser.py`,
        so claiming a parser shape for it would be fabrication."""
        three = next(
            c for c in MEASURED_COPIES
            if c.directory == "SAP-ECC-Integration-3"
        )
        assert three.parser_lines is None
        assert three.version_identifier == UNKNOWN
        assert "ONLY copy holding the per-T-Code" in three.note

    def test_all_four_copies_are_recorded(self) -> None:
        assert len(MEASURED_COPIES) == 4
        assert len({c.directory for c in MEASURED_COPIES}) == 4

    def test_the_three_parsers_have_distinct_checksums(self) -> None:
        """Measured: all three differ. Identical checksums would mean the
        copies were the same version and the KE5Z causal chain collapses."""
        prefixes = [
            c.parser_sha256_prefix for c in MEASURED_COPIES
            if c.parser_sha256_prefix
        ]
        assert len(prefixes) == 3
        assert len(set(prefixes)) == 3

    def test_a_version_identifier_is_not_called_a_version(self) -> None:
        """No copy carries a version string, tag or build number, so the
        identifier is derived shape and must not be mistaken for one."""
        copy = next(c for c in MEASURED_COPIES if c.parser_lines == 147)
        assert copy.version_identifier == "SAP-ECC-Integration@parser147"
        assert "parser" in copy.version_identifier
