"""Completeness metadata must not be able to overstate a dataset.

Owner instruction section 8: maintain independent status dimensions, and
section 6: never merge transaction completeness with attachment
completeness, nor claim full completeness for all delivered datasets.

These tests exist because the failure mode here is silent. A single
`is_complete` boolean would have to call FBL1N_1885 "incomplete" (it has an
attachment gap) and ZQM36_6400 "incomplete" (2 orders of 239,954), which is
true, useless, and would hide that one has verified transaction data and
the other has 239,952 retrievable orders.
"""
from __future__ import annotations

import pytest

from app.datasets.completeness import (
    CompletenessState,
    DatasetCompleteness,
    DimensionStatus,
)
from app.datasets.registry import MEASURED, get


class TestDimensionStatusRefusesUnevidencedClaims:
    def test_evidence_is_required(self):
        with pytest.raises(ValueError, match="requires evidence"):
            DimensionStatus(CompletenessState.VERIFIED_COMPLETE, "")

    def test_whitespace_is_not_evidence(self):
        with pytest.raises(ValueError, match="requires evidence"):
            DimensionStatus(CompletenessState.VERIFIED_COMPLETE, "   ")

    def test_a_shortfall_needs_its_population(self):
        """`2 affected` is uninterpretable without `of how many`."""
        with pytest.raises(ValueError, match="given together"):
            DimensionStatus(
                CompletenessState.KNOWN_MISSING_RECORDS, "x", affected_count=2
            )

    def test_a_population_without_a_shortfall_is_refused(self):
        with pytest.raises(ValueError, match="given together"):
            DimensionStatus(
                CompletenessState.PARTIAL, "x", population_count=100
            )

    def test_shortfall_cannot_exceed_population(self):
        with pytest.raises(ValueError, match="cannot exceed"):
            DimensionStatus(
                CompletenessState.PARTIAL, "x",
                affected_count=5, population_count=4,
            )

    def test_negative_counts_are_refused(self):
        with pytest.raises(ValueError, match="must not be negative"):
            DimensionStatus(
                CompletenessState.PARTIAL, "x",
                affected_count=-1, population_count=10,
            )

    def test_share_is_computed_not_stated(self):
        d = DimensionStatus(
            CompletenessState.PARTIAL, "x",
            affected_count=2_239, population_count=12_287,
        )
        assert d.affected_share == pytest.approx(0.18223, abs=1e-5)
        assert "2,239 of 12,287" in d.describe()
        assert "18.2%" in d.describe()

    def test_share_is_none_when_not_quantified(self):
        d = DimensionStatus(CompletenessState.UNVERIFIED, "not measured")
        assert d.affected_share is None

    def test_zero_population_does_not_divide_by_zero(self):
        d = DimensionStatus(
            CompletenessState.PARTIAL, "x",
            affected_count=0, population_count=0,
        )
        assert d.affected_share is None


class TestDefaultsArePessimistic:
    def test_every_dimension_defaults_to_unverified(self):
        """Absence of evidence must never read as completeness."""
        d = DatasetCompleteness(
            dataset_id="X_1", t_code="X", company_code="1"
        )
        for name, s in d.dimensions():
            assert s.state is CompletenessState.UNVERIFIED, name

    def test_an_unmeasured_dataset_resolves_to_unverified(self):
        d = get("NOT_A_REAL_DATASET_9999")
        for name, s in d.dimensions():
            assert s.state is CompletenessState.UNVERIFIED, name

    def test_lookup_never_raises_for_an_unknown_dataset(self):
        """A KeyError here invites a caller to swallow it and assume fine."""
        assert get("ZZZZ_0000").dataset_id == "ZZZZ_0000"

    def test_there_is_no_single_is_complete_property(self):
        """Section 6: completeness states must stay separate. A combined
        flag is exactly the conclusion that had to be withdrawn."""
        d = get("FBL1N_1885")
        for attr in ("is_complete", "complete", "overall_state"):
            assert not hasattr(d, attr), attr


class TestTransactionAndAttachmentNeverMerge:
    def test_fbl1n_1885_is_complete_for_records_and_partial_for_attachments(self):
        """The dataset that forced this design."""
        d = get("FBL1N_1885")
        assert d.transaction_records.state is CompletenessState.VERIFIED_COMPLETE
        assert d.attachment_availability.state is CompletenessState.PARTIAL
        assert d.attachment_availability.affected_count == 2_239
        assert d.attachment_availability.population_count == 12_287

    def test_the_two_dimensions_are_distinct_fields(self):
        d = get("FBL1N_1885")
        assert d.transaction_records is not d.attachment_availability


class TestMeasuredStatesMatchTheAudit:
    def test_fbl1n_6400_reconciliation_is_verified(self):
        d = get("FBL1N_6400")
        assert d.reconciliation.state is CompletenessState.VERIFIED_COMPLETE
        assert "1,091,062,891.25" in d.reconciliation.evidence

    def test_fbl1n_6400_records_the_q20_vendor_limitation(self):
        d = get("FBL1N_6400")
        assert any("Q20" in x for x in d.archive_limitations)

    def test_zqm36_has_known_missing_records_not_partial(self):
        """`KNOWN_MISSING_RECORDS` carries more information than PARTIAL:
        the absent records are named."""
        d = get("ZQM36_6400")
        assert (d.transaction_records.state
                is CompletenessState.KNOWN_MISSING_RECORDS)
        assert d.transaction_records.affected_count == 2
        assert d.transaction_records.population_count == 239_954
        for order in ("300039682", "300087018"):
            assert order in d.transaction_records.evidence

    def test_zfi111_reconciliation_resolved_with_the_measured_totals(self):
        """D1: re-summed independently against SAP's control total."""
        d = get("ZFI111_6400")
        assert d.reconciliation.state is CompletenessState.VERIFIED_COMPLETE
        assert "11,661,420,136.45" in d.reconciliation.evidence

    def test_zqm36_import_is_verified_but_the_source_has_known_gaps(self):
        dataset = get("ZQM36_6400")
        assert dataset.import_processing.state is CompletenessState.VERIFIED_COMPLETE
        assert "16,185,935" in dataset.import_processing.evidence
        assert dataset.transaction_records.state is CompletenessState.KNOWN_MISSING_RECORDS

    def test_only_the_synthetic_dataset_is_synthetic(self):
        """The synthetic dataset must identify itself in its archive limitations."""
        synthetic = [ds for ds in MEASURED if ds.endswith("_SYNTHETIC")]
        assert synthetic == ["FBL1N_6400_SYNTHETIC"], (
            f"unexpected synthetic dataset(s): {synthetic}"
        )
        for ds in synthetic:
            limitations = " ".join(MEASURED[ds].archive_limitations)
            assert "SYNTHETIC DATA" in limitations, (
                f"{ds} must declare itself synthetic in its own "
                f"archive_limitations, where a user will read it"
            )

    @pytest.mark.parametrize("dataset_id", sorted(MEASURED))
    def test_every_measured_state_carries_evidence(self, dataset_id):
        for name, s in MEASURED[dataset_id].dimensions():
            assert s.evidence.strip(), f"{dataset_id}.{name}"


class TestPublicationGating:
    def test_a_reconciliation_difference_requires_approval(self):
        d = DatasetCompleteness(
            dataset_id="X_1", t_code="X", company_code="1",
            reconciliation=DimensionStatus(
                CompletenessState.RECONCILIATION_DIFFERENCE,
                "2 lines unexplained",
                affected_count=2, population_count=1000,
            ),
        )
        assert d.requires_publication_approval
        assert d.blocking_dimensions == ("reconciliation",)
        assert any("REQUIRES OWNER APPROVAL" in n for n in d.notices())

    def test_known_missing_records_do_not_block_publication(self):
        """An archive limitation is not an application blocker: ZQM36's
        239,952 delivered orders stay retrievable."""
        d = get("ZQM36_6400")
        assert not d.requires_publication_approval
        assert d.blocking_dimensions == ()

    def test_an_attachment_gap_does_not_block_transaction_retrieval(self):
        d = get("FBL1N_1885")
        assert not d.requires_publication_approval


class TestNoticesAreHonest:
    def test_a_shortfall_always_surfaces_in_the_notices(self):
        notices = " ".join(get("FBL1N_1885").notices())
        assert "2,239" in notices
        assert "attachment availability" in notices

    def test_verified_dimensions_do_not_clutter_the_notices(self):
        notices = get("FBL1N_1885").notices()
        assert not any(n.startswith("transaction records") for n in notices)

    def test_unverified_still_produces_a_notice(self):
        """Silence would read as 'fine'."""
        notices = get("FBL1N_6400").notices()
        assert any("import processing" in n for n in notices)

    def test_not_applicable_produces_no_notice(self):
        d = DatasetCompleteness(
            dataset_id="M_1", t_code="M", company_code="1",
            attachment_availability=DimensionStatus(
                CompletenessState.NOT_APPLICABLE, "master extract"
            ),
        )
        assert not any("attachment" in n for n in d.notices())

    def test_archive_limitations_appear_in_the_notices(self):
        notices = " ".join(get("ZQM36_6400").notices())
        assert "Archive limitation" in notices
        assert "300039682" in notices

    def test_a_fully_verified_dataset_has_no_notices(self):
        d = DatasetCompleteness(
            dataset_id="Y_1", t_code="Y", company_code="1",
            **{
                name: DimensionStatus(
                    CompletenessState.VERIFIED_COMPLETE, "measured"
                )
                for name, _ in DatasetCompleteness(
                    dataset_id="t", t_code="t", company_code="t"
                ).dimensions()
            },
        )
        assert d.notices() == ()


class TestD3ArchiveLimitationIsRecordedWithoutFabrication:
    """ZQM36's 2 missing trees: a permanent, quantified source limitation.

    Owner instruction section 5: record the missing-record evidence,
    investigate alternative sources, retain the limitation if none exists,
    and **do not create synthetic replacement production records**.

    Measured 2026-12-05: 0 rows with `OF_EM` = either order and 0 rows with
    their `SERNR_FINAL`+`MAT_FINAL` across 294,630 (2012) and 1,632,464
    (2017) delivered ZQM36 rows. The cause is a hard limit in the source
    transaction (SAP 'Memory low'), retried exhaustively, and the source
    system is decommissioned - so the data was never obtainable.
    """

    def test_the_two_orders_are_named_in_the_evidence(self):
        d = get("ZQM36_6400")
        for order in ("300039682", "300087018"):
            assert order in d.transaction_records.evidence

    def test_the_cause_is_recorded_as_a_source_limit_not_an_extraction_gap(self):
        """Why matters: an extraction gap invites a retry, a source limit
        does not. Conflating them would promise recovery that cannot happen."""
        d = get("ZQM36_6400")
        assert "SOURCE TRANSACTION" in d.transaction_records.evidence.upper()

    def test_the_limitation_forbids_synthetic_replacement(self):
        joined = " ".join(get("ZQM36_6400").archive_limitations)
        assert "No synthetic or reconstructed tree rows may" in joined

    def test_partial_substitutes_are_labelled_partial(self):
        """COOIS/ZMM67/MB51 hold *some* of this data. Presenting any of
        them as equivalent ZQM36 tree data would overstate the archive."""
        joined = " ".join(get("ZQM36_6400").archive_limitations)
        assert "PARTIAL SUBSTITUTES" in joined
        assert "never presented as ZQM36 tree" in joined
        for src in ("COOIS_6400", "ZMM67_6400", "MB51_6400"):
            assert src in joined
        assert "LEVEL-1 ONLY" in joined

    def test_the_shortfall_is_quantified_against_its_population(self):
        d = get("ZQM36_6400")
        assert d.transaction_records.affected_count == 2
        assert d.transaction_records.population_count == 239_954
        share = d.transaction_records.affected_share
        assert share is not None
        assert share < 0.00001

    def test_239952_orders_remain_retrievable(self):
        """An archive limitation must not become an application blocker."""
        d = get("ZQM36_6400")
        assert not d.requires_publication_approval
        assert "retrievable" in d.publication_readiness.evidence
