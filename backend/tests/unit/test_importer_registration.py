"""Wave C1 dataset registration.

Built from datasets measured in this archive, because a registration
model tested only against invented inputs proves nothing about this
delivery. The emphasis is on what registration REFUSES: a record that
reports ready while its layout is unverified is the failure this wave
has to prevent.
"""
from __future__ import annotations

import pytest

from app.importer.registration import (
    BASELINE_REQUIREMENTS,
    UNKNOWN,
    DatasetRegistration,
    DatasetRegistry,
    ExtractionRun,
    ParsingConfig,
    PublicationRequirement,
    ReconciliationRule,
    SourceFile,
    SourceFormat,
    SourceSchema,
    duplicate_paths,
)

RUN1 = "KE5Z_6400_20090701_20190331"
RUN2 = "KE5Z_6400_20190401_20240331"


def _file(path: str, run: str, *, rows: int | None = None,
          sha: str | None = None) -> SourceFile:
    return SourceFile(
        relative_path=path, extraction_run=run,
        source_format=SourceFormat.DELIMITED_TEXT,
        record_count=rows, sha256=sha,
    )


def _complete_fbl1n() -> DatasetRegistration:
    """A registration with every precondition satisfied.

    Uses FBL1N@6400's measured figures. It still is NOT an authorization
    to import - see `test_ready_is_not_an_authorization`.
    """
    return DatasetRegistration(
        dataset_id="FBL1N@6400", t_code="FBL1N", company_code="6400",
        extraction_runs=(ExtractionRun("FBL1N_6400_20090701_20240331"),),
        source_manifest=(
            _file("FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv",
                  "FBL1N_6400_20090701_20240331",
                  rows=1_392_252, sha="a" * 64),
        ),
        source_schema=SourceSchema(
            schema_id="fbl1n_6400_v1", schema_version="1",
            column_count=2, headers=("Document Number", "Amount in LC"),
            business_column_ids=(None, None),
            layout_fingerprint="sha256:deadbeef",
        ),
        mapping_version="fbl1n_6400_mapping_v1",
        parsing_config=ParsingConfig(
            delimiter=",", date_formats=("%d.%m.%Y",),
        ),
        reconciliation_rules=(
            ReconciliationRule(
                rule_id="fbl1n_dmshb_total",
                description="sum of amount in local currency",
                expected="-1091062891.25", currency_code="INR",
            ),
        ),
    )


class TestRegistrationHoldsNoMappingSystem:
    """C1: "Use the existing Global Business Column Registry. Do not
    create another independent mapping system."

    A duplicated mapping drifts, and a drifted copy is how a report shows
    the wrong column.
    """

    def test_the_schema_stores_registry_references_not_names(self) -> None:
        schema = SourceSchema(
            schema_id="s", schema_version="1", column_count=1,
            headers=("Vendor",), business_column_ids=(42,),
        )
        assert schema.business_column_ids == (42,)

    def test_no_canonical_name_field_exists_anywhere(self) -> None:
        """Asserted structurally: a `canonical_name` here would be a
        second source of truth for a name the registry owns."""
        for cls in (SourceSchema, DatasetRegistration, SourceFile):
            fields = set(getattr(cls, "__dataclass_fields__", {}))
            assert "canonical_name" not in fields, cls.__name__
            assert "display_label" not in fields, cls.__name__

    def test_a_mapping_version_is_an_identity_not_a_mapping(self) -> None:
        reg = _complete_fbl1n()
        assert isinstance(reg.mapping_version, str)
        assert "mapping_v1" in reg.mapping_version


class TestExtractionRunsAreNeverRanked:
    """The measured KE5Z case: two runs split one fiscal year at the
    31.03.2019 boundary and BOTH are required. Run 2's half is 6,328,349
    rows."""

    def _two_run_ke5z(self) -> DatasetRegistration:
        return DatasetRegistration(
            dataset_id="KE5Z@6400", t_code="KE5Z", company_code="6400",
            extraction_runs=(
                ExtractionRun(RUN1, "2009-07", "2019-03"),
                ExtractionRun(RUN2, "2019-04", "2024-03"),
            ),
            source_manifest=(
                _file(f"KE5Z_6400/{RUN1}/deliverables_corrected/csv/"
                      "KE5Z_final_FY2019.csv", RUN1, rows=5_972_236),
                _file(f"KE5Z_6400/{RUN2}/deliverables/csv/"
                      "KE5Z_final_FY2019.csv", RUN2, rows=6_328_349),
            ),
        )

    def test_both_halves_of_the_split_year_are_registered(self) -> None:
        reg = self._two_run_ke5z()
        assert len(reg.extraction_runs) == 2
        assert len(reg.source_manifest) == 2

    def test_the_same_filename_in_two_runs_is_not_a_conflict(self) -> None:
        """Both files are `KE5Z_final_FY2019.csv`. Registration keeps
        them because run identity distinguishes them."""
        reg = self._two_run_ke5z()
        names = {f.relative_path.rsplit("/", 1)[-1]
                 for f in reg.source_manifest}
        assert names == {"KE5Z_final_FY2019.csv"}
        assert reg.declared_record_count == 12_300_585

    def test_files_can_be_listed_per_run(self) -> None:
        reg = self._two_run_ke5z()
        assert len(reg.files_for_run(RUN1)) == 1
        assert len(reg.files_for_run(RUN2)) == 1

    def test_a_file_from_an_unregistered_run_is_refused(self) -> None:
        """A file whose run is unknown cannot be placed in coverage."""
        with pytest.raises(ValueError, match="unregistered extraction run"):
            DatasetRegistration(
                dataset_id="d", t_code="T",
                extraction_runs=(ExtractionRun(RUN1),),
                source_manifest=(_file("x.csv", "SOME_OTHER_RUN"),),
            )

    def test_a_duplicate_run_is_refused(self) -> None:
        with pytest.raises(ValueError, match="duplicate"):
            DatasetRegistration(
                dataset_id="d", t_code="T",
                extraction_runs=(ExtractionRun(RUN1), ExtractionRun(RUN1)),
            )


class TestImportReadinessRefusesOnEveryMissingPrecondition:
    """Each reason is tested separately: a caller that cannot tell them
    apart will fix the wrong one."""

    def test_a_complete_registration_reports_no_reasons(self) -> None:
        assert _complete_fbl1n().import_readiness() == ()
        assert _complete_fbl1n().ready_for_import

    def test_no_source_file(self) -> None:
        reg = DatasetRegistration(dataset_id="d", t_code="T")
        assert any("no authoritative source file" in r
                   for r in reg.import_readiness())

    def test_no_schema_means_no_layout_can_be_verified(self) -> None:
        reg = DatasetRegistration(
            dataset_id="d", t_code="T",
            extraction_runs=(ExtractionRun(RUN1),),
            source_manifest=(_file("x.csv", RUN1, rows=1),),
        )
        assert any("no source schema" in r for r in reg.import_readiness())

    def test_a_schema_without_a_fingerprint_is_not_enough(self) -> None:
        """C2 needs something to compare against. A schema with no
        fingerprint cannot prove the delivered file matches."""
        reg = DatasetRegistration(
            dataset_id="d", t_code="T",
            extraction_runs=(ExtractionRun(RUN1),),
            source_manifest=(_file("x.csv", RUN1, rows=1),),
            source_schema=SourceSchema(
                schema_id="s", schema_version="1", column_count=1,
            ),
        )
        assert any("layout fingerprint" in r for r in reg.import_readiness())

    def test_unknown_mapping_version(self) -> None:
        reg = DatasetRegistration(dataset_id="d", t_code="T")
        assert reg.mapping_version == UNKNOWN
        assert any("mapping_version is UNKNOWN" in r
                   for r in reg.import_readiness())

    def test_an_unverified_record_count_blocks(self) -> None:
        """So a short import could be detected."""
        reg = DatasetRegistration(
            dataset_id="d", t_code="T",
            extraction_runs=(ExtractionRun(RUN1),),
            source_manifest=(_file("x.csv", RUN1),),
        )
        assert not reg.record_count_established
        assert any("no verified record count" in r
                   for r in reg.import_readiness())

    def test_a_partial_record_count_is_not_reported_as_a_total(
        self,
    ) -> None:
        """A partial sum that looks like a total is how a short import
        reports success."""
        reg = DatasetRegistration(
            dataset_id="d", t_code="T",
            extraction_runs=(ExtractionRun(RUN1),),
            source_manifest=(
                _file("a.csv", RUN1, rows=100),
                _file("b.csv", RUN1),
            ),
        )
        assert reg.declared_record_count is None

    def test_no_verified_date_format_blocks(self) -> None:
        """The archive carries at least three formats, varying per
        column, so parsing without a verified format misreads silently."""
        assert not ParsingConfig().date_parsing_established
        reg = DatasetRegistration(dataset_id="d", t_code="T")
        assert any("no verified date format" in r
                   for r in reg.import_readiness())

    def test_no_reconciliation_rule_blocks(self) -> None:
        reg = DatasetRegistration(dataset_id="d", t_code="T")
        assert any("no reconciliation rule" in r
                   for r in reg.import_readiness())

    def test_an_open_question_blocks_by_name(self) -> None:
        """FBL1N@6400 cannot expose a vendor column while Q20 is open."""
        reg = DatasetRegistration(
            dataset_id="FBL1N@6400", t_code="FBL1N", blocked_by=("Q20",),
        )
        assert any("Q20" in r for r in reg.import_readiness())

    def test_ready_is_not_an_authorization(self) -> None:
        """Registration is bookkeeping. Owner approval is a separate gate
        and stays in the baseline requirements even when ready."""
        reg = _complete_fbl1n()
        assert reg.ready_for_import
        assert (
            PublicationRequirement.OWNER_APPROVAL_RECORDED
            in reg.publication_requirements
        )


class TestPublicationRequirementsCannotBeOptedOut:
    def test_the_baseline_always_applies(self) -> None:
        reg = DatasetRegistration(dataset_id="d", t_code="T")
        assert reg.publication_requirements >= BASELINE_REQUIREMENTS

    def test_extras_are_added_not_substituted(self) -> None:
        reg = DatasetRegistration(
            dataset_id="d", t_code="T",
            extra_publication_requirements=frozenset({
                PublicationRequirement.FINANCIAL_TOTAL_RECONCILED
            }),
        )
        assert reg.publication_requirements >= BASELINE_REQUIREMENTS
        assert (
            PublicationRequirement.FINANCIAL_TOTAL_RECONCILED
            in reg.publication_requirements
        )

    def test_company_authorization_is_a_baseline_requirement(self) -> None:
        """Q3: authorization applies to every surface, so it cannot be a
        per-dataset opt-in."""
        assert (
            PublicationRequirement.COMPANY_AUTHORIZATION_ENFORCED
            in BASELINE_REQUIREMENTS
        )


class TestReconciliationRulesForbidTolerance:
    """D3: "A financial reconciliation difference must not be hidden by
    rounding.\""""

    def test_a_nonzero_tolerance_is_refused(self) -> None:
        with pytest.raises(ValueError, match="exactly '0'"):
            ReconciliationRule(
                rule_id="r", description="d", expected="1.00",
                tolerance="0.01",
            )

    def test_the_expected_value_stays_textual(self) -> None:
        """So an exact decimal never becomes a float."""
        rule = ReconciliationRule(
            rule_id="r", description="d", expected="-1091062891.25",
        )
        assert isinstance(rule.expected, str)
        assert rule.expected == "-1091062891.25"

    def test_a_monetary_rule_can_state_its_currency(self) -> None:
        """`dmshb` has one local currency so a single aggregate is valid;
        `wrshb` spans 15 and would need a per-currency breakdown."""
        rule = ReconciliationRule(
            rule_id="r", description="d", expected="-1091062891.25",
            currency_code="INR",
        )
        assert rule.currency_code == "INR"


class TestSchemaConsistencyIsChecked:
    def test_a_column_count_disagreeing_with_headers_is_refused(
        self,
    ) -> None:
        """Measured precedent: FBL1N_1885's columns.tsv describes 177
        columns while its deliverable has 182."""
        with pytest.raises(ValueError, match="177|column_count"):
            SourceSchema(
                schema_id="s", schema_version="1", column_count=177,
                headers=("a", "b"),
            )

    def test_registry_references_must_be_parallel_to_headers(self) -> None:
        with pytest.raises(ValueError, match="parallel"):
            SourceSchema(
                schema_id="s", schema_version="1", column_count=2,
                headers=("a", "b"), business_column_ids=(1,),
            )

    def test_duplicate_headers_are_enumerated(self) -> None:
        """Measured and expected: ME2N_6400 has 14 duplicate-label groups,
        `item_category` three times."""
        schema = SourceSchema(
            schema_id="s", schema_version="1", column_count=4,
            headers=("Item Category", "Plant", "Item Category",
                     "Item Category"),
        )
        dups = schema.duplicate_headers()
        assert dups == {"item category": (0, 2, 3)}

    def test_blank_header_positions_are_reported(self) -> None:
        """SAP inserts blank-headed columns when a TAB splits a field -
        the KE5Z mechanism - so these carry meaning."""
        schema = SourceSchema(
            schema_id="s", schema_version="1", column_count=3,
            headers=("Text", "", "  "),
        )
        assert schema.blank_header_positions() == (1, 2)

    def test_mapped_column_count_counts_only_real_references(self) -> None:
        schema = SourceSchema(
            schema_id="s", schema_version="1", column_count=3,
            headers=("a", "b", "c"), business_column_ids=(1, None, 3),
        )
        assert schema.mapped_column_count == 2


class TestParsingConfigDefaultsToTheSafeChoice:
    def test_no_date_format_is_assumed(self) -> None:
        """A default of DD.MM.YYYY would silently misread MM/DD/YYYY for
        every day below 13 - wrong, and invisible."""
        assert ParsingConfig().date_formats == ()

    def test_no_delimiter_is_assumed(self) -> None:
        """The archive's `.txt` files are TAB-separated, not comma."""
        assert ParsingConfig().delimiter is None

    def test_multiline_quoted_fields_are_assumed_possible(self) -> None:
        """C3 forbids naive line splitting where they may occur, so the
        safe default is True."""
        assert ParsingConfig().multiline_quoted_fields is True

    def test_leading_zero_columns_can_be_declared(self) -> None:
        cfg = ParsingConfig(preserve_leading_zeros=frozenset({"vendor_code"}))
        assert "vendor_code" in cfg.preserve_leading_zeros


class TestTheRegistry:
    def test_a_dataset_can_be_registered_and_fetched(self) -> None:
        reg = DatasetRegistry([_complete_fbl1n()])
        assert "FBL1N@6400" in reg
        assert reg.get("FBL1N@6400").t_code == "FBL1N"
        assert len(reg) == 1

    def test_re_registering_is_refused(self) -> None:
        """Silently replacing would make the registry order-dependent."""
        reg = DatasetRegistry([_complete_fbl1n()])
        with pytest.raises(ValueError, match="already"):
            reg.register(_complete_fbl1n())

    def test_an_unregistered_dataset_raises_rather_than_defaulting(
        self,
    ) -> None:
        with pytest.raises(KeyError, match="not registered"):
            DatasetRegistry().get("nope")

    def test_importable_and_blocked_are_separated(self) -> None:
        blocked = DatasetRegistration(
            dataset_id="KE5Z@6400", t_code="KE5Z", blocked_by=("R-48",),
        )
        reg = DatasetRegistry([_complete_fbl1n(), blocked])
        assert [r.dataset_id for r in reg.importable()] == ["FBL1N@6400"]
        assert "KE5Z@6400" in reg.blocked()
        assert any("R-48" in r for r in reg.blocked()["KE5Z@6400"])

    def test_dataset_ids_are_sorted_for_reproducible_reports(self) -> None:
        reg = DatasetRegistry([
            _complete_fbl1n(),
            DatasetRegistration(dataset_id="AAA@1", t_code="A"),
        ])
        assert reg.dataset_ids() == ("AAA@1", "FBL1N@6400")

    def test_a_file_claimed_by_two_datasets_is_reported(self) -> None:
        """It would be imported twice. Which dataset owns it is a Wave B4
        selection decision, not something to settle by order."""
        shared = "Data/shared.csv"
        a = DatasetRegistration(
            dataset_id="A@1", t_code="A",
            extraction_runs=(ExtractionRun(RUN1),),
            source_manifest=(_file(shared, RUN1),),
        )
        b = DatasetRegistration(
            dataset_id="B@1", t_code="B",
            extraction_runs=(ExtractionRun(RUN1),),
            source_manifest=(_file(shared, RUN1),),
        )
        dups = duplicate_paths([a, b])
        assert dups == {shared: ("A@1", "B@1")}

    def test_no_duplicate_paths_in_a_clean_set(self) -> None:
        assert duplicate_paths([_complete_fbl1n()]) == {}


class TestCompanyCodeIsNeverTheDirectoryName:
    """Measured: `QM03_DR509` and `ZLO04_9004_9009_Export` carry a
    trailing token that is not a company code, and CJI3_6400 holds 5,218
    records belonging to OTHER companies."""

    def test_company_code_may_be_absent(self) -> None:
        reg = DatasetRegistration(dataset_id="QM03_DR509", t_code="QM03")
        assert reg.company_code is None

    def test_a_registered_company_code_is_not_an_authorization_source(
        self,
    ) -> None:
        """Documented in the field comment: authorization reads the
        business column. This asserts the registration does not expose an
        authorization helper that would tempt a caller to use it."""
        reg = _complete_fbl1n()
        for attr in dir(reg):
            assert "authori" not in attr.lower(), attr


class TestTheRowRepresentation:
    def test_it_carries_readiness_so_a_report_cannot_omit_it(self) -> None:
        row = DatasetRegistration(dataset_id="d", t_code="T").to_row()
        assert row["ready_for_import"] is False
        assert row["import_readiness"]

    def test_a_complete_dataset_serialises_its_figures(self) -> None:
        row = _complete_fbl1n().to_row()
        assert row["declared_record_count"] == 1_392_252
        assert row["integrity_verified"] is True
        assert row["mapping_version"] == "fbl1n_6400_mapping_v1"
        assert row["ready_for_import"] is True
