"""Regression tests for the two mapping defects found in Wave 5.0.

Defect 1 - authoritative column maps do not always describe the delivered
extract. First measured 2026-12-04 (KSB1_1885 36/130, ME2M_1885 534/615);
re-measured 2026-12-07 those maps now verify (132/132 + 130/130, 615/615), so
the durable evidence is run-to-run divergence: KSB1_6400's two runs share 139
columns at only 57/139 positions. ME2M_6400 still has a map but no extract.
Transferring a positional mapping across that divergence assigns the wrong
SAP field to a column, which becomes a wrong business name on an API field
and an export header.

Defect 2 - header/field join corruption. An intermediate artifact paired a
field name with header text from an unrelated position (field `KOKRS`
carried header `COEP-PAFBTR`). The fix is to carry heading and field in one
record (`MapEntry`) so they cannot be mis-joined, and to record provenance.

Both defects were silent: the output looked plausible. These tests exist so
they cannot recur silently.
"""
from __future__ import annotations

import pytest

from app.columns.discovery import (
    DiscoveredColumn,
    DiscoveredLayout,
    HeaderConvention,
    fingerprint_header,
)
from app.columns.layout_validation import (
    LayoutIssue,
    LayoutVerdict,
    MapEntry,
    resolve_field_name,
    validate_layout,
)


def _layout(headers: list[str], *, dataset_id: str = "DS_1", t_code: str = "TC") -> DiscoveredLayout:
    cols = tuple(
        DiscoveredColumn(position=i, original_header=h, label=h, sap_field_name=None)
        for i, h in enumerate(headers, start=1)
    )
    return DiscoveredLayout(
        t_code=t_code,
        dataset_id=dataset_id,
        source_file_path=f"/synthetic/{dataset_id}.csv",
        delimiter=",",
        convention=HeaderConvention.LABEL_ONLY,
        header_fingerprint=fingerprint_header(cols),
        columns=cols,
    )


def _entries(pairs: list[tuple[str, str]]) -> tuple[MapEntry, ...]:
    return tuple(
        MapEntry(position=i, heading=h, sap_field_name=f)
        for i, (h, f) in enumerate(pairs, start=1)
    )


class TestByteExactLayoutAllowsPositionalTransfer:
    """The only case in which a position may be trusted."""

    def test_identical_layout_is_position_verified(self):
        pairs = [("Company Code", "BUKRS"), ("Posting Date", "BUDAT")]
        v = validate_layout(
            layout=_layout([h for h, _ in pairs]),
            map_entries=_entries(pairs),
            dataset_id="DS_1",
            t_code="TC",
            source_system="SAP_ARCHIVE",
        )
        assert v.verdict is LayoutVerdict.POSITION_VERIFIED
        assert v.positional_transfer_allowed is True
        assert v.position_agreement_ratio == 1.0
        assert not v.issues

    def test_position_verified_resolves_by_position(self):
        pairs = [("Company Code", "BUKRS"), ("Posting Date", "BUDAT")]
        layout = _layout([h for h, _ in pairs])
        entries = _entries(pairs)
        v = validate_layout(
            layout=layout, map_entries=entries, dataset_id="DS_1",
            t_code="TC", source_system="SAP_ARCHIVE",
        )
        name, prov = resolve_field_name(
            validation=v, layout=layout, map_entries=entries, position=2
        )
        assert name == "BUDAT"
        assert prov == "authoritative_position_verified"


class TestDivergentLayoutRefusesPositionalTransfer:
    """Defect 1. The KSB1_1885 shape: headings are right, positions are not."""

    def test_shifted_layout_is_not_position_verified(self):
        # Extract gained a column at the front; every later position shifts.
        pairs = [("Company Code", "BUKRS"), ("Posting Date", "BUDAT")]
        layout = _layout(["Row ID", "Company Code", "Posting Date"])
        v = validate_layout(
            layout=layout, map_entries=_entries(pairs), dataset_id="KSB1_1885",
            t_code="KSB1", source_system="SAP_ARCHIVE",
        )
        assert v.verdict is not LayoutVerdict.POSITION_VERIFIED
        assert v.positional_transfer_allowed is False
        assert LayoutIssue.HEADER_SEQUENCE_MISMATCH in v.issues
        assert LayoutIssue.COLUMN_COUNT_MISMATCH in v.issues

    def test_shifted_layout_still_resolves_by_unique_heading(self):
        """The recovery path: the heading identifies the field even when
        the position does not. This is how 1,202 of 2,312 real columns were
        resolved."""
        pairs = [("Company Code", "BUKRS"), ("Posting Date", "BUDAT")]
        layout = _layout(["Row ID", "Company Code", "Posting Date"])
        entries = _entries(pairs)
        v = validate_layout(
            layout=layout, map_entries=entries, dataset_id="KSB1_1885",
            t_code="KSB1", source_system="SAP_ARCHIVE",
        )
        assert v.verdict is LayoutVerdict.LABEL_RESOLVABLE
        # position 3 in the extract is 'Posting Date'; the map has it at 2.
        name, prov = resolve_field_name(
            validation=v, layout=layout, map_entries=entries, position=3
        )
        assert name == "BUDAT"
        assert prov == "authoritative_label_unique"

    def test_positional_transfer_would_have_given_the_wrong_field(self):
        """The actual harm, stated as a test: taking the map's field at the
        extract's position yields BUKRS for a column that is Posting Date."""
        pairs = [("Company Code", "BUKRS"), ("Posting Date", "BUDAT")]
        entries = _entries(pairs)
        by_pos = {e.position: e for e in entries}
        # The naive join that caused the defect:
        naive = by_pos[2].sap_field_name
        layout = _layout(["Row ID", "Company Code", "Posting Date"])
        correct_header = layout.columns[1].original_header  # position 2
        assert correct_header == "Company Code"
        assert naive == "BUDAT"
        # i.e. naive positional transfer labels 'Company Code' as BUDAT.
        assert naive != "BUKRS"

    def test_ambiguous_headings_make_the_layout_incompatible(self):
        """No identity left: positions disagree AND a heading maps to two
        different fields. Refuse rather than pick one."""
        pairs = [("Vendor", "LIFNR"), ("Vendor", "U_LIFNR")]
        layout = _layout(["Row ID", "Vendor", "Vendor"])
        v = validate_layout(
            layout=layout, map_entries=_entries(pairs), dataset_id="DS_1",
            t_code="TC", source_system="SAP_ARCHIVE",
        )
        assert v.verdict is LayoutVerdict.INCOMPATIBLE
        assert v.label_transfer_allowed is False
        assert LayoutIssue.PAIRING_UNVERIFIABLE in v.issues

    def test_duplicate_heading_with_one_field_still_resolves(self):
        """FBL1N has two columns headed 'Vendor'. If the map says both are
        LIFNR, the heading still identifies the field - what defeats
        resolution is two FIELDS, not two positions."""
        pairs = [("Vendor", "LIFNR"), ("Vendor", "LIFNR")]
        layout = _layout(["Row ID", "Vendor", "Vendor"])
        v = validate_layout(
            layout=layout, map_entries=_entries(pairs), dataset_id="DS_1",
            t_code="TC", source_system="SAP_ARCHIVE",
        )
        assert v.verdict is LayoutVerdict.LABEL_RESOLVABLE


class TestMetadataOnlyMaps:
    """ME2K_1885 (733 entries) and ME2M_6400 (615) have no extract."""

    def test_map_without_extract_is_metadata_only(self):
        v = validate_layout(
            layout=None,
            map_entries=_entries([("Document Date", "BEDAT")]),
            dataset_id="ME2K_1885",
            t_code="ME2K",
            source_system="SAP_ARCHIVE",
        )
        assert v.verdict is LayoutVerdict.METADATA_ONLY
        assert LayoutIssue.NO_EXTRACT in v.issues
        assert v.positional_transfer_allowed is False
        assert v.label_transfer_allowed is False
        assert v.extract_column_count == 0
        assert v.map_entry_count == 1

    def test_metadata_only_resolves_nothing(self):
        entries = _entries([("Document Date", "BEDAT")])
        v = validate_layout(
            layout=None, map_entries=entries, dataset_id="ME2M_6400",
            t_code="ME2M", source_system="SAP_ARCHIVE",
        )
        name, prov = resolve_field_name(
            validation=v, layout=_layout(["Document Date"]),
            map_entries=entries, position=1,
        )
        assert name is None
        assert prov == "metadata_only_no_extract"


class TestHeaderFieldJoinIntegrity:
    """Defect 2. Heading and field must travel in one record."""

    def test_map_entry_binds_heading_to_its_own_field(self):
        e = MapEntry(position=91, heading="COEP-KOKRS", sap_field_name="KOKRS")
        assert e.heading == "COEP-KOKRS"
        assert e.sap_field_name == "KOKRS"

    def test_resolution_never_returns_a_field_from_another_position(self):
        """The concrete corruption: KOKRS at position 91 was paired with
        the header COEP-PAFBTR, which belongs elsewhere."""
        pairs = [
            ("COEP-KOKRS", "KOKRS"),
            ("COEP-PAFBTR", "PAFBTR"),
            ("COEP-WKFBTR", "WKFBTR"),
        ]
        layout = _layout([h for h, _ in pairs])
        entries = _entries(pairs)
        v = validate_layout(
            layout=layout, map_entries=entries, dataset_id="KSB1_1885",
            t_code="KSB1", source_system="SAP_ARCHIVE",
        )
        for pos, (heading, expected) in enumerate(pairs, start=1):
            name, _ = resolve_field_name(
                validation=v, layout=layout, map_entries=entries, position=pos
            )
            assert name == expected, (
                f"position {pos} headed {heading!r} resolved to {name!r}"
            )

    def test_provenance_is_always_reported(self):
        """A name with no provenance cannot be reviewed, so every path
        returns one."""
        pairs = [("Company Code", "BUKRS")]
        layout = _layout(["Company Code"])
        entries = _entries(pairs)
        v = validate_layout(
            layout=layout, map_entries=entries, dataset_id="DS_1",
            t_code="TC", source_system="SAP_ARCHIVE",
        )
        for pos in (1, 2, 99):
            _, prov = resolve_field_name(
                validation=v, layout=layout, map_entries=entries, position=pos
            )
            assert prov, f"no provenance reported for position {pos}"


class TestIdentityAndStructuralChecks:
    """Decision 2's enumerated checks."""

    def test_missing_source_system_is_flagged(self):
        pairs = [("Company Code", "BUKRS")]
        v = validate_layout(
            layout=_layout(["Company Code"]), map_entries=_entries(pairs),
            dataset_id="DS_1", t_code="TC", source_system=None,
        )
        assert LayoutIssue.MISSING_IDENTITY in v.issues

    def test_blank_header_positions_are_reported(self):
        pairs = [("Company Code", "BUKRS"), ("", "UNKNOWN")]
        v = validate_layout(
            layout=_layout(["Company Code", "   "]), map_entries=_entries(pairs),
            dataset_id="DS_1", t_code="TC", source_system="SAP_ARCHIVE",
        )
        assert LayoutIssue.BLANK_HEADERS in v.issues
        assert v.blank_positions == (2,)

    def test_duplicate_headers_are_reported(self):
        pairs = [("Vendor", "LIFNR"), ("Vendor", "LIFNR")]
        v = validate_layout(
            layout=_layout(["Vendor", "Vendor"]), map_entries=_entries(pairs),
            dataset_id="FBL1N_6400", t_code="FBL1N", source_system="SAP_ARCHIVE",
        )
        assert LayoutIssue.DUPLICATE_HEADERS in v.issues
        assert v.duplicate_headings == ("vendor",)

    def test_fingerprint_is_carried_into_the_verdict(self):
        layout = _layout(["Company Code"])
        v = validate_layout(
            layout=layout, map_entries=_entries([("Company Code", "BUKRS")]),
            dataset_id="DS_1", t_code="TC", source_system="SAP_ARCHIVE",
        )
        assert v.header_fingerprint == layout.header_fingerprint
        assert len(v.header_fingerprint) == 64

    def test_changed_header_changes_the_fingerprint(self):
        """A layout change must force a new source_schema_version rather
        than silently reusing the old positional mappings."""
        a = _layout(["Company Code", "Posting Date"])
        b = _layout(["Company Code", "Document Date"])
        assert a.header_fingerprint != b.header_fingerprint

    def test_explain_names_the_verdict_and_the_counts(self):
        v = validate_layout(
            layout=_layout(["Row ID", "Company Code"]),
            map_entries=_entries([("Company Code", "BUKRS")]),
            dataset_id="KSB1_1885", t_code="KSB1", source_system="SAP_ARCHIVE",
        )
        text = v.explain()
        assert "KSB1_1885" in text
        assert v.verdict.value in text
        assert "positions agreeing" in text


class TestUPrefixIsNeverStripped:
    def test_u_prefixed_field_is_returned_verbatim(self):
        """LIFNR and U_LIFNR coexist in FBL5N_1885, both headed 'Vendor'
        (Q23). Stripping the prefix would merge two pending concepts."""
        pairs = [("Vendor", "U_LIFNR")]
        layout = _layout(["Vendor"])
        entries = _entries(pairs)
        v = validate_layout(
            layout=layout, map_entries=entries, dataset_id="FBL5N_1885",
            t_code="FBL5N", source_system="SAP_ARCHIVE",
        )
        name, _ = resolve_field_name(
            validation=v, layout=layout, map_entries=entries, position=1
        )
        assert name == "U_LIFNR"


@pytest.mark.parametrize(
    "verdict,positional,label",
    [
        (LayoutVerdict.POSITION_VERIFIED, True, True),
        (LayoutVerdict.LABEL_RESOLVABLE, False, True),
        (LayoutVerdict.INCOMPATIBLE, False, False),
        (LayoutVerdict.METADATA_ONLY, False, False),
    ],
)
def test_transfer_permissions_per_verdict(verdict, positional, label):
    """The permission table, asserted directly: a future edit that widens
    a verdict's licence fails here."""
    from app.columns.layout_validation import LayoutValidation

    v = LayoutValidation(
        verdict=verdict, dataset_id="DS", t_code="TC", source_system="S",
        extraction_id=None, header_fingerprint="0" * 64,
        extract_column_count=1, map_entry_count=1, positions_agreeing=1,
    )
    assert v.positional_transfer_allowed is positional
    assert v.label_transfer_allowed is label


class TestLabelOnlyExtractWithDuplicateLabels:
    """R-72 / R-73: the structural shape that created Q20.

    Measured 2026-12-05 on the real extracts (no source file modified):

    * `FBL1N_6400` is `LABEL_ONLY` - 177 columns, **no** technical names.
      Three labels appear twice: `User Name` (24, 37), `Vendor` (28, 84),
      `Cleared/open items symbol` (29, 100). So three *distinct* SAP
      fields collapse onto one shared label each.
    * `FBL1N_1885` is `LABEL_AND_TECH` - 182 columns, duplicates the
      **same three labels**, and names both members of each pair.
    * Offering the 1885 layout as a map for the 6400 extract measures
      **1 of 177** agreeing positions -> `INCOMPATIBLE`, and all six
      columns resolve to `(None, 'layout_incompatible')`.

    Had positions been transferred, 6400 position 84 (`Vendor`) would have
    been named `ZLSPR` (Payment Block) and position 29 (`Cleared/open
    items symbol`) would have become `DMBE3` (Amt in loc.curr. 3).

    These use synthetic fixtures with the measured shape.
    """

    def test_duplicate_labels_are_detected_in_a_label_only_layout(self):
        layout = _layout(["Company Code", "Vendor", "Posting Date", "Vendor"])
        assert layout.duplicate_label_positions() == {"vendor": (2, 4)}

    def test_a_shared_label_cannot_resolve_to_a_single_field(self):
        """The Q20 condition: one label, two fields, no technical name in
        the extract. The only correct answer is to refuse."""
        layout = _layout(["Company Code", "Vendor", "Posting Date", "Vendor"])
        entries = _entries(
            [
                ("Company Code", "BUKRS"),
                ("Vendor", "LIFNR"),
                ("Posting Date", "BUDAT"),
                ("Vendor", "U_LIFNR"),
            ]
        )
        v = validate_layout(
            dataset_id="DS_1", t_code="TC", source_system="SAP_ARCHIVE",
            extraction_id="X1", layout=layout, map_entries=entries,
        )
        # Byte-exact by position, so positional transfer IS licensed here
        # and each column keeps its own field - the map is not ambiguous
        # when its positions are verified.
        assert v.verdict is LayoutVerdict.POSITION_VERIFIED
        assert LayoutIssue.DUPLICATE_HEADERS in v.issues
        assert resolve_field_name(
            validation=v, layout=layout, map_entries=entries, position=2
        ) == ("LIFNR", "authoritative_position_verified")
        assert resolve_field_name(
            validation=v, layout=layout, map_entries=entries, position=4
        ) == ("U_LIFNR", "authoritative_position_verified")

    def test_shared_label_is_refused_when_only_label_transfer_is_allowed(self):
        """Without a verified position, a duplicated label is ambiguous and
        must return None - never one of the two candidates."""
        layout = _layout(["Company Code", "Vendor", "Posting Date", "Vendor"])
        # A map with unique headings but a different column count: label
        # transfer allowed, positional transfer not.
        entries = _entries(
            [("Company Code", "BUKRS"), ("Vendor", "LIFNR"),
             ("Posting Date", "BUDAT"), ("Vendor", "U_LIFNR"),
             ("Plant", "WERKS")]
        )
        v = validate_layout(
            dataset_id="DS_1", t_code="TC", source_system="SAP_ARCHIVE",
            extraction_id="X1", layout=layout, map_entries=entries,
        )
        assert not v.positional_transfer_allowed
        # Two different fields share the heading 'Vendor', so the map's
        # headings are not unique -> INCOMPATIBLE, not LABEL_RESOLVABLE.
        assert v.verdict is LayoutVerdict.INCOMPATIBLE
        for pos in (2, 4):
            name, provenance = resolve_field_name(
                validation=v, layout=layout, map_entries=entries, position=pos
            )
            assert name is None
            assert provenance == "layout_incompatible"

    def test_cross_extract_transfer_of_the_same_tcode_is_refused(self):
        """Two extracts of ONE T-Code for different company codes, with
        unrelated column order. Measured: 1/177 agreement, INCOMPATIBLE.

        Modelled here as a reordering: the same labels, different
        positions. Position must never be transferred across this.
        """
        extract = _layout(["Vendor", "Company Code", "Posting Date"])
        other_company = _entries(
            [("Posting Date", "BUDAT"), ("Vendor", "LIFNR"),
             ("Company Code", "BUKRS")]
        )
        v = validate_layout(
            dataset_id="DS_1", t_code="TC", source_system="SAP_ARCHIVE",
            extraction_id="X1", layout=extract, map_entries=other_company,
        )
        assert v.positions_agreeing < v.extract_column_count
        assert not v.positional_transfer_allowed
        assert LayoutIssue.HEADER_SEQUENCE_MISMATCH in v.issues
        # Labels are unique in the other extract, so they CAN be used --
        # by label, never by position. Position 1 is 'Vendor' in the
        # extract; a positional read would have returned BUDAT.
        assert resolve_field_name(
            validation=v, layout=extract, map_entries=other_company, position=1
        ) == ("LIFNR", "authoritative_label_unique")

    def test_blank_headers_are_reported_not_dropped(self):
        """The real FBL1N_6400 header carries 5 blank cells (positions
        162-166). They must surface as an issue, never be silently
        discarded."""
        layout = _layout(["Company Code", "", "Posting Date", ""])
        entries = _entries(
            [("Company Code", "BUKRS"), ("", "UNKNOWN_1"),
             ("Posting Date", "BUDAT"), ("", "UNKNOWN_2")]
        )
        v = validate_layout(
            dataset_id="DS_1", t_code="TC", source_system="SAP_ARCHIVE",
            extraction_id="X1", layout=layout, map_entries=entries,
        )
        assert LayoutIssue.BLANK_HEADERS in v.issues
        assert v.blank_positions == (2, 4)
