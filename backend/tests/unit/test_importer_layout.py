"""Wave C2 layout verification.

The governing requirement is "fail closed when the layout does not match
the approved mapping", so most of these tests assert a REFUSAL. The two
that matter most are the ones a column-count check would pass:

* reordered headers (same count, same texts, wrong positions), and
* the measured KE5Z shape (same count, same header row, different data).
"""
from __future__ import annotations

from app.importer.layout import (
    NON_FATAL_FINDINGS,
    HeaderConvention,
    LayoutFinding,
    LayoutStatus,
    ObservedLayout,
    candidate_schema,
    classify_convention,
    fingerprint,
    normalise_header,
    verify_layout,
)
from app.importer.registration import SourceSchema

HEADERS = ("Document Number", "Posting Date", "Amount in LC")


def _schema(headers: tuple[str, ...] = HEADERS, *,
            fp: str | None = None,
            count: int | None = None) -> SourceSchema:
    return SourceSchema(
        schema_id="s1", schema_version="1",
        column_count=count if count is not None else len(headers),
        headers=headers,
        business_column_ids=tuple(None for _ in headers),
        layout_fingerprint=fp if fp is not None else fingerprint(headers),
    )


def _observed(headers: tuple[str, ...] = HEADERS,
              path: str = "Data/FBL1N_6400/x.csv") -> ObservedLayout:
    return ObservedLayout(relative_path=path, headers=headers)


class TestAMatchingLayoutVerifies:
    def test_identical_headers_verify(self) -> None:
        res = verify_layout(
            observed=_observed(), schema=_schema(), dataset_id="FBL1N@6400"
        )
        assert res.status is LayoutStatus.VERIFIED
        assert res.verified
        assert res.fatal_findings == ()

    def test_verification_permits_positional_transfer(self) -> None:
        res = verify_layout(
            observed=_observed(), schema=_schema(), dataset_id="d"
        )
        assert res.permits_positional_transfer

    def test_the_detail_says_layout_not_content(self) -> None:
        """Identical headers do not prove identical content - the KE5Z
        pair shares a header row and differs in 88 rows. The message must
        not let a reader conclude the data is verified."""
        res = verify_layout(
            observed=_observed(), schema=_schema(), dataset_id="d"
        )
        assert "LAYOUT only" in res.detail
        assert "reconciliation remains required" in res.detail

    def test_trivial_whitespace_does_not_fail_the_check(self) -> None:
        """A false alarm on a trailing space would train a reviewer to
        ignore real mismatches."""
        res = verify_layout(
            observed=_observed(("Document Number ", " Posting Date",
                                "Amount  in LC")),
            schema=_schema(), dataset_id="d",
        )
        assert res.status is LayoutStatus.VERIFIED


class TestTheChecksAColumnCountWouldPass:
    """The two cases that make a fingerprint necessary."""

    def test_reordered_headers_are_refused(self) -> None:
        """Same count, same texts, different positions. Every
        position-based read would take the wrong column."""
        res = verify_layout(
            observed=_observed(("Posting Date", "Document Number",
                                "Amount in LC")),
            schema=_schema(), dataset_id="d",
        )
        assert res.status is LayoutStatus.FAIL_CLOSED
        assert LayoutFinding.HEADER_ORDER_MISMATCH in res.findings
        assert res.observed_column_count == res.expected_column_count == 3
        assert not res.permits_positional_transfer

    def test_the_order_mismatch_explains_the_risk(self) -> None:
        res = verify_layout(
            observed=_observed(("Posting Date", "Document Number",
                                "Amount in LC")),
            schema=_schema(), dataset_id="d",
        )
        joined = " ".join(res.notes)
        assert "DIFFERENT ORDER" in joined
        assert "column-count check would pass" in joined

    def test_a_fingerprint_mismatch_alone_fails(self) -> None:
        """Schema approved under a different layout, same count."""
        res = verify_layout(
            observed=_observed(),
            schema=_schema(fp="sha256:someotherlayout"),
            dataset_id="d",
        )
        assert res.status is LayoutStatus.FAIL_CLOSED
        assert LayoutFinding.FINGERPRINT_MISMATCH in res.findings

    def test_the_fingerprint_mismatch_cites_tool_versions(self) -> None:
        """§5: "Do not assume that different extraction-tool versions
        generate identical layouts.\""""
        res = verify_layout(
            observed=_observed(), schema=_schema(fp="sha256:other"),
            dataset_id="d",
        )
        assert "extraction-tool versions" in " ".join(res.notes)


class TestColumnCountAndTextMismatches:
    def test_a_count_mismatch_fails(self) -> None:
        res = verify_layout(
            observed=_observed(("A", "B")),
            schema=_schema(("A", "B", "C")), dataset_id="d",
        )
        assert res.status is LayoutStatus.FAIL_CLOSED
        assert LayoutFinding.COLUMN_COUNT_MISMATCH in res.findings

    def test_the_count_mismatch_cites_the_measured_precedent(self) -> None:
        res = verify_layout(
            observed=_observed(("A", "B")),
            schema=_schema(("A", "B", "C")), dataset_id="d",
        )
        assert "177" in " ".join(res.notes)

    def test_different_header_texts_fail(self) -> None:
        res = verify_layout(
            observed=_observed(("Document Number", "Posting Date",
                                "Vendor Code")),
            schema=_schema(), dataset_id="d",
        )
        assert res.status is LayoutStatus.FAIL_CLOSED
        assert LayoutFinding.HEADER_TEXT_MISMATCH in res.findings

    def test_the_text_mismatch_names_the_differing_headers(self) -> None:
        res = verify_layout(
            observed=_observed(("Document Number", "Posting Date",
                                "Vendor Code")),
            schema=_schema(), dataset_id="d",
        )
        joined = " ".join(res.notes)
        assert "vendor code" in joined.lower()
        assert "amount in lc" in joined.lower()


class TestObservationsDoNotFailTheCheck:
    """Duplicate and blank headers are measured facts about this archive.
    Failing on them would block correctly delivered datasets."""

    def test_duplicate_headers_are_reported_not_failed(self) -> None:
        headers = ("Item Category", "Plant", "Item Category")
        res = verify_layout(
            observed=_observed(headers), schema=_schema(headers),
            dataset_id="ME2N@6400",
        )
        assert LayoutFinding.DUPLICATE_HEADERS_PRESENT in res.findings
        assert res.status is LayoutStatus.VERIFIED
        assert res.duplicate_header_groups == 1

    def test_the_duplicate_note_connects_it_to_q20(self) -> None:
        headers = ("Vendor", "Vendor")
        res = verify_layout(
            observed=_observed(headers), schema=_schema(headers),
            dataset_id="d",
        )
        assert "Q20" in " ".join(res.notes)

    def test_blank_headers_are_reported_not_failed(self) -> None:
        """SAP inserts blank-headed columns when a TAB splits a field, so
        these carry data."""
        headers = ("Text", "", "Amount")
        res = verify_layout(
            observed=_observed(headers), schema=_schema(headers),
            dataset_id="d",
        )
        assert LayoutFinding.BLANK_HEADERS_PRESENT in res.findings
        assert res.status is LayoutStatus.VERIFIED
        assert res.blank_header_positions == (1,)
        assert "must not be dropped" in " ".join(res.notes)

    def test_duplicates_do_not_revoke_positional_transfer(self) -> None:
        """The layout is still the approved one."""
        headers = ("A", "A", "B")
        res = verify_layout(
            observed=_observed(headers), schema=_schema(headers),
            dataset_id="d",
        )
        assert res.permits_positional_transfer

    def test_the_non_fatal_set_is_explicit(self) -> None:
        """Pinned so adding a member is a deliberate edit: a finding
        quietly moved into this set stops failing an import."""
        assert {
            LayoutFinding.DUPLICATE_HEADERS_PRESENT,
            LayoutFinding.BLANK_HEADERS_PRESENT,
            LayoutFinding.NO_TECHNICAL_FIELD_NAMES,
            LayoutFinding.BYTE_ORDER_MARK_IN_HEADER,
        } == NON_FATAL_FINDINGS

    def test_fatal_and_non_fatal_are_distinguishable(self) -> None:
        """A caller must tell "duplicate labels, as expected" from "not
        the layout we approved"."""
        headers = ("A", "A")
        res = verify_layout(
            observed=_observed(headers),
            schema=_schema(headers, fp="sha256:other"), dataset_id="d",
        )
        assert LayoutFinding.DUPLICATE_HEADERS_PRESENT in res.findings
        assert res.fatal_findings == (LayoutFinding.FINGERPRINT_MISMATCH,)


class TestFailClosedWhenThereIsNothingToVerify:
    def test_no_schema_is_not_a_pass(self) -> None:
        res = verify_layout(
            observed=_observed(), schema=None, dataset_id="d"
        )
        assert res.status is LayoutStatus.NO_SCHEMA
        assert not res.verified
        assert not res.permits_positional_transfer

    def test_recording_a_candidate_fingerprint_is_not_approving_it(
        self,
    ) -> None:
        res = verify_layout(
            observed=_observed(), schema=None, dataset_id="d"
        )
        assert res.observed_fingerprint is not None
        assert "not approving it" in res.detail

    def test_an_unreadable_header_is_not_a_pass(self) -> None:
        res = verify_layout(
            observed=ObservedLayout("x.csv", (), header_read=False),
            schema=_schema(), dataset_id="d",
        )
        assert res.status is LayoutStatus.UNREADABLE
        assert not res.verified
        assert "authority" in res.detail

    def test_a_missing_observation_is_not_a_pass(self) -> None:
        res = verify_layout(
            observed=None, schema=_schema(), dataset_id="d"
        )
        assert res.status is LayoutStatus.UNREADABLE

    def test_a_schema_without_a_fingerprint_is_flagged(self) -> None:
        res = verify_layout(
            observed=_observed(),
            schema=SourceSchema(
                schema_id="s", schema_version="1",
                column_count=3, headers=HEADERS,
            ),
            dataset_id="d",
        )
        assert LayoutFinding.SCHEMA_HAS_NO_FINGERPRINT in res.findings
        assert res.status is LayoutStatus.FAIL_CLOSED


class TestHeaderNormalisation:
    def test_case_and_whitespace_fold(self) -> None:
        assert normalise_header("  Document   NUMBER ") == "document number"

    def test_a_non_breaking_space_cannot_read_as_a_new_column(self) -> None:
        assert normalise_header("Posting Date") == "posting date"

    def test_full_width_characters_are_folded(self) -> None:
        assert normalise_header("ＡＢ") == "ab"

    def test_sap_decorations_are_NOT_stripped(self) -> None:
        """`Document Date` and `Document Date (BEDAT)` carry different
        evidence. Folding them together would bake in the Q27 confusion."""
        a = normalise_header("Document Date")
        b = normalise_header("Document Date (BEDAT)")
        assert a != b

    def test_the_fingerprint_is_positional(self) -> None:
        assert fingerprint(("A", "B")) != fingerprint(("B", "A"))

    def test_the_fingerprint_is_stable_across_whitespace(self) -> None:
        assert fingerprint(("A ", "B")) == fingerprint(("A", " B"))

    def test_the_fingerprint_is_namespaced(self) -> None:
        assert fingerprint(("A",)).startswith("sha256:")


class TestConventionClassification:
    def test_no_known_names_means_label_only(self) -> None:
        """Which is Q20's situation: FBL1N_6400 carries no technical
        names, so three distinct SAP fields share one label each."""
        assert classify_convention(HEADERS) is HeaderConvention.LABEL_ONLY

    def test_bare_technical_names(self) -> None:
        assert classify_convention(
            ("BELNR", "BUDAT"),
            known_technical_names=frozenset({"BELNR", "BUDAT"}),
        ) is HeaderConvention.BARE_TECH

    def test_label_and_tech(self) -> None:
        """FBL1N_1885's situation - the file that resolved two of three
        Q20 pairs."""
        assert classify_convention(
            ("Vendor (LIFNR)", "Posting Date (BUDAT)"),
            known_technical_names=frozenset({"LIFNR", "BUDAT"}),
        ) is HeaderConvention.LABEL_AND_TECH

    def test_mixed(self) -> None:
        assert classify_convention(
            ("BELNR", "Posting Date", "Vendor (LIFNR)"),
            known_technical_names=frozenset({"BELNR", "LIFNR"}),
        ) is HeaderConvention.MIXED

    def test_an_empty_header_row_is_unknown(self) -> None:
        assert classify_convention(()) is HeaderConvention.UNKNOWN

    def test_it_never_guesses_from_a_names_shape(self) -> None:
        """CLAUDE.md: nothing may be inferred from a name's shape, and
        `U_`-prefix reasoning is proven unreliable. An all-caps token
        with no supporting evidence must NOT be read as an SAP field."""
        assert classify_convention(
            ("LIFNR", "U_LIFNR", "WERKS")
        ) is HeaderConvention.LABEL_ONLY

    def test_label_only_is_recorded_as_a_finding(self) -> None:
        res = verify_layout(
            observed=_observed(), schema=_schema(), dataset_id="d"
        )
        assert LayoutFinding.NO_TECHNICAL_FIELD_NAMES in res.findings
        assert "LABEL_ONLY" in " ".join(res.notes)


class TestCandidateSchemaProposesWithoutApproving:
    def test_it_mirrors_the_observed_layout(self) -> None:
        obs = _observed()
        cand = candidate_schema(obs, schema_id="s", schema_version="draft")
        assert cand.headers == HEADERS
        assert cand.column_count == 3
        assert cand.layout_fingerprint == obs.layout_fingerprint

    def test_it_invents_no_mappings(self) -> None:
        """The physical layout is observable; the business meaning is
        not. Filling these from a header would be inventing a mapping."""
        cand = candidate_schema(
            _observed(), schema_id="s", schema_version="draft"
        )
        assert cand.business_column_ids == (None, None, None)
        assert cand.mapped_column_count == 0

    def test_a_candidate_verifies_against_its_own_source(self) -> None:
        obs = _observed()
        cand = candidate_schema(obs, schema_id="s", schema_version="draft")
        res = verify_layout(observed=obs, schema=cand, dataset_id="d")
        assert res.status is LayoutStatus.VERIFIED


class TestTheRowRepresentation:
    def test_it_separates_fatal_from_all_findings(self) -> None:
        headers = ("A", "A")
        row = verify_layout(
            observed=_observed(headers),
            schema=_schema(headers, fp="sha256:other"), dataset_id="d",
        ).to_row()
        assert LayoutFinding.DUPLICATE_HEADERS_PRESENT.value in (
            row["findings"]
        )
        assert row["fatal_findings"] == [
            LayoutFinding.FINGERPRINT_MISMATCH.value
        ]
        assert row["verified"] is False
        assert row["permits_positional_transfer"] is False

    def test_it_records_the_schema_version(self) -> None:
        """§5 requires the source schema version in every result."""
        row = verify_layout(
            observed=_observed(), schema=_schema(), dataset_id="d"
        ).to_row()
        assert row["schema_version"] == "1"
        assert row["schema_id"] == "s1"


class TestItDoesNotDuplicateTheColumnMapValidator:
    """`app.columns.layout_validation` answers a different question
    (what a column MAP licenses). Reimplementing its judgement here would
    create two verdicts that can disagree."""

    def test_this_module_has_no_layout_verdict_enum(self) -> None:
        import app.importer.layout as mod

        assert not hasattr(mod, "LayoutVerdict")

    def test_the_two_modules_report_different_things(self) -> None:
        from app.columns.layout_validation import LayoutVerdict

        assert {v.value for v in LayoutVerdict} != {
            s.value for s in LayoutStatus
        }

    def test_a_verified_layout_is_not_a_mapping_approval(self) -> None:
        """A dataset can pass C2 and still have no approved mappings."""
        res = verify_layout(
            observed=_observed(), schema=_schema(), dataset_id="d"
        )
        assert res.verified
        row = res.to_row()
        assert "mapping_approved" not in row
        assert "business_column_ids" not in row


class TestTheByteOrderMarkFoundInTheRealArchive:
    """MEASURED 2026-12-05 by reading the first bytes of real files:

        FBL1N_6400_....csv   ef bb bf 43 6f 6d   -> BOM
        ME2N_6400_....csv    ef bb bf 52 65 6c   -> BOM
        job1021_MB51.txt     50 6c 61 6e 74 09   -> no BOM

    So it varies PER FILE. Left unhandled, FBL1N's first column is named
    `﻿Company Code`, never matches `Company Code`, and the column
    carrying COMPANY IDENTITY - the basis of Q3 authorization - silently
    fails to resolve.
    """

    #: The real first header of FBL1N_6400, as delivered.
    REAL = ("﻿Company Code", "Document Number", "G/L Account")

    def test_a_bom_header_does_not_defeat_comparison(self) -> None:
        obs = ObservedLayout("x.csv", self.REAL)
        schema = _schema(("Company Code", "Document Number", "G/L Account"))
        res = verify_layout(observed=obs, schema=schema, dataset_id="d")
        assert res.status is LayoutStatus.VERIFIED

    def test_the_bom_is_still_reported(self) -> None:
        """Tolerated for comparison, never silently absorbed: a BOM must
        not reach a stored column name."""
        res = verify_layout(
            observed=ObservedLayout("x.csv", self.REAL),
            schema=_schema(("Company Code", "Document Number",
                            "G/L Account")),
            dataset_id="d",
        )
        assert LayoutFinding.BYTE_ORDER_MARK_IN_HEADER in res.findings

    def test_the_note_names_the_authorization_consequence(self) -> None:
        res = verify_layout(
            observed=ObservedLayout("x.csv", self.REAL),
            schema=_schema(("Company Code", "Document Number",
                            "G/L Account")),
            dataset_id="d",
        )
        joined = " ".join(res.notes)
        assert "COMPANY IDENTITY" in joined
        assert "varies per file" in joined

    def test_the_positions_are_reported(self) -> None:
        obs = ObservedLayout("x.csv", self.REAL)
        assert obs.bom_header_positions() == (0,)

    def test_a_file_without_a_bom_reports_none(self) -> None:
        """job1021_MB51.txt starts directly with `Plant`."""
        obs = ObservedLayout("job1021_MB51.txt", ("Plant", "Material"))
        assert obs.bom_header_positions() == ()
        res = verify_layout(
            observed=obs, schema=_schema(("Plant", "Material")),
            dataset_id="d",
        )
        assert LayoutFinding.BYTE_ORDER_MARK_IN_HEADER not in res.findings

    def test_normalisation_strips_it(self) -> None:
        assert normalise_header("﻿Company Code") == "company code"

    def test_a_bom_only_header_is_blank_not_a_name(self) -> None:
        """`﻿` is ZERO WIDTH NO-BREAK SPACE: NFKC does not remove it
        and str.split() does not treat it as whitespace, so without the
        explicit strip it would read as a one-character column name."""
        assert normalise_header("﻿") == ""

    def test_the_fingerprint_is_bom_insensitive(self) -> None:
        """Otherwise re-reading the same file with a BOM-stripping reader
        would look like a layout change."""
        assert fingerprint(("﻿A", "B")) == fingerprint(("A", "B"))
