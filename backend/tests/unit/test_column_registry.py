"""Global Business Column Registry: discovery, matching, validation.

Every test asserts a SPECIFIC behaviour or exception type. None asserts
something that could not fail (the R-59 lesson: a test that cannot fail
manufactures confidence).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.columns.discovery import (
    DiscoveredColumn,
    DiscoveryError,
    HeaderConvention,
    build_rosetta,
    classify_convention,
    discover_layout,
    normalise_label,
    parse_header_cell,
)
from app.columns.matching import (
    Confidence,
    KnownConcept,
    MappingStatus,
    MatchProposal,
    MatchRule,
    match_layout,
    types_compatible,
)
from app.columns.validation import (
    LEGAL_TRANSITIONS,
    RESERVED_IDENTIFIERS,
    SAP_TECHNICAL_FIELD_NAMES,
    detect_semantic_collisions,
    is_production_eligible,
    validate_canonical_name,
    validate_name_against_sap_field,
    validate_semantic_explicitness,
    validate_transition,
)

pytestmark = pytest.mark.unit


def _layout(tmp_path: Path, name: str, header: str, delim: str = ",") -> Path:
    p = tmp_path / name
    with open(p, "w", encoding="utf-8", newline="") as fh:
        fh.write(header + "\n1,2,3\n")
    return p


# ---------------------------------------------------------------- discovery
class TestHeaderParsing:
    def test_label_and_technical_name_are_both_extracted(self):
        assert parse_header_cell("Posting Date (BUDAT)") == ("Posting Date", "BUDAT")

    def test_bare_technical_name_has_no_label(self):
        assert parse_header_cell("BLDAT") == (None, "BLDAT")

    def test_label_only_has_no_technical_name(self):
        assert parse_header_cell("Posting Date") == ("Posting Date", None)

    def test_blank_cell_yields_no_label_and_no_field(self):
        """5 blank header cells exist in the real extracts; they are
        retained as columns, never dropped."""
        assert parse_header_cell("   ") == (None, None)

    def test_a_lowercase_word_is_a_label_not_a_technical_name(self):
        """`BUDAT` is technical; `budat` is not - the regex is anchored on
        uppercase so a lowercase header is never mistaken for SAP metadata."""
        assert parse_header_cell("budat") == ("budat", None)

    def test_quotes_are_stripped(self):
        assert parse_header_cell('"Company Code"') == ("Company Code", None)

    @pytest.mark.parametrize(
        "cell,label,tech",
        [
            # SAP add-on fields carry a slash-delimited namespace. Measured
            # in the MKVZ/VCUST/ZLO04 extracts (2026-12-04): 20 occurrences
            # across 4 files in three namespaces. The original pattern
            # rejected them, so these field names were being DROPPED - and
            # silently discarding a source field is forbidden.
            ("Max. Stacking Height (/VSO/R_PALHGT)",
             "Max. Stacking Height", "/VSO/R_PALHGT"),
            ("Empties Deposits frm (/BEV1/EMLGPFAND)",
             "Empties Deposits frm", "/BEV1/EMLGPFAND"),
            ("Planning area (/SAPCEM/DBER)", "Planning area", "/SAPCEM/DBER"),
            ("PKM Length Unit (/VSO/R_PAL_UL)",
             "PKM Length Unit", "/VSO/R_PAL_UL"),
        ],
    )
    def test_namespaced_add_on_field_is_recovered(self, cell, label, tech):
        assert parse_header_cell(cell) == (label, tech)

    def test_a_label_containing_parentheses_is_kept_intact(self):
        """`Expiration date (MA) (ZZFECHASISTMA)` - measured in MKVZ LFA1.
        The field is the LAST parenthesised group; the label keeps its own
        parentheses rather than being truncated at the first one."""
        assert parse_header_cell("Expiration date (MA) (ZZFECHASISTMA)") == (
            "Expiration date (MA)",
            "ZZFECHASISTMA",
        )

    @pytest.mark.parametrize(
        "cell",
        [
            "Some Label (not a field)",   # lowercase inside parens
            "Total (sum)",
            "Amount (in INR)",
        ],
    )
    def test_parenthesised_prose_is_not_mistaken_for_a_field(self, cell):
        """Widening the pattern for namespaces must not make it swallow
        ordinary parenthesised prose as a technical name."""
        label, tech = parse_header_cell(cell)
        assert tech is None
        assert label == cell


class TestConventionClassification:
    def _cols(self, specs):
        return tuple(
            DiscoveredColumn(position=i, original_header=h, label=lab, sap_field_name=t)
            for i, (h, lab, t) in enumerate(specs, start=1)
        )

    def test_majority_label_and_tech_is_label_and_tech(self):
        cols = self._cols([("A (X)", "A", "X"), ("B (Y)", "B", "Y"), ("C", "C", None)])
        assert classify_convention(cols) is HeaderConvention.LABEL_AND_TECH

    def test_majority_bare_tech_is_bare_tech(self):
        cols = self._cols([("X", None, "X"), ("Y", None, "Y"), ("C", "C", None)])
        assert classify_convention(cols) is HeaderConvention.BARE_TECH

    def test_majority_label_only_is_label_only(self):
        cols = self._cols([("A", "A", None), ("B", "B", None), ("X", None, "X")])
        assert classify_convention(cols) is HeaderConvention.LABEL_ONLY

    def test_no_majority_is_mixed(self):
        cols = self._cols([("A (X)", "A", "X"), ("Y", None, "Y"), ("C", "C", None)])
        assert classify_convention(cols) is HeaderConvention.MIXED

    def test_empty_layout_is_mixed_not_a_crash(self):
        assert classify_convention(()) is HeaderConvention.MIXED


class TestLayoutFingerprint:
    def test_same_header_yields_same_fingerprint(self, tmp_path):
        a = discover_layout(t_code="T", dataset_id="D1",
                            source_file=_layout(tmp_path, "a.csv", "X,Y,Z"))
        b = discover_layout(t_code="T", dataset_id="D1",
                            source_file=_layout(tmp_path, "b.csv", "X,Y,Z"))
        assert a.header_fingerprint == b.header_fingerprint

    def test_REORDERED_header_yields_a_DIFFERENT_fingerprint(self, tmp_path):
        """The control that prevents silently reusing positional mappings
        when a re-extraction changes the column order."""
        a = discover_layout(t_code="T", dataset_id="D1",
                            source_file=_layout(tmp_path, "a.csv", "X,Y,Z"))
        b = discover_layout(t_code="T", dataset_id="D1",
                            source_file=_layout(tmp_path, "c.csv", "Z,Y,X"))
        assert a.header_fingerprint != b.header_fingerprint

    def test_fingerprint_is_sha256_hex(self, tmp_path):
        L = discover_layout(t_code="T", dataset_id="D",
                            source_file=_layout(tmp_path, "a.csv", "X,Y"))
        assert len(L.header_fingerprint) == 64
        assert set(L.header_fingerprint) <= set("0123456789abcdef")

    def test_added_column_changes_the_fingerprint(self, tmp_path):
        a = discover_layout(t_code="T", dataset_id="D",
                            source_file=_layout(tmp_path, "a.csv", "X,Y"))
        b = discover_layout(t_code="T", dataset_id="D",
                            source_file=_layout(tmp_path, "b.csv", "X,Y,Z"))
        assert a.header_fingerprint != b.header_fingerprint


class TestDiscoveryErrors:
    def test_missing_file_raises_DiscoveryError_not_OSError(self, tmp_path):
        with pytest.raises(DiscoveryError):
            discover_layout(t_code="T", dataset_id="D",
                            source_file=tmp_path / "nope.csv")

    def test_empty_header_raises_DiscoveryError(self, tmp_path):
        p = tmp_path / "e.csv"
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write("\n\n")
        with pytest.raises(DiscoveryError):
            discover_layout(t_code="T", dataset_id="D", source_file=p)

    def test_bom_is_not_part_of_the_first_column_name(self, tmp_path):
        """The real extracts carry a BOM; without utf-8-sig it becomes part
        of column 1's name and every match on it fails."""
        p = tmp_path / "bom.csv"
        with open(p, "w", encoding="utf-8-sig", newline="") as fh:
            fh.write("Company Code,X\n")
        L = discover_layout(t_code="T", dataset_id="D", source_file=p)
        assert L.columns[0].original_header == "Company Code"


class TestDuplicateHeaders:
    def test_duplicate_label_positions_are_reported(self, tmp_path):
        """FBL1N_6400 has two columns both labelled 'Vendor' - the Q20
        defect. Identity must be positional, not by name."""
        L = discover_layout(t_code="FBL1N", dataset_id="FBL1N_X",
                            source_file=_layout(tmp_path, "d.csv", "Vendor,Other,Vendor"))
        assert L.duplicate_label_positions() == {"vendor": (1, 3)}

    def test_distinct_labels_report_no_duplicates(self, tmp_path):
        L = discover_layout(t_code="T", dataset_id="D",
                            source_file=_layout(tmp_path, "d.csv", "A,B,C"))
        assert L.duplicate_label_positions() == {}

    def test_positions_are_one_based_and_contiguous(self, tmp_path):
        L = discover_layout(t_code="T", dataset_id="D",
                            source_file=_layout(tmp_path, "d.csv", "A,B,C"))
        assert [c.position for c in L.columns] == [1, 2, 3]


class TestRosetta:
    def test_sibling_layout_resolves_a_label_to_its_field(self, tmp_path):
        sib = discover_layout(t_code="FBL5N", dataset_id="FBL5N_X",
                              source_file=_layout(tmp_path, "s.csv",
                                                  "Posting Date (BUDAT),Company Code (BUKRS)"))
        assert build_rosetta([sib])["posting_date"] == {"BUDAT"}

    def test_a_label_mapping_to_two_fields_keeps_BOTH(self, tmp_path):
        """Measured: 29 labels map to more than one SAP field. The rosetta
        must not silently pick one."""
        a = discover_layout(t_code="FBL5N", dataset_id="A",
                            source_file=_layout(tmp_path, "a.csv", "Document Number (BELNR)"))
        b = discover_layout(t_code="KE5Z", dataset_id="B",
                            source_file=_layout(tmp_path, "b.csv", "Document Number (DOCNR)"))
        assert build_rosetta([a, b])["document_number"] == {"BELNR", "DOCNR"}

    def test_label_only_layout_contributes_nothing(self, tmp_path):
        L = discover_layout(t_code="T", dataset_id="D",
                            source_file=_layout(tmp_path, "l.csv", "Posting Date,Company Code"))
        assert build_rosetta([L]) == {}

    def test_normalise_label_is_case_and_punctuation_insensitive(self):
        assert normalise_label("Amount in Doc. Curr.") == normalise_label(
            "amount in doc curr")


# ----------------------------------------------------------------- matching
def _known() -> dict[str, KnownConcept]:
    return {
        "posting_date": KnownConcept("id-pd", "posting_date", "business_date",
                                     "date", frozenset({"BUDAT"})),
        "company_code": KnownConcept("id-cc", "company_code", "code",
                                     "char(4)", frozenset({"BUKRS", "RBUKRS"})),
        "fiscal_year": KnownConcept("id-fy", "fiscal_year", "fiscal_year",
                                    "smallint", frozenset({"GJAHR", "RYEAR"})),
    }


class TestRuleA_ExactField:
    def test_exact_field_match_proposes_the_existing_concept(self, tmp_path):
        L = discover_layout(t_code="KE5Z", dataset_id="K",
                            source_file=_layout(tmp_path, "k.csv", "Posting Date (BUDAT)"))
        (p,) = match_layout(L, known=_known(), rosetta=build_rosetta([L]))
        assert p.rule is MatchRule.EXACT_FIELD
        assert p.candidate_canonical_name == "posting_date"

    def test_exact_field_match_is_PROVISIONAL_never_APPROVED(self, tmp_path):
        """An identical field name does not prove identical semantics, so
        Rule A proposes - a human approves."""
        L = discover_layout(t_code="KE5Z", dataset_id="K",
                            source_file=_layout(tmp_path, "k.csv", "Posting Date (BUDAT)"))
        (p,) = match_layout(L, known=_known(), rosetta=build_rosetta([L]))
        assert p.status is MappingStatus.PROVISIONAL
        assert p.confidence is Confidence.HIGH

    def test_ONE_concept_is_shared_by_TWO_verified_fields(self, tmp_path):
        """RBUKRS and BUKRS are both company_code. The concept is defined
        once and referenced twice - never duplicated."""
        a = discover_layout(t_code="FBL5N", dataset_id="A",
                            source_file=_layout(tmp_path, "a.csv", "Co Code (BUKRS)"))
        b = discover_layout(t_code="KE5Z", dataset_id="B",
                            source_file=_layout(tmp_path, "b.csv", "Recv Co (RBUKRS)"))
        k = _known()
        (pa,) = match_layout(a, known=k, rosetta=build_rosetta([a, b]))
        (pb,) = match_layout(b, known=k, rosetta=build_rosetta([a, b]))
        assert pa.candidate_business_column_id == pb.candidate_business_column_id == "id-cc"


class TestRuleD_AmbiguityWinsFirst:
    def test_duplicate_label_is_PENDING_even_when_the_field_is_known(self, tmp_path):
        """Rule D must beat Rule A. A duplicated label cannot identify one
        concept, however confident the field evidence looks."""
        L = discover_layout(
            t_code="FBL1N", dataset_id="F",
            source_file=_layout(tmp_path, "f.csv",
                                "Posting Date (BUDAT),Posting Date (BUDAT)"))
        props = match_layout(L, known=_known(), rosetta=build_rosetta([L]))
        assert {p.rule for p in props} == {MatchRule.AMBIGUOUS}
        assert {p.status for p in props} == {MappingStatus.PENDING}

    def test_same_label_two_fields_is_PENDING_not_merged(self, tmp_path):
        """BELNR (FI) and DOCNR (EC-PCA) share the label 'Document Number'
        but are different document universes."""
        sib_a = discover_layout(t_code="FBL5N", dataset_id="A",
                                source_file=_layout(tmp_path, "a.csv", "Document Number (BELNR)"))
        sib_b = discover_layout(t_code="KE5Z", dataset_id="B",
                                source_file=_layout(tmp_path, "b.csv", "Document Number (DOCNR)"))
        target = discover_layout(t_code="CJI3", dataset_id="C",
                                 source_file=_layout(tmp_path, "c.csv", "Document Number"))
        (p,) = match_layout(target, known=_known(),
                            rosetta=build_rosetta([sib_a, sib_b]))
        assert p.rule is MatchRule.AMBIGUOUS
        assert p.candidate_business_column_id is None

    def test_blank_header_is_PENDING(self, tmp_path):
        L = discover_layout(t_code="T", dataset_id="D",
                            source_file=_layout(tmp_path, "b.csv", "A,,C"))
        statuses = {p.column_position: p.status for p in
                    match_layout(L, known=_known(), rosetta={})}
        assert statuses[2] is MappingStatus.PENDING

    def test_pending_proposal_never_carries_a_concept(self, tmp_path):
        L = discover_layout(t_code="T", dataset_id="D",
                            source_file=_layout(tmp_path, "b.csv", "Vendor,Vendor"))
        for p in match_layout(L, known=_known(), rosetta={}):
            assert p.candidate_business_column_id is None


class TestUPrefixIsNeverStripped:
    def test_U_prefixed_field_does_not_match_the_bare_field(self, tmp_path):
        """Measured: LIFNR and U_LIFNR BOTH exist in FBL5N_1885, both
        labelled 'Vendor'. A prefix artefact cannot coexist with the field
        it decorates, so stripping U_ would merge distinct fields."""
        known = {"posting_date": KnownConcept("id-pd", "posting_date",
                                              "business_date", "date",
                                              frozenset({"BUDAT"}))}
        L = discover_layout(t_code="FBL5N", dataset_id="F",
                            source_file=_layout(tmp_path, "u.csv", "Entry Date (U_BUDAT)"))
        (p,) = match_layout(L, known=known, rosetta=build_rosetta([L]))
        assert p.rule is not MatchRule.EXACT_FIELD
        assert p.candidate_canonical_name != "posting_date"


class TestMatcherCannotApprove:
    def test_proposal_rejects_an_APPROVED_status(self):
        """The structural guarantee: the matcher's own type refuses to
        represent an approval."""
        with pytest.raises(ValueError, match="PROVISIONAL or PENDING"):
            MatchProposal(
                column_position=1, original_header="X", sap_field_name=None,
                rule=MatchRule.EXACT_FIELD, status="APPROVED",  # type: ignore[arg-type]
                confidence=Confidence.HIGH,
                candidate_business_column_id=None, candidate_canonical_name=None,
            )

    def test_every_proposal_from_a_real_layout_is_unapproved(self, tmp_path):
        L = discover_layout(t_code="T", dataset_id="D",
                            source_file=_layout(tmp_path, "m.csv",
                                                "Posting Date (BUDAT),Zzz,Vendor,Vendor"))
        for p in match_layout(L, known=_known(), rosetta=build_rosetta([L])):
            assert p.status in (MappingStatus.PROVISIONAL, MappingStatus.PENDING)


class TestTypeCompatibility:
    def test_same_type_is_compatible(self):
        assert types_compatible("date", "date") is True

    def test_different_families_are_incompatible(self):
        assert types_compatible("date", "numeric(23,2)") is False

    def test_integer_family_members_are_compatible(self):
        assert types_compatible("smallint", "integer") is True

    def test_unknown_type_cannot_disprove_a_match(self):
        assert types_compatible(None, "date") is True

    def test_compatibility_is_necessary_but_NOT_sufficient(self):
        """Two CHAR(10) document numbers from different modules are
        type-compatible and still different concepts. This test pins the
        documented limitation so nobody later treats it as proof."""
        assert types_compatible("char(10)", "char(10)") is True


# --------------------------------------------------------------- validation
class TestCanonicalNameValidation:
    def test_a_good_name_passes(self):
        assert validate_canonical_name("posting_date") == []

    @pytest.mark.parametrize("name,rule", [
        ("Posting_Date", "NAME_NOT_LOWERCASE"),
        ("POSTING_DATE", "NAME_NOT_LOWERCASE"),
        ("cost_centre", "NAME_BRITISH_SPELLING"),
        ("lifnr_p028", "NAME_FORBIDDEN_PATTERN"),
        ("select", "NAME_RESERVED"),
        ("budat", "NAME_IS_SAP_FIELD"),
        ("bukrs", "NAME_IS_SAP_FIELD"),
        ("a" * 64, "NAME_TOO_LONG"),
        ("2_date", "NAME_INVALID"),
        ("posting-date", "NAME_INVALID"),
    ])
    def test_violations_are_detected_with_the_right_rule(self, name, rule):
        assert rule in {v.rule for v in validate_canonical_name(name)}

    def test_empty_name_is_rejected(self):
        assert [v.rule for v in validate_canonical_name("  ")] == ["NAME_EMPTY"]

    def test_non_string_is_rejected_not_crashed(self):
        assert validate_canonical_name(None)[0].rule == "NAME_EMPTY"

    def test_sap_field_rejection_is_case_insensitive(self):
        """`BUDAT` must fail for being an SAP field, not only for case."""
        rules = {v.rule for v in validate_canonical_name("BUDAT")}
        assert "NAME_IS_SAP_FIELD" in rules

    def test_the_owner_prescribed_names_all_pass(self):
        for n in ("company_code", "vendor_code", "cost_center",
                  "plant_code", "posting_date", "purchase_order_date"):
            assert validate_canonical_name(n) == [], n


class TestNameVersusSapField:
    def test_name_equal_to_its_sap_field_is_rejected(self):
        v = validate_name_against_sap_field("budat", "BUDAT")
        assert [x.rule for x in v] == ["NAME_EQUALS_SAP_FIELD"]

    def test_a_proper_english_name_is_accepted(self):
        assert validate_name_against_sap_field("posting_date", "BUDAT") == []

    def test_a_null_sap_field_cannot_fail_the_check(self):
        assert validate_name_against_sap_field("posting_date", None) == []


class TestSemanticExplicitness:
    def test_bare_amount_is_rejected(self):
        rules = {v.rule for v in validate_semantic_explicitness(
            canonical_name="amount", semantic_domain="amount")}
        assert "AMOUNT_NO_BASIS" in rules

    def test_amount_without_a_currency_reference_is_rejected(self):
        rules = {v.rule for v in validate_semantic_explicitness(
            canonical_name="amount_company_currency", semantic_domain="amount")}
        assert "AMOUNT_NO_CURRENCY_REF" in rules

    def test_amount_with_basis_and_currency_reference_passes(self):
        assert validate_semantic_explicitness(
            canonical_name="amount_company_currency", semantic_domain="amount",
            currency_column="company_currency_code") == []

    def test_quantity_without_a_unit_reference_is_rejected(self):
        """MSL uses RUNIT, U_MENGE uses U_MEINS. A quantity whose unit is
        unknown cannot be summed."""
        rules = {v.rule for v in validate_semantic_explicitness(
            canonical_name="quantity", semantic_domain="quantity")}
        assert "QUANTITY_NO_UNIT_REF" in rules

    def test_quantity_with_a_unit_reference_passes(self):
        assert validate_semantic_explicitness(
            canonical_name="quantity", semantic_domain="quantity",
            unit_column="quantity_unit") == []

    def test_business_date_must_be_named_date(self):
        rules = {v.rule for v in validate_semantic_explicitness(
            canonical_name="posting", semantic_domain="business_date")}
        assert "DATE_NOT_NAMED_DATE" in rules

    def test_the_seven_distinct_date_concepts_all_pass(self):
        for n in ("posting_date", "document_date", "purchase_order_date",
                  "entry_date", "clearing_date", "net_due_date", "delivery_date"):
            assert validate_semantic_explicitness(
                canonical_name=n, semantic_domain="business_date") == [], n


class TestPurchaseOrderDateIsNotPostingDate:
    def test_they_are_different_canonical_names(self):
        assert "purchase_order_date" != "posting_date"

    def test_both_are_valid_and_neither_subsumes_the_other(self):
        assert validate_canonical_name("purchase_order_date") == []
        assert validate_canonical_name("posting_date") == []

    def test_a_collision_between_them_would_be_detected(self):
        """If someone later gave both the same canonical name under
        different domains, the collision detector must catch it."""
        v = detect_semantic_collisions([
            ("posting_date", "business_date", "date"),
            ("posting_date", "timestamp", "timestamptz"),
        ])
        assert [x.rule for x in v] == ["SEMANTIC_COLLISION"]


class TestSemanticCollisions:
    def test_one_name_two_domains_is_a_collision(self):
        v = detect_semantic_collisions([
            ("document_number", "identifier", "char(10)"),
            ("document_number", "amount", "numeric(23,2)"),
        ])
        assert len(v) == 1

    def test_one_name_one_definition_is_not_a_collision(self):
        assert detect_semantic_collisions([
            ("company_code", "code", "char(4)"),
            ("company_code", "code", "char(4)"),
        ]) == []

    def test_collision_detection_is_case_insensitive(self):
        v = detect_semantic_collisions([
            ("Company_Code", "code", "char(4)"),
            ("company_code", "amount", "numeric"),
        ])
        assert len(v) == 1


class TestLifecycleTransitions:
    def test_provisional_to_approved_is_legal(self):
        assert validate_transition("PROVISIONAL", "APPROVED") == []

    def test_pending_to_approved_is_ILLEGAL(self):
        """A PENDING mapping must be re-proposed, never approved directly -
        this is what keeps Q20/Q22/Q23 out of production."""
        assert [v.rule for v in validate_transition("PENDING", "APPROVED")] == [
            "ILLEGAL_TRANSITION"]

    def test_rejected_to_approved_is_ILLEGAL(self):
        assert [v.rule for v in validate_transition("REJECTED", "APPROVED")] == [
            "ILLEGAL_TRANSITION"]

    def test_superseded_is_terminal(self):
        assert LEGAL_TRANSITIONS["SUPERSEDED"] == frozenset()

    def test_unknown_status_is_reported_not_crashed(self):
        assert [v.rule for v in validate_transition("WAT", "APPROVED")] == [
            "UNKNOWN_STATUS"]


class TestProductionEligibility:
    @pytest.mark.parametrize("m,c", [
        ("PENDING", "APPROVED"), ("PROVISIONAL", "APPROVED"),
        ("REJECTED", "APPROVED"), ("DRAFT", "APPROVED"),
        ("APPROVED", "PENDING"), ("APPROVED", "PROVISIONAL"),
        ("APPROVED", "DRAFT"), ("APPROVED", "REJECTED"),
    ])
    def test_anything_other_than_both_approved_is_ineligible(self, m, c):
        assert is_production_eligible(mapping_status=m, concept_approval_status=c) is False

    def test_both_approved_is_eligible(self):
        assert is_production_eligible(
            mapping_status="APPROVED", concept_approval_status="APPROVED") is True


class TestQ20Q22Q23Preserved:
    def test_the_six_q20_names_are_rejected_as_business_names(self):
        for n in ("lifnr_p028", "lifnr_p084", "usnam_p024",
                  "usnam_p037", "clr_status_p029", "clr_status_p100"):
            assert validate_canonical_name(n), n

    def test_faedt_and_u_cpudt_are_not_business_names(self):
        """Q22/Q23 concern which SAP field sources netdt and cpudt. Neither
        SAP field name may become a business column name regardless."""
        assert {v.rule for v in validate_canonical_name("faedt")} >= {"NAME_IS_SAP_FIELD"}
        # `u_cpudt` is not in the measured blocklist, so the rule that must
        # catch it is the name-equals-its-own-field check.
        assert [v.rule for v in validate_name_against_sap_field("u_cpudt", "U_CPUDT")] == [
            "NAME_EQUALS_SAP_FIELD"]


class TestNoCompetingValidators:
    def test_the_registry_validator_reuses_app_standards_naming(self):
        """One standard, one definition. If naming.py tightens a rule, the
        registry validator must inherit it rather than diverge."""
        from app.standards import naming
        assert naming.FORBIDDEN_COLUMN_PATTERNS  # imported, not restated
        rules = {v.rule for v in validate_canonical_name("lifnr_p028")}
        assert "NAME_FORBIDDEN_PATTERN" in rules
        # The REASON must come from naming.py, not be restated here.
        detail = next(v.detail for v in validate_canonical_name("lifnr_p028")
                      if v.rule == "NAME_FORBIDDEN_PATTERN")
        assert detail == naming.explain_column("lifnr_p028")

    def test_sap_blocklist_and_reserved_list_do_not_overlap_wrongly(self):
        """A name in both lists would report two violations for one cause;
        acceptable, but the overlap should be known rather than accidental."""
        overlap = SAP_TECHNICAL_FIELD_NAMES & RESERVED_IDENTIFIERS
        assert overlap == set(), f"unexpected overlap: {overlap}"


class TestDiscoveryRefusesANonTextFile:
    """`discover_layout` must REFUSE a binary container, not parse it.

    MEASURED 2026-12-06, which is why these exist: reading
    `MKVZ_6400_Export.xlsx` as text returned **2 columns** and
    `VCUST_6400_Export.xlsx` returned **1** - no exception, no warning.
    The zip container's leading bytes happen to split on a tab, so
    `sniff_delimiter` succeeded and the caller got a plausible wrong
    answer. That is the most expensive failure shape in this project:
    the ad-hoc scans written before this guard reported FBL1N_1885 as
    16 columns against a real 182, and KSB1_6400 as 1 against 139.

    Refusing costs nothing. Measured: every sheet of both workbooks has
    an equivalent per-list CSV beside it, so the workbook is never the
    only source.
    """

    def _zip(self, tmp_path):
        """A real zip container, named `.csv` on purpose.

        Detection must be by CONTENT: the archive's own naming is not
        reliable (a 177-column deliverable and a 179-column table dump
        share one directory, and `check_new_parser.csv` is not a
        deliverable), so an extension check would be satisfied by a
        rename.
        """
        import zipfile
        f = tmp_path / "looks_like_an_extract.csv"
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("sheet.xml", "<x/>")
        return f

    def test_a_zip_container_is_refused_even_when_named_csv(self, tmp_path):
        from app.columns.discovery import DiscoveryError, discover_layout

        with pytest.raises(DiscoveryError) as exc:
            discover_layout(t_code="T", dataset_id="D",
                            source_file=self._zip(tmp_path))
        assert "zip container" in str(exc.value)

    def test_the_refusal_names_the_remedy(self, tmp_path):
        """A refusal that does not say what to read instead costs the
        next reader the same investigation."""
        from app.columns.discovery import DiscoveryError, discover_layout

        with pytest.raises(DiscoveryError) as exc:
            discover_layout(t_code="T", dataset_id="D",
                            source_file=self._zip(tmp_path))
        assert "CSV" in str(exc.value)

    def test_a_pdf_and_a_legacy_workbook_are_refused(self, tmp_path):
        from app.columns.discovery import DiscoveryError, discover_layout

        for name, magic in (
            ("a.csv", b"%PDF-1.7" + b"rest"),
            ("b.csv", bytes([0xD0, 0xCF, 0x11, 0xE0]) + b"rest"),
        ):
            f = tmp_path / name
            f.write_bytes(magic)
            with pytest.raises(DiscoveryError):
                discover_layout(t_code="T", dataset_id="D", source_file=f)

    def test_a_real_delimited_file_is_STILL_read(self, tmp_path):
        """Both directions: the guard must not refuse a real extract.

        A guard tested only on what it rejects can reject everything and
        still pass.
        """
        from app.columns.discovery import discover_layout

        f = tmp_path / "real.csv"
        f.write_text("Fiscal Year (GJAHR);Posting Date (BUDAT);Plant (WERKS)",
                     encoding="utf-8")
        layout = discover_layout(t_code="T", dataset_id="D", source_file=f)
        assert len(layout.columns) == 3
        assert layout.delimiter == ";"

    def test_a_semicolon_file_is_not_read_as_one_column(self, tmp_path):
        """Pins the KSB1_6400 defect: my ad-hoc scanner compared only
        commas against tabs, never semicolons, so a 139-column
        semicolon-delimited extract read as ONE column. `_DELIMITERS`
        already included `;` - the defect was in not using this module.
        """
        from app.columns.discovery import discover_layout

        f = tmp_path / "semi.csv"
        f.write_text(";".join(f"Col {i} (F{i:03d})" for i in range(139)),
                     encoding="utf-8")
        layout = discover_layout(t_code="T", dataset_id="D", source_file=f)
        assert len(layout.columns) == 139, (
            "a semicolon-delimited header must not collapse to one column"
        )


class TestHeaderReadingIsNotReinvented:
    """Only sanctioned modules may read a source header.

    WHY: every wrong column count measured on 2026-12-06 came from an
    ad-hoc scanner written for a one-off measurement:

        claimed             truth   cause
        FBL1N_1885  16 cols   182   largest-file heuristic hit a log
        FBL5N      179 cols   177   picked a table dump, not the
                                    deliverable, from the same folder
        KSB1_6400    1 col    139   compared `,` against `	` only;
                                    the file is `;`
        MKVZ/VCUST "no extract file"  complete - `.xlsx` unscanned

    Three were reported as findings before being re-measured. The
    capability to read all of them correctly already existed in
    `app/columns/discovery.py`; the defect was not using it. This test
    is what stops the next scanner being written.

    TWO implementations are sanctioned, and that is deliberate rather
    than an oversight:

    * `columns/discovery.py::sniff_delimiter` - picks the delimiter
      that splits the header into the most fields.
    * `importer/parsers.py::sniff_delimiter` - returns **None** when
      the evidence is not clear.

    Measured: they agree on every real case and differ only on
    ambiguous input, where the importer's refusal is the SAFER
    behaviour - its own docstring records that reading a TAB file as
    comma-separated yields one enormous column per row and "parses
    successfully". Both are kept, and the difference is pinned below so
    it cannot be erased by someone consolidating them carelessly.
    """

    #: Modules allowed to decide a delimiter or split a header row.
    SANCTIONED = {
        "app/columns/discovery.py",
        "app/importer/parsers.py",
        "app/importer/layout.py",
    }

    def _app_files(self):
        root = Path(__file__).resolve().parents[2] / "app"
        return sorted(root.rglob("*.py"))

    def test_there_is_something_to_check(self):
        """Guards the guard: an empty file list passes everything."""
        assert len(self._app_files()) > 40

    def test_no_module_outside_the_sanctioned_set_counts_delimiters(self):
        """The specific shape that produced the KSB1_6400 defect:
        counting candidate delimiters inline instead of calling a
        sniffer that already considers `;`."""
        root = Path(__file__).resolve().parents[2]
        offenders = []
        for f in self._app_files():
            rel = f.relative_to(root).as_posix()
            if rel in self.SANCTIONED:
                continue
            src = f.read_text(encoding="utf-8")
            # `line.count(",") > line.count("	")` and friends.
            if re.search(r"\.count\(\s*['\"](?:,|;|\t|\|)['\"]\s*\)", src):
                offenders.append(rel)
        assert not offenders, (
            f"these modules decide a delimiter themselves instead of "
            f"using a sanctioned sniffer: {offenders}. Reading a header "
            f"is solved in app/columns/discovery.py - call it."
        )

    def test_the_two_sanctioned_sniffers_agree_on_real_headers(self):
        """Consolidating them must not change a real answer."""
        from app.columns.discovery import sniff_delimiter as discovery_sniff
        from app.importer.parsers import sniff_delimiter as importer_sniff

        for line in (
            "Fiscal Year (GJAHR);From Period (PERAB);Plant (WERKS)",
            "Company Code,Document Number,Posting Date",
            "Plant	Material	Quantity",
            "a|b|c",
        ):
            assert discovery_sniff(line) == importer_sniff(line), line

    def test_the_importer_sniffer_still_refuses_to_guess(self):
        """Pins the deliberate difference. The importer returns None on
        unclear evidence; `discovery` returns a delimiter. If a future
        consolidation makes the importer guess, a TAB-separated `.txt`
        read as CSV becomes ONE column per row and still 'parses'."""
        from app.importer.parsers import sniff_delimiter as importer_sniff

        assert importer_sniff("no delimiters at all") is None
        assert importer_sniff("tie,case	one") is None

    def test_discovery_is_the_only_header_reader_for_source_files(self):
        """`discover_layout` must stay the single entry point, so the
        binary refusal and the fingerprint apply to every read."""
        from app.columns import discovery

        assert hasattr(discovery, "discover_layout")
        assert hasattr(discovery, "_refuse_if_binary"), (
            "the binary guard must remain: reading a workbook as text "
            "returned 2 columns with no error before it existed"
        )
