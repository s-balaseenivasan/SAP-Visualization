"""A dataset must be CLASSIFIED before it can be executed or labelled.

The defect these pin, measured 2026-12-06 on the running application:
`_Prepared.synthetic` defaulted to `True` and `_prepare` carried an
`entry.t_code != "FBL1N"` exemption, so selecting the REAL `FBL1N@6400`
- 1,392,252 archived SAP records - silently served the development
fixture behind a banner, and an empty result read as *"the archive holds
nothing for this selection"* rather than *"this dataset cannot be
executed yet"*. Those are different facts about the archive and the user
could not tell them apart.
"""
from __future__ import annotations

import dataclasses

import pytest

from app.contract.catalogue import CATALOGUE
from app.datasets.execution_class import (
    BLOCKED_REASONS,
    SYNTHETIC_DATASETS,
    ExecutionClass,
    blocked_reason,
    classify,
    is_synthetic,
)
from app.datasets.real_fi_report import EXECUTABLE_REAL_DATASETS


class TestClassificationIsExplicitAndTotal:
    def test_an_unknown_dataset_is_unclassified_not_synthetic(self) -> None:
        """The core inversion. Previously an unrecognised dataset became
        SYNTHETIC by omission; now it is UNCLASSIFIED and refused."""
        assert classify("A_DATASET_NOBODY_DECLARED") is ExecutionClass.UNCLASSIFIED
        assert is_synthetic("A_DATASET_NOBODY_DECLARED") is False

    def test_unclassified_says_it_is_a_configuration_gap(self) -> None:
        """Distinct wording from a BLOCKED dataset on purpose: one is a
        known limitation of the archive, the other is a gap in our
        configuration, and conflating them hides the gap."""
        msg = blocked_reason("A_DATASET_NOBODY_DECLARED")
        assert "no execution classification" in msg
        assert "configuration gap" in msg
        assert "not a property of the archived data" in msg

    def test_only_a_declared_dataset_is_synthetic(self) -> None:
        for dataset_id in ("FBL1N_6400", "FBL1N_1885", "FBL3N_1885", "NOPE"):
            assert is_synthetic(dataset_id) is False, dataset_id
        assert is_synthetic("FBL1N_6400_SYNTHETIC") is True

    def test_explicit_synthetic_classification(self) -> None:
        assert classify("FBL1N_6400_SYNTHETIC") is ExecutionClass.SYNTHETIC_FIXTURE

    def test_every_catalogued_dataset_is_classified(self) -> None:
        """UNCLASSIFIED is a fail-closed backstop, not a resting state.
        Anything a user can select must have been decided about."""
        unclassified = sorted(
            key
            for key, entry in CATALOGUE.items()
            if classify(entry.dataset_id) is ExecutionClass.UNCLASSIFIED
        )
        assert unclassified == [], unclassified

    def test_execution_classes_are_disjoint(self) -> None:
        """An id in two sets would make `classify` order-dependent.

        ⚠ THIS CHECKED THREE OF SIX SETS AND MISSED A REAL OVERLAP.
        `classify` consults FIVE allow-lists plus `BLOCKED_REASONS`, and
        this test compared only `EXECUTABLE_REAL_DATASETS`,
        `SYNTHETIC_DATASETS` and `BLOCKED_REASONS` - so it could not see
        that `ME2N_6400` sits in BOTH `BLOCKED_REASONS` and
        `EXECUTABLE_PURCHASING_DATASETS` (found 2026-12-08 while wiring
        COOIS). `classify` returns REAL_APPROVED for it only because the
        purchasing branch runs before the blocked branch: correct today,
        and dependent on statement order, which is exactly what this test
        exists to forbid. Every set `classify` reads is now compared.
        """
        import itertools

        from app.datasets.logistics_sources import (
            EXECUTABLE_LOGISTICS_DATASETS,
        )
        from app.datasets.production_order_sources import (
            EXECUTABLE_PRODUCTION_ORDER_DATASETS,
        )
        from app.datasets.purchasing_sources import (
            EXECUTABLE_PURCHASING_DATASETS,
        )

        sets = {
            "real": set(EXECUTABLE_REAL_DATASETS),
            "synthetic": set(SYNTHETIC_DATASETS),
            "blocked": set(BLOCKED_REASONS),
            "logistics": set(EXECUTABLE_LOGISTICS_DATASETS),
            "purchasing": set(EXECUTABLE_PURCHASING_DATASETS),
            "production_order": set(EXECUTABLE_PRODUCTION_ORDER_DATASETS),
        }
        overlaps = {
            f"{a} & {b}": sorted(sets[a] & sets[b])
            for a, b in itertools.combinations(sorted(sets), 2)
            if sets[a] & sets[b]
        }
        # ⚠ THIS ASSERTED A NAMED EXCEPTION UNTIL 2026-12-08.
        # `{"blocked & purchasing": ["ME2N_6400"]}` was the measured
        # state: ME2N_6400 was approved 2026-12-07 and its stale
        # `BLOCKED_REASONS` entry was never removed. The owner instructed
        # its removal, so the exception is gone and the invariant is now
        # absolute. Kept as a comment, not deleted, because the exception
        # is the only record that `classify` was once order-dependent
        # here - and because a future overlap must be fixed, never
        # re-admitted to this assertion.
        assert overlaps == {}, overlaps


class TestABlockedDatasetsRefusalIsActionable:
    """What this class used to assert, and why it changed.

    It pinned `FBL1N_6400` as `BLOCKED` with a refusal naming Q20,
    "LABELS ONLY", "six columns", "1,392,252" and the Archive browser.
    Every one of those assertions was correct for the behaviour that
    existed, and the *reason text* was good - it named the cause, said
    the data was intact, and pointed somewhere that worked.

    What was wrong was the block itself, not the message: Q20 makes 6
    specific columns unresolvable, and **0 of the 13 report concepts
    bind to any of them** (measured 2026-12-06). So the refusal was
    wider than its own evidence and 1,392,252 reconciled records were
    withheld over columns nobody had asked to see. `FBL1N_6400` is now
    `REAL_APPROVED` - pinned by
    `TestFBL1N6400IsExecutableWithoutResolvingTheQ20COLUMNS` below.

    This class is KEPT, not deleted, because the property it guards is
    still required of every blocked dataset. It is re-pointed at
    `KE5Z_6400`, which is genuinely blocked (no approved source
    mapping). Deleting it would have removed the only check that a
    refusal is actionable.
    """

    # Re-pointed again 2026-12-10. KE5Z_6400 was published and is now
    # REAL_APPROVED, and BLOCKED_REASONS is EMPTY - no dataset is blocked
    # today - so these tests use a stand-in entry to keep the mechanism
    # proven. The "Archive browser" the old message pointed at was removed
    # on 2026-12-09, so that assertion went with it.
    STAND_IN = "ZZTEST_0000"

    def test_a_listed_dataset_is_blocked_with_its_own_reason(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reason = f"{self.STAND_IN} has no approved source mapping yet."
        monkeypatch.setitem(BLOCKED_REASONS, self.STAND_IN, reason)
        assert classify(self.STAND_IN) is ExecutionClass.BLOCKED
        assert is_synthetic(self.STAND_IN) is False
        assert blocked_reason(self.STAND_IN) == reason

    def test_an_unclassified_dataset_names_the_cause(self) -> None:
        """A refusal a user cannot act on is indistinguishable from a
        fault, so even the fallback message names the cause."""
        assert classify(self.STAND_IN) is ExecutionClass.UNCLASSIFIED
        msg = blocked_reason(self.STAND_IN)
        assert "no execution classification" in msg
        assert "configuration gap" in msg

    def test_every_blocked_reason_fits_the_detail_cap(self) -> None:
        """`problem.py` truncates details at 500 characters."""
        assert all(len(reason) <= 500 for reason in BLOCKED_REASONS.values())

    def test_ke5z_6400_is_published_and_executes(self) -> None:
        assert classify("KE5Z_6400") is ExecutionClass.REAL_APPROVED
        assert "KE5Z_6400" not in BLOCKED_REASONS

    def test_fbl1n_6400_is_no_longer_refused(self) -> None:
        """The specific regression this change makes. Mutation check: put
        `FBL1N_6400` back in `BLOCKED_REASONS` and this fails."""
        assert classify("FBL1N_6400") is not ExecutionClass.BLOCKED
        assert "FBL1N_6400" not in BLOCKED_REASONS


class TestCompany1885IsUnaffected:
    def test_fbl1n_1885_is_real_approved(self) -> None:
        assert classify("FBL1N_1885") is ExecutionClass.REAL_APPROVED

    def test_fbl1n_1885_is_not_blocked_and_not_synthetic(self) -> None:
        assert "FBL1N_1885" not in BLOCKED_REASONS
        assert is_synthetic("FBL1N_1885") is False

    @pytest.mark.parametrize(
        "dataset_id", ["FBL1N_1885", "FBL3N_1885", "FBL5N_1885"]
    )
    def test_every_published_real_dataset_still_executes(
        self, dataset_id: str
    ) -> None:
        assert classify(dataset_id) is ExecutionClass.REAL_APPROVED


class TestTheSyntheticFlagCannotBeDefaulted:
    def test_prepared_requires_synthetic_to_be_stated(self) -> None:
        """Structural, not advisory: constructing a `_Prepared` without
        saying which it is must be a TypeError. A default - in either
        direction - is how the original defect happened.
        """
        from app.api.v1 import retrieval_routes as rr

        field = next(
            f
            for f in dataclasses.fields(rr._Prepared)
            if f.name == "synthetic"
        )
        assert field.default is dataclasses.MISSING, (
            "`synthetic` has a default again. It defaulted to True once, "
            "and a dataset became a development fixture by omission."
        )
        assert field.default_factory is dataclasses.MISSING


class TestEveryReasonSurvivesTheWire:
    def test_no_reason_exceeds_the_problem_detail_cap(self) -> None:
        """`problem.py` TRUNCATES at `MAX_DETAIL_CHARS` rather than
        wrapping. Measured: the first Q20 draft was 569 characters and
        the user was served a sentence cut off mid-word at "because its
        ex". The cap was not raised to fit the message - the message was
        written to fit the cap, so this guards the message, not the cap.
        """
        from app.errors.problem import MAX_DETAIL_CHARS

        too_long = {
            d: len(r)
            for d, r in BLOCKED_REASONS.items()
            if len(r) > MAX_DETAIL_CHARS
        }
        assert too_long == {}, (
            f"truncated on the wire (cap {MAX_DETAIL_CHARS}): {too_long}"
        )

    def test_the_unclassified_message_also_fits(self) -> None:
        from app.errors.problem import MAX_DETAIL_CHARS

        assert len(blocked_reason("SOME_UNKNOWN_DATASET")) <= MAX_DETAIL_CHARS


class TestExecutableMeansItCanActuallyExecute:
    """Being listed as executable is not the same as being able to run.

    Measured 2026-12-06: `FBL1N_1885` sat in `EXECUTABLE_REAL_DATASETS`
    with **zero** column mappings - 0 of 13 concepts resolved, so every
    execution raised `NOT_MAPPED_FOR_DATASET`. It was marked executable
    without the mappings that let it execute, and nothing noticed
    because no test drove the dataset through the resolver.
    """

    def test_every_executable_dataset_resolves_every_report_column(
        self,
    ) -> None:
        from app.columns.resolution import ResolutionError
        from app.datasets.real_fi_report import (
            REAL_FI_REPORT_COLUMNS,
            real_fi_resolver,
        )

        resolver = real_fi_resolver()
        broken: dict[str, list[int]] = {}
        for dataset_id in sorted(EXECUTABLE_REAL_DATASETS):
            missing = []
            for cid in REAL_FI_REPORT_COLUMNS:
                try:
                    resolver.resolve(
                        business_column_id=cid, dataset_id=dataset_id
                    )
                except ResolutionError:
                    missing.append(cid)
            if missing:
                broken[dataset_id] = missing
        assert broken == {}, (
            f"listed executable but cannot resolve its columns: {broken}"
        )

    def test_fbl1n_1885_document_number_is_belnr_not_cdis_belnr(self) -> None:
        """`BELNR` matched TWO header positions in the 182-column
        extract. Profiled over all 11,688 rows before choosing:
        position 3 (`Document Number (BELNR)`) is populated in every
        row; position 136 (`Inv. Customer-Disp. (CDIS_BELNR)`) is empty
        in every row and agrees with it 0 times. Taking the first
        substring match without profiling would have bound the document
        number to an entirely empty column.
        """
        from app.datasets.real_fi_report import (
            _FBL1N_1885_POSITION,
            ACCOUNTING_DOCUMENT_NUMBER,
        )

        assert _FBL1N_1885_POSITION[ACCOUNTING_DOCUMENT_NUMBER] == 3
        assert _FBL1N_1885_POSITION[ACCOUNTING_DOCUMENT_NUMBER] != 136

    def test_fbl1n_1885_positions_were_not_copied_from_6400(self) -> None:
        """R-67: positional transfer is licensed only for a byte-exact
        layout, and FBL1N 6400 vs 1885 agree at 1 of 177. The two
        extracts are 177 and 182 columns wide."""
        from app.datasets.real_fi_report import (
            _FBL1N_1885_POSITION,
            _SOURCE,
        )

        # Not equal to the FBL3N or FBL5N position sets either.
        fbl3n_positions = {cid: v[0] for cid, v in _SOURCE.items()}
        fbl5n_positions = {cid: v[1] for cid, v in _SOURCE.items()}
        measured = dict(_FBL1N_1885_POSITION)
        assert measured != fbl3n_positions
        assert measured != fbl5n_positions


class TestNoFixtureBorrowsTheRealDatasetsIdentity:
    """Requirement 4 in its STRUCTURAL form.

    *"Never silently convert an unavailable or unverified dataset into a
    synthetic dataset."* A shared **dataset id** IS that conversion, and
    it is the form the defect actually took: three separate constants
    published synthetic fixture rows under `FBL1N_6400`, the real
    1,392,252-record dataset's id.

    Measured 2026-12-06 in `sap_provision_test` before the fix:

        dataset_id   business_table                            is_synthetic
        FBL1N_6400   sap_synthetic.fbl1n_line_item_synthetic   True

    The archive's own registry asserting that the real dataset IS the
    fixture - so a request for FBL1N@6400 resolved to 100 fabricated
    rows and the banner read *"synthetic development data"*. Production
    `historical_data` was never affected (verified: it records
    `financial_accounting.line_item`, `is_synthetic=false`).

    Each of the three had a giveaway: a sibling constant already named
    the synthetic id correctly (`DEMO_SYNTHETIC_COMPLETENESS_ID`,
    `completeness_for("FBL1N_6400_SYNTHETIC")`), so every file held both
    answers at once.
    """

    def test_the_demonstration_script_publishes_under_the_synthetic_id(
        self,
    ) -> None:
        from app.columns.registry_seed import SYNTHETIC_DATASET_ID
        from app.synthetic.demonstrate import DEMO_DATASET_ID

        assert DEMO_DATASET_ID == SYNTHETIC_DATASET_ID
        assert DEMO_DATASET_ID != "FBL1N_6400"

    def test_the_shared_test_fixture_publishes_under_the_synthetic_id(
        self,
    ) -> None:
        from app.columns.registry_seed import SYNTHETIC_DATASET_ID
        from tests.integration.published_fixture import FIXTURE_DATASET_ID

        assert FIXTURE_DATASET_ID == SYNTHETIC_DATASET_ID
        assert FIXTURE_DATASET_ID != "FBL1N_6400"

    def test_the_real_and_synthetic_ids_are_different_strings(self) -> None:
        """The whole guarantee rests on this, so state it outright."""
        from app.columns.registry_seed import SYNTHETIC_DATASET_ID

        assert SYNTHETIC_DATASET_ID != "FBL1N_6400"
        assert is_synthetic(SYNTHETIC_DATASET_ID)
        assert not is_synthetic("FBL1N_6400")

    def test_every_catalogue_entry_classified_synthetic_uses_that_id(
        self,
    ) -> None:
        """A catalogue entry may not be SYNTHETIC_FIXTURE while naming a
        dataset id that is not in `SYNTHETIC_DATASETS` - that is exactly
        how a fixture acquires a real dataset's identity."""
        for key, entry in CATALOGUE.items():
            if classify(entry.dataset_id) is ExecutionClass.SYNTHETIC_FIXTURE:
                assert entry.dataset_id in SYNTHETIC_DATASETS, key

    def test_no_real_executable_dataset_is_classified_synthetic(self) -> None:
        """The converse direction, so the pair cannot drift."""
        for dataset_id in EXECUTABLE_REAL_DATASETS:
            assert not is_synthetic(dataset_id), dataset_id
            assert classify(dataset_id) is ExecutionClass.REAL_APPROVED


class TestTheFixtureResetIsScopedToTheDatasetNotOneVersionId:
    """A reset that names the row it expects cannot clear the row it did
    not expect - and the row it did not expect is the whole hazard.

    Measured 2026-12-06: `reset_published_fixture` deleted only
    `FIXTURE_VERSION_ID`, so after a `provision_demonstration.py` run
    published `dsv-DEMO…` for the same dataset, every module's reset was
    a NO-OP. `ensure_published_fixture_version` then took its
    early-return path and two module fixtures shared a version whose row
    count neither controlled.

    `test_retrieval_api_db.py` passed **69** alone,
    `test_keyset_pagination_totality.py` **13** alone, and the two
    together failed **6** - with WHICH six moving between runs. Both
    orders now pass **82**.
    """

    def test_the_delete_is_keyed_on_the_dataset(self) -> None:
        import inspect

        from tests.integration import published_fixture

        src = inspect.getsource(published_fixture.reset_published_fixture)
        # The DELETE must select by dataset, not by a single version id.
        assert "WHERE dataset_id = %s" in src
        assert "FIXTURE_DATASET_ID" in src
        # A reset narrowed back to one version id is the defect.
        assert "dataset_version WHERE dataset_version_id = %s" not in src


class TestFBL1N6400IsExecutableWithoutResolvingTheQ20COLUMNS:
    """FBL1N_6400 was BLOCKED over Q20; the block was wider than its reason.

    Q20 makes **6 specific columns** unresolvable in a `LABEL_ONLY`
    extract. It does not make the dataset unreadable. These tests pin
    both halves: the report executes, AND the 6 ambiguous columns stay
    unexposed with Q20 still open.

    Measured 2026-12-06 from `FBL1N_6400`'s own 177-column header:
    duplicated labels are `User Name` (24/37), `Vendor` (28/84) and
    `Cleared/open items symbol` (29/100); 0 of the 13 report concepts
    fall in any duplicate group.
    """

    def test_fbl1n_6400_is_real_approved_not_blocked(self) -> None:
        assert classify("FBL1N_6400") is ExecutionClass.REAL_APPROVED

    def test_it_is_no_longer_listed_as_blocked(self) -> None:
        from app.datasets.execution_class import BLOCKED_REASONS

        assert "FBL1N_6400" not in BLOCKED_REASONS

    def test_all_thirteen_report_concepts_resolve_for_6400(self) -> None:
        from app.datasets.real_fi_report import (
            REAL_FI_REPORT_COLUMNS,
            real_fi_resolver,
        )

        resolver = real_fi_resolver()
        approved = resolver.approved_columns_for("FBL1N_6400")
        assert len(approved) == len(REAL_FI_REPORT_COLUMNS) == 13
        assert resolver.blocked_columns_for("FBL1N_6400") == ()

    def test_no_report_concept_binds_to_a_q20_ambiguous_position(self) -> None:
        """The control that makes the unblocking legitimate.

        If a report concept ever bound to one of the 6 duplicated
        positions, the report WOULD be guessing which field it holds -
        exactly what the original block existed to prevent.
        """
        from app.datasets.real_fi_report import (
            _FBL1N_6400_POSITION,
            FBL1N_6400_UNRESOLVED_POSITIONS,
        )

        bound = set(_FBL1N_6400_POSITION.values())
        ambiguous = set(FBL1N_6400_UNRESOLVED_POSITIONS)
        assert bound & ambiguous == set(), (
            f"report concepts bound to Q20-ambiguous positions: "
            f"{sorted(bound & ambiguous)}"
        )

    def test_the_six_unresolved_positions_are_declared_explicitly(self) -> None:
        """Three labels, two positions each - stated, not implied."""
        from app.datasets.real_fi_report import FBL1N_6400_UNRESOLVED_POSITIONS

        assert len(FBL1N_6400_UNRESOLVED_POSITIONS) == 6
        by_label: dict[str, list[int]] = {}
        for pos, label in FBL1N_6400_UNRESOLVED_POSITIONS.items():
            by_label.setdefault(label, []).append(pos)
        assert {k: sorted(v) for k, v in by_label.items()} == {
            "User Name": [24, 37],
            "Vendor": [28, 84],
            "Cleared/open items symbol": [29, 100],
        }

    def test_positions_were_not_copied_from_the_1885_extract(self) -> None:
        """R-67: the two extracts agree at 1 of 177, so a copied position
        table would be wrong for 12 of 13 columns."""
        from app.datasets.real_fi_report import (
            _FBL1N_1885_POSITION,
            _FBL1N_6400_POSITION,
        )

        measured_6400 = dict(_FBL1N_6400_POSITION)
        assert measured_6400 != dict(_FBL1N_1885_POSITION)
        agreeing = sum(
            1
            for cid, pos in measured_6400.items()
            if _FBL1N_1885_POSITION.get(cid) == pos
        )
        assert agreeing <= 1, (
            f"{agreeing} positions agree with FBL1N_1885 - suspiciously "
            "many for two layouts that agree at 1 of 177"
        )

    def test_6400_records_no_sap_field_name_because_its_header_has_none(
        self,
    ) -> None:
        """`LABEL_ONLY` means no technical name is available. Recording one
        would assert provenance the delivered file does not supply."""
        from app.datasets.real_fi_report import _mappings

        for m in _mappings():
            if m.dataset_id == "FBL1N_6400":
                assert m.sap_field_name is None, (
                    f"{m.physical_column} claims SAP field "
                    f"{m.sap_field_name!r} from a LABEL_ONLY extract"
                )
