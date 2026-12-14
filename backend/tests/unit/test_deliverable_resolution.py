"""Resolving a map to the file it describes, by HEADER not by name.

Every test here exists because a name- or size-based heuristic gave a
plausible WRONG answer on the real archive (measured 2026-12-06):

    claimed              truth   cause
    FBL1N_1885  16 cols    182   largest-file heuristic hit a log file
    FBL5N      179 cols    177   picked the BSID/BSAD table dump, not
                                 the deliverable, from one folder
    KSB1_6400    1 col     139   `,` vs `\t` only; the file is `;`
    MKVZ/VCUST "no extract file"  complete; `.xlsx` never scanned

Three of those were reported as findings before being re-measured, so
these tests are about not repeating that.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

from app.columns.deliverable_resolution import (
    CANDIDATE_SUFFIXES,
    ResolutionOutcome,
    candidate_files,
    resolve_deliverable,
)
from app.columns.layout_validation import MapEntry


def _entries(*headings: str, tech: tuple[str, ...] | None = None):
    techs = tech or tuple("" for _ in headings)
    return tuple(
        MapEntry(position=i, heading=h, sap_field_name=t)
        for i, (h, t) in enumerate(zip(headings, techs, strict=True), start=1)
    )


def _write(path: Path, header: str) -> Path:
    path.write_text(header + "\nrow,of,data\n", encoding="utf-8")
    return path


class TestItResolvesByHeaderNotByName:
    def test_a_label_only_header_resolves(self, tmp_path):
        _write(tmp_path / "anything.csv", "Company Code;Plant;Posting Date")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("Company Code", "Plant", "Posting Date"),
            search_root=tmp_path,
        )
        assert r.outcome is ResolutionOutcome.RESOLVED
        assert r.positional_transfer_allowed
        assert r.matches[0].column_count == 3

    def test_a_label_and_tech_header_resolves(self, tmp_path):
        """The map holds the BARE label while the file spells
        `Label (TECH)`. Measured: `MKVZ_6400_LFA1.csv` agreed at all
        187 positions on BOTH heading and technical name, yet scored
        **0 of 187** and was called INCOMPATIBLE, because
        `validate_layout` compares against the RAW header cell."""
        _write(tmp_path / "x.csv",
               "Vendor (LIFNR);Country (LAND1);City (ORT01)")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("Vendor", "Country", "City",
                                 tech=("LIFNR", "LAND1", "ORT01")),
            search_root=tmp_path,
        )
        assert r.outcome is ResolutionOutcome.RESOLVED, r.explain()

    def test_a_label_only_file_whose_map_knows_tech_still_resolves(
        self, tmp_path
    ):
        """Pins a REGRESSION I caused. `ME2K_1885` is `LABEL_ONLY` and
        its bare headings already agreed 733 of 733 - but 11 of its 733
        columns happen to expose a technical name, so a first version
        that rewrote any heading whose tech name matched broke ~10
        positions and lost a previously-resolving dataset.

        The reconstruction must apply only where the DELIVERED notation
        really is `Label (TECH)`."""
        _write(tmp_path / "x.csv", "Document Date;Cost Center;Short Text")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("Document Date", "Cost Center",
                                 "Short Text",
                                 tech=("BEDAT", "KOSTL", "TXZ01")),
            search_root=tmp_path,
        )
        assert r.outcome is ResolutionOutcome.RESOLVED, r.explain()

    def test_a_semicolon_file_is_not_read_as_one_column(self, tmp_path):
        """The KSB1_6400 defect: 139 semicolon-separated columns read
        as 1 because only `,` and `\t` were compared."""
        header = ";".join(f"Col {i} (F{i:03d})" for i in range(139))
        _write(tmp_path / "semi.csv", header)
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries(
                *[f"Col {i}" for i in range(139)],
                tech=tuple(f"F{i:03d}" for i in range(139))),
            search_root=tmp_path,
        )
        assert r.outcome is ResolutionOutcome.RESOLVED
        assert r.matches[0].column_count == 139


class TestItRefusesRatherThanGuesses:
    def test_a_near_miss_resolves_to_NOTHING(self, tmp_path):
        """One column short is not a match. Measured precedent:
        `ME2M_6400`'s map describes 695 columns and its deliverables
        carry 615 - that gap is the finding, not something to round
        away, and a 'closest match' rule would hide it."""
        _write(tmp_path / "x.csv", "Company Code;Plant")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("Company Code", "Plant", "Posting Date"),
            search_root=tmp_path,
        )
        assert r.outcome is ResolutionOutcome.NO_POSITIONAL_MATCH
        assert r.matches == ()
        assert not r.positional_transfer_allowed

    def test_the_widths_seen_are_reported_so_a_gap_is_diagnosable(
        self, tmp_path
    ):
        _write(tmp_path / "a.csv", "One;Two")
        _write(tmp_path / "b.csv", "One;Two;Three;Four")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("One", "Two", "Three"),
            search_root=tmp_path,
        )
        assert r.widths_seen == (2, 4)
        assert "none equals the map's 3" in r.explain()

    def test_right_width_but_wrong_headings_is_not_a_match(self, tmp_path):
        """Width agreement alone is what a size heuristic sees. It is
        not evidence: the FBL5N folder holds a 177-column deliverable
        and a 179-column table dump describing the SAME 830 records."""
        _write(tmp_path / "x.csv", "Alpha;Beta;Gamma")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("Company Code", "Plant", "Posting Date"),
            search_root=tmp_path,
        )
        assert r.outcome is ResolutionOutcome.NO_POSITIONAL_MATCH

    def test_an_empty_map_cannot_match_anything(self, tmp_path):
        """A map with no entries would otherwise 'agree' with a
        zero-width file, which is the vacuous-pass shape."""
        _write(tmp_path / "x.csv", "One;Two")
        r = resolve_deliverable(
            dataset_id="D", t_code="T", map_entries=(),
            search_root=tmp_path,
        )
        assert r.outcome is ResolutionOutcome.EMPTY_MAP
        assert not r.positional_transfer_allowed

    def test_a_directory_with_no_delimited_file(self, tmp_path):
        (tmp_path / "notes.md").write_text("nothing here", encoding="utf-8")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("One"), search_root=tmp_path,
        )
        assert r.outcome is ResolutionOutcome.NO_CANDIDATE_FILE

    def test_a_missing_directory_is_not_an_exception(self, tmp_path):
        r = resolve_deliverable(
            dataset_id="D", t_code="T", map_entries=_entries("One"),
            search_root=tmp_path / "does_not_exist",
        )
        assert r.outcome is ResolutionOutcome.NO_CANDIDATE_FILE


class TestEveryMatchIsReturned:
    def test_all_files_sharing_the_layout_are_returned(self, tmp_path):
        """A map list legitimately spans many files. Measured:
        `KSB1_6400` resolves to **60 monthly files** sharing one
        fingerprint and `ME2M_6400` to 64 yearly ones. Returning only
        the first would silently drop the rest - the defect class that
        discarded 6,328,349 real rows once."""
        for year in (2019, 2020, 2021):
            _write(tmp_path / f"part_{year}.csv", "Company Code;Plant")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("Company Code", "Plant"),
            search_root=tmp_path,
        )
        assert len(r.matches) == 3
        prints = {m.header_fingerprint for m in r.matches}
        assert len(prints) == 1, "same layout must share one fingerprint"

    def test_the_result_is_reproducible(self, tmp_path):
        """An unordered walk would make the first match arbitrary, and
        a result that changes between runs cannot be cited as
        evidence."""
        for name in ("z.csv", "a.csv", "m.csv"):
            _write(tmp_path / name, "One;Two")
        order = [
            tuple(m.path.name for m in resolve_deliverable(
                dataset_id="D", t_code="T",
                map_entries=_entries("One", "Two"),
                search_root=tmp_path).matches)
            for _ in range(3)
        ]
        assert order[0] == order[1] == order[2] == ("a.csv", "m.csv", "z.csv")


class TestBinaryAndNoiseAreNotCandidates:
    def test_xlsx_is_not_a_candidate_suffix(self):
        """Measured: reading a workbook as text returned 2 columns with
        no error, and every sheet of both measured workbooks has an
        equivalent per-list CSV - so excluding it loses nothing."""
        assert ".xlsx" not in CANDIDATE_SUFFIXES
        assert ".csv" in CANDIDATE_SUFFIXES
        assert ".txt" in CANDIDATE_SUFFIXES

    def test_a_zip_named_csv_is_counted_unreadable_not_matched(
        self, tmp_path
    ):
        """Detection is by CONTENT. A renamed workbook must not become
        a match, and must not crash the search either."""
        bad = tmp_path / "looks_real.csv"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("sheet.xml", "<x/>" * 40)
        _write(tmp_path / "real.csv", "One;Two")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("One", "Two"), search_root=tmp_path,
        )
        assert r.files_unreadable == 1
        assert [m.path.name for m in r.matches] == ["real.csv"]

    def test_noise_directories_are_skipped(self, tmp_path):
        """`logs/` and `_superseded/` are excluded to BOUND the search.
        A file that slipped through would still have to agree at every
        position, so this can only make the search slower, never
        wronger - the asymmetry is the point."""
        (tmp_path / "logs").mkdir()
        _write(tmp_path / "logs" / "run.csv", "One;Two")
        _write(tmp_path / "real.csv", "One;Two")
        assert [p.name for p in candidate_files(tmp_path)] == ["real.csv"]

    def test_an_empty_file_is_not_a_candidate(self, tmp_path):
        """The size floor is deliberately tiny (3 bytes).

        A larger floor looks prudent and protects against nothing:
        measured, the smallest `.csv` in the three narrowest T-Code
        directories is **265 bytes**, and the narrowest real deliverable
        header (`VCUST_6400_ADR6.csv`, 15 columns) is longer than that
        by itself. A 64-byte floor excluded only test fixtures while
        every real file sailed past - a guard that never fires on real
        data constrains the tests, not the data.

        A stub is excluded by the POSITIONAL match instead, which no
        plausible file size can satisfy."""
        (tmp_path / "empty.csv").write_text("", encoding="utf-8")
        assert candidate_files(tmp_path) == []

    def test_a_two_column_fixture_IS_a_candidate(self, tmp_path):
        """Both directions: the floor must not exclude a real header."""
        (tmp_path / "small.csv").write_text("a;b\n1;2\n", encoding="utf-8")
        assert [p.name for p in candidate_files(tmp_path)] == ["small.csv"]


class TestResolutionIsLayoutProofOnly:
    def test_a_duplicate_label_still_resolves_POSITIONALLY(self, tmp_path):
        """A duplicate heading does NOT block positional resolution,
        and that is correct.

        My first version of this test asserted the opposite and failed.
        `LayoutVerdict.POSITION_VERIFIED` is defined as *"map and
        extract agree at every POSITION"* - a repeated label is
        irrelevant when identity comes from the position, which is
        exactly why ME2N_6400's three `item_category` columns are
        resolvable while FBL1N_6400's `Vendor` pair is not (that one is
        `LABEL_ONLY` with no verified map).

        So the validator was right and the test was wrong. Kept, with
        the correct assertion, because the next reader will have the
        same wrong intuition."""
        _write(tmp_path / "x.csv", "Vendor;Vendor;Plant")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("Vendor", "Vendor", "Plant"),
            search_root=tmp_path,
        )
        assert r.positional_transfer_allowed

    def test_resolution_is_not_approval_of_any_business_meaning(
        self, tmp_path
    ):
        """What resolution does NOT confer.

        `LIFNR`/`U_LIFNR` stays PENDING however exactly a header
        agrees: a resolved layout says where a column IS, never what it
        MEANS. This module therefore exposes no mapping, no business
        name and no approval - only a path, a width and a fingerprint."""
        _write(tmp_path / "x.csv", "Vendor;Plant")
        r = resolve_deliverable(
            dataset_id="D", t_code="T",
            map_entries=_entries("Vendor", "Plant"), search_root=tmp_path,
        )
        match = r.matches[0]
        assert not hasattr(match, "business_column_id")
        assert not hasattr(match, "mapping")
        assert not hasattr(match, "approved")
        assert set(vars(match)) == {
            "path", "layout", "column_count", "header_fingerprint",
        }

    def test_explain_names_the_outcome_and_the_counts(self, tmp_path):
        _write(tmp_path / "x.csv", "One;Two")
        r = resolve_deliverable(
            dataset_id="KSB1_6400", t_code="KSB1",
            map_entries=_entries("One", "Two"), search_root=tmp_path,
        )
        text = r.explain()
        assert "KSB1_6400" in text and "RESOLVED" in text
        assert "2 entries" in text
