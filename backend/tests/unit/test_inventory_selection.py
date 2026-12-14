"""Wave B4 selection: the refusals matter more than the choices.

Every test here is built from a collision MEASURED in the real archive on
2026-12-05, because a selection rule tested only against invented inputs
proves nothing about this delivery.

The emphasis is deliberate. A rule that picks a member is easy; the whole
risk in Wave B4 is a rule that picks confidently when it should decline.
`"Do not assume identical filenames imply identical content."`
"""
from __future__ import annotations

import pytest

from app.inventory.records import AuthoritativeStatus
from app.inventory.selection import (
    EXCEL_ROW_CEILING,
    Candidate,
    CollisionKind,
    FormatTwinEvidence,
    classify_collision,
    group_by_stem,
    resolve,
    resolve_all,
)

KE5Z = "KE5Z_6400/KE5Z_6400/KE5Z_6400_20090701_20190331"


def _ke5z_pair(fy: str = "FY2017", *, same_hash: bool = False):
    """The measured overlay pair: IDENTICAL size, different content."""
    size = 4_787_841_234
    return [
        Candidate(
            f"{KE5Z}/deliverables/csv/KE5Z_final_{fy}.csv",
            f"KE5Z_final_{fy}.csv", size, sha256="a" * 64,
        ),
        Candidate(
            f"{KE5Z}/deliverables_corrected/csv/KE5Z_final_{fy}.csv",
            f"KE5Z_final_{fy}.csv", size,
            sha256="a" * 64 if same_hash else "b" * 64,
        ),
    ]


class TestTheCorrectionOverlayWins:
    """Measured: all six KE5Z pairs differ, at identical byte length."""

    def test_the_corrected_member_is_authoritative(self) -> None:
        res = resolve(_ke5z_pair())
        assert res.kind is CollisionKind.CORRECTION_OVERLAY
        assert res.authoritative is not None
        assert "deliverables_corrected" in res.authoritative.relative_path

    def test_the_primary_is_superseded_not_deleted(self) -> None:
        """`"Do not delete duplicate, temporary or superseded source
        files."` So the primary must still be PRESENT in the result."""
        res = resolve(_ke5z_pair())
        assert len(res.superseded) == 1
        assert "deliverables/csv" in res.superseded[0].relative_path
        assert "never deleted" in res.reason

    def test_identical_size_does_not_defeat_the_rule(self) -> None:
        """The decisive measured fact: both members are the SAME size.

        Any rule that chose by size would have had nothing to go on, and a
        rule that chose the larger file would have failed outright.
        """
        pair = _ke5z_pair()
        assert pair[0].size_bytes == pair[1].size_bytes
        assert resolve(pair).resolved

    def test_a_byte_identical_overlay_is_refused(self) -> None:
        """If the overlay changes nothing, the premise is wrong.

        Measured reality is that all six DIFFER. Were a future delivery to
        ship an overlay identical to its primary, picking either member
        would hide that the documented correction never happened.
        """
        res = resolve(_ke5z_pair(same_hash=True))
        assert not res.resolved
        assert res.status is AuthoritativeStatus.UNDETERMINED
        assert res.blocks_import
        assert "BYTE-IDENTICAL" in res.reason

    def test_two_corrected_members_are_refused(self) -> None:
        pair = _ke5z_pair()
        extra = Candidate(
            f"{KE5Z}/deliverables_corrected/csv2/KE5Z_final_FY2017.csv",
            "KE5Z_final_FY2017.csv", 1, sha256="c" * 64,
        )
        res = resolve([*pair, extra])
        assert not res.resolved
        assert res.blocks_import


def _format_twin(text_rows: int | None, excel_rows: int | None):
    """MEASURED: job1021_MB51 - .txt 110,970 lines, .XLSX 110,970 rows."""
    base = "MB51_6400/MB51_6400_Jul2009-Mar2024/4_SAP_original_exports"
    return [
        Candidate(f"{base}/job1021_MB51.txt", "job1021_MB51.txt",
                  30_786_000, row_count=text_rows),
        Candidate(f"{base}/job1021_MB51.XLSX", "job1021_MB51.XLSX",
                  26_120_000, row_count=excel_rows),
    ]


class TestFormatTwins:
    """Same job, two SAP download formats, identical row counts."""

    def test_it_is_recognised_as_a_format_twin(self) -> None:
        assert (
            classify_collision(_format_twin(110_970, 110_970))
            is CollisionKind.FORMAT_TWIN
        )

    def test_matching_row_counts_resolve_to_the_excel_member(self) -> None:
        """Not because Excel is nicer - because it was MEASURED not to
        coerce leading zeros (652/652 preserved) and cannot suffer the TAB
        collision that cost 88 KE5Z values."""
        res = resolve(_format_twin(110_970, 110_970))
        assert res.resolved
        assert res.authoritative is not None
        assert res.authoritative.extension == ".xlsx"
        assert "110,970" in res.reason

    def test_unverified_row_counts_are_refused(self) -> None:
        """The most important test in this file.

        Both members exist and look like twins. Without VERIFIED row counts
        the .xlsx could be a truncated rendering, and a short import
        produces plausible wrong totals - the failure mode this project
        cares about most. So it must refuse.
        """
        res = resolve(_format_twin(None, None))
        assert not res.resolved
        assert res.blocks_import
        assert "not verified" in res.reason

    def test_one_sided_row_count_is_still_refused(self) -> None:
        res = resolve(_format_twin(110_970, None))
        assert not res.resolved
        assert res.blocks_import

    def test_disagreeing_row_counts_are_refused_outright(self) -> None:
        """Not twins at all. Neither may be chosen by rule."""
        res = resolve(_format_twin(110_970, 110_969))
        assert not res.resolved
        assert res.blocks_import
        assert "row counts disagree" in res.reason

    def test_an_excel_member_at_the_ceiling_is_presumed_truncated(
        self,
    ) -> None:
        res = resolve(_format_twin(2_000_000, EXCEL_ROW_CEILING))
        assert not res.resolved
        assert res.blocks_import
        assert "truncated" in res.reason

    def test_the_ceiling_is_excels_real_limit(self) -> None:
        """Q21 respects 1,048,576 absolutely. A wrong constant here would
        let a truncated workbook pass as complete."""
        assert EXCEL_ROW_CEILING == 1_048_576


class TestExtensionTwinsStayUndeterminedWithoutCounts:
    """MEASURED: FBL1N_6400 publishes the same stem as .csv (890.00 MiB)
    and .xlsx (859.99 MiB) in one directory.

    The .csv is the 1,392,252-row extract. That EXCEEDS Excel's ceiling, so
    the .xlsx cannot be a complete rendering of it - which is exactly why
    this kind must not be auto-resolved.
    """

    def _pair(self, csv_rows=None, xlsx_rows=None):
        return [
            Candidate("FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv",
                      "FBL1N_6400_2009-07-01_2024-03-31.csv",
                      933_232_640, row_count=csv_rows),
            Candidate("FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.xlsx",
                      "FBL1N_6400_2009-07-01_2024-03-31.xlsx",
                      901_775_360, row_count=xlsx_rows),
        ]

    def test_it_is_an_extension_twin(self) -> None:
        assert (
            classify_collision(self._pair()) is CollisionKind.EXTENSION_TWIN
        )

    def test_unverified_counts_block_the_dataset(self) -> None:
        res = resolve(self._pair())
        assert not res.resolved
        assert res.blocks_import
        assert res.status is AuthoritativeStatus.UNDETERMINED

    def test_the_real_fbl1n_row_count_exposes_the_xlsx_as_truncated(
        self,
    ) -> None:
        """1,392,252 rows cannot fit in a worksheet. If a future count
        claimed the .xlsx held them all, the claim would be impossible."""
        res = resolve(self._pair(csv_rows=1_392_252,
                                 xlsx_rows=EXCEL_ROW_CEILING))
        assert not res.resolved
        assert "truncated" in res.reason

    def test_verified_equal_counts_choose_the_text_member(self) -> None:
        """A small dataset where both really are complete: the delivered
        text extract is the authoritative one."""
        res = resolve(self._pair(csv_rows=40_734, xlsx_rows=40_734))
        assert res.resolved
        assert res.authoritative is not None
        assert res.authoritative.extension == ".csv"


class TestWorkCopiesNeverWin:
    """MEASURED FBL1N@1885: deliverables/csv 11.47 MiB vs work/ 7.41 MiB.

    The sizes differ by a third, so they are NOT interchangeable, and the
    work copy is an intermediate.
    """

    def _pair(self):
        b = "FBL1N_1885/FBL1N_1885_20100401_20240331"
        return [
            Candidate(f"{b}/deliverables/csv/FBL1N_final_dataset.csv",
                      "FBL1N_final_dataset.csv", 12_026_000),
            Candidate(f"{b}/work/FBL1N_final_dataset.tsv",
                      "FBL1N_final_dataset.tsv", 7_770_000),
        ]

    def test_the_deliverable_is_authoritative(self) -> None:
        res = resolve(self._pair())
        assert res.kind is CollisionKind.WORK_COPY_TWIN
        assert res.authoritative is not None
        assert "deliverables" in res.authoritative.relative_path

    def test_the_work_copy_is_kept_as_provenance(self) -> None:
        res = resolve(self._pair())
        assert res.status is AuthoritativeStatus.COMPLEMENTARY
        assert len(res.superseded) == 1
        assert "work/" in res.superseded[0].relative_path

    def test_the_larger_file_is_not_chosen_merely_for_being_larger(
        self,
    ) -> None:
        """Here the deliverable happens to be larger. Invert the sizes and
        the deliverable must STILL win, or the rule is really a size rule
        wearing a structural label.
        """
        b = "FBL1N_1885/FBL1N_1885_20100401_20240331"
        inverted = [
            Candidate(f"{b}/deliverables/csv/x.csv", "x.csv", 1_000),
            Candidate(f"{b}/work/x.tsv", "x.tsv", 9_999_999),
        ]
        res = resolve(inverted)
        assert res.authoritative is not None
        assert "deliverables" in res.authoritative.relative_path


class TestUnexplainedCollisionsBlockRatherThanGuess:
    def test_a_stem_with_no_rule_is_refused(self) -> None:
        res = resolve([
            Candidate("ME80FN_6400/a/report.csv", "report.csv", 10),
            Candidate("ME80FN_6400/b/report.csv", "report.csv", 20),
        ])
        assert res.kind is CollisionKind.UNEXPLAINED
        assert not res.resolved
        assert res.blocks_import
        assert "guess" in res.reason

    def test_a_lone_candidate_is_authoritative_without_ceremony(
        self,
    ) -> None:
        res = resolve([
            Candidate("KSB1_6400/only.csv", "only.csv", 10)
        ])
        assert res.resolved
        assert res.superseded == ()

    def test_a_collision_needs_two_candidates(self) -> None:
        with pytest.raises(ValueError, match="at least two"):
            classify_collision([Candidate("a/x.csv", "x.csv", 1)])


class TestNothingHereDeduplicatesBusinessRecords:
    """`"Do not deduplicate legitimate business records solely because
    their values are identical."`

    This module decides between FILES. It must have no notion of a row.
    """

    def test_the_module_exposes_no_row_level_deduplication(self) -> None:
        import app.inventory.selection as sel

        names = [n for n in dir(sel) if not n.startswith("_")]
        for n in names:
            low = n.lower()
            assert "dedup" not in low, f"{n} suggests row deduplication"

    def test_a_hash_is_used_only_to_prove_files_differ(self) -> None:
        """Two files with the same hash is a FILE fact. The resolution must
        never describe it as a duplicate business record."""
        res = resolve(_ke5z_pair(same_hash=True))
        assert "record" not in res.reason.lower()

    def test_identical_sizes_are_never_called_duplicates(self) -> None:
        res = resolve(_ke5z_pair())
        assert "duplicate" not in res.reason.lower()


class TestGroupingAndBatchResolution:
    def test_stems_group_case_insensitively(self) -> None:
        """Case folding still applies; the key is now run-scoped, so these
        two (both with no run directory) share the key `-::job1_mb51`."""
        g = group_by_stem([
            Candidate("a/JOB1_MB51.TXT", "JOB1_MB51.TXT", 1),
            Candidate("a/job1_mb51.xlsx", "job1_mb51.xlsx", 2),
        ])
        assert list(g) == ["-::job1_mb51"]
        assert len(g["-::job1_mb51"]) == 2

    def test_resolve_all_is_deterministic(self) -> None:
        cands = [
            *_ke5z_pair("FY2012"),
            *_format_twin(10, 10),
        ]
        first = [r.stem for r in resolve_all(cands)]
        second = [r.stem for r in resolve_all(list(reversed(cands)))]
        # Order is stable regardless of input order. It follows the
        # run-scoped selection key, not the bare stem, so `sorted(first)`
        # is NOT the expected order - asserting that would be asserting
        # the pre-fix grouping.
        assert first == second
        assert len(first) == 2
        assert set(first) == {"ke5z_final_fy2012", "job1021_mb51"}

    def test_every_resolution_explains_itself(self) -> None:
        for res in resolve_all([*_ke5z_pair(), *_format_twin(None, None)]):
            assert len(res.reason) > 30, res


class TestFormatTwinEvidenceIsInspectable:
    """A selection rule nobody can examine is one nobody can audit."""

    def test_the_assessment_is_a_pure_function_of_the_counts(self) -> None:
        t = Candidate("a/x.txt", "x.txt", 1, row_count=500)
        x = Candidate("a/x.xlsx", "x.xlsx", 1, row_count=500)
        ok, why = FormatTwinEvidence(text=t, excel=x).assess()
        assert ok
        assert "500" in why

    def test_it_reports_why_it_declined(self) -> None:
        t = Candidate("a/x.txt", "x.txt", 1, row_count=500)
        x = Candidate("a/x.xlsx", "x.xlsx", 1)
        ok, why = FormatTwinEvidence(text=t, excel=x).assess()
        assert not ok
        assert "ceiling" in why


class TestExtractionRunsAreNeverResolvedAgainstEachOther:
    """A real defect this module had, found by running it on the archive.

    MEASURED 2026-12-05: `KE5Z_final_FY2019.csv` exists in THREE places -
    twice in run 1 (primary + corrected, 3.157 GiB each) and once in run 2
    (3.320 GiB). Grouping by bare stem put all three in one overlay group,
    the overlay rule picked run 1's corrected file, and run 2's FY2019 was
    marked superseded.

    That silently discards 6,328,349 rows - the Apr-Sep 2019 half of a
    fiscal year split by the 31.03.2019 extraction boundary, which ADR-024
    establishes is NOT a duplicate.

    The owner instruction warns against concatenating overlapping runs
    blindly. Deduplicating across them blindly is the same error inverted,
    and it destroys data instead of doubling it.
    """

    RUN1 = "KE5Z_6400/KE5Z_6400/KE5Z_6400_20090701_20190331"
    RUN2 = "KE5Z_6400/KE5Z_6400/KE5Z_6400_20190401_20240331"

    def _fy2019_all_three(self) -> list[Candidate]:
        n = "KE5Z_final_FY2019.csv"
        return [
            Candidate(f"{self.RUN1}/deliverables/csv/{n}", n,
                      3_389_000_000, sha256="a" * 64),
            Candidate(f"{self.RUN1}/deliverables_corrected/csv/{n}", n,
                      3_389_000_000, sha256="b" * 64),
            Candidate(f"{self.RUN2}/deliverables/csv/{n}", n,
                      3_564_000_000, sha256="c" * 64),
        ]

    def test_the_run_is_identified_from_the_path(self) -> None:
        c = self._fy2019_all_three()
        assert c[0].run == "ke5z_6400_20090701_20190331"
        assert c[2].run == "ke5z_6400_20190401_20240331"
        assert c[0].run != c[2].run

    def test_the_three_files_form_two_groups_not_one(self) -> None:
        """The fix, at the level where it matters."""
        groups = group_by_stem(self._fy2019_all_three())
        assert len(groups) == 2, groups
        sizes = sorted(len(v) for v in groups.values())
        assert sizes == [1, 2]

    def test_run2_fy2019_is_never_superseded(self) -> None:
        """The regression. Run 2's FY2019 must survive selection.

        Without the run scoping this assertion fails: run 2's file appears
        in `superseded` and 6,328,349 rows vanish.
        """
        kept, dropped = [], []
        for res in resolve_all(self._fy2019_all_three()):
            if res.authoritative is not None:
                kept.append(res.authoritative.relative_path)
            dropped += [s.relative_path for s in res.superseded]

        run2 = f"{self.RUN2}/deliverables/csv/KE5Z_final_FY2019.csv"
        assert run2 in kept, "run 2's FY2019 half was not kept"
        assert run2 not in dropped, "run 2's FY2019 half was discarded"

    def test_both_run_halves_are_kept(self) -> None:
        kept = [
            r.authoritative.relative_path
            for r in resolve_all(self._fy2019_all_three())
            if r.authoritative is not None
        ]
        assert len(kept) == 2
        assert any(self.RUN1 in k for k in kept)
        assert any(self.RUN2 in k for k in kept)

    def test_the_run1_overlay_still_resolves_correctly(self) -> None:
        """Scoping must not break the overlay rule inside a run."""
        res = [
            r for r in resolve_all(self._fy2019_all_three())
            if r.kind is CollisionKind.CORRECTION_OVERLAY
        ]
        assert len(res) == 1
        assert res[0].authoritative is not None
        assert "deliverables_corrected" in res[0].authoritative.relative_path

    def test_a_cross_run_group_is_refused_outright(self) -> None:
        """Belt and braces: if a caller hands `resolve` a cross-run group
        directly, bypassing the grouping, it must still refuse rather than
        pick a member."""
        res = resolve(self._fy2019_all_three())
        assert not res.resolved
        assert res.blocks_import
        assert "DIFFERENT extraction" in res.reason

    def test_a_path_with_no_run_directory_is_handled(self) -> None:
        """FBL1N_6400 is flat - no run segment at all. That must not crash
        and must not make unrelated files collide."""
        a = Candidate("FBL1N_6400/x.csv", "x.csv", 1)
        assert a.run is None
        assert a.selection_key == "-::x"
