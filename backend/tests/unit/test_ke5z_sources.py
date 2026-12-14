"""KE5Z source resolution - the dedup rule that is NOT a dedup rule.

The headline risk this guards: FY2019 appears in both extraction runs and
looks like a duplicate. It is not. It is one fiscal year split in half by
the 31.03.2019 extraction boundary. Dropping either half loses ~6 M rows,
and a 6 M-row shortfall in an 88 M-row dataset produces totals that look
plausible and are wrong.

The second risk: six fiscal years ship a text-correction overlay that
REPLACES the primary file. Run 1's own summary.txt predates the correction
and lists the uncorrected names, so following it loses the SGTXT value in
the 88 rows the overlay repairs.

VERIFIED 2026-12-05 (Wave B4): the columns are NOT shifted. All six pairs
were compared over 26,554,281 rows - 88 differ, 0 differ in field count
(98 vs 98). The loss is one blanked text field at column 59, which no
column-count check can detect.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

pytestmark = [pytest.mark.unit]

from app.etl.ke5z_sources import (  # noqa: E402
    CORRECTED_FY,
    EXPECTED_RECORDS,
    EXPECTED_TOTAL,
    RUN1,
    RUN1_FY2019_MONTHS,
    RUN2,
    RUN2_FY2019_MONTHS,
    Ke5zSourceError,
    describe,
    expected_total_records,
    resolve_sources,
)

# --------------------------------------------------------------------------
# a synthetic delivery tree, so these tests need no real data
# --------------------------------------------------------------------------

def _build(tmp_path: Path, *, corrected=CORRECTED_FY, omit=()) -> Path:
    root = tmp_path / "KE5Z_6400"
    r1 = root / RUN1 / "deliverables" / "csv"
    r1c = root / RUN1 / "deliverables_corrected" / "csv"
    r2 = root / RUN2 / "deliverables" / "csv"
    for d in (r1, r1c, r2):
        d.mkdir(parents=True, exist_ok=True)

    for y in range(2009, 2020):
        (r1 / f"KE5Z_final_FY{y}.csv").write_text("x", encoding="utf-8")
    for y in range(2019, 2025):
        (r2 / f"KE5Z_final_FY{y}.csv").write_text("x", encoding="utf-8")
    for fy in corrected:
        if fy in omit:
            continue
        (r1c / f"KE5Z_final_FY{fy}.csv").write_text("x", encoding="utf-8")
    return root


# --------------------------------------------------------------------------
# the split fiscal year
# --------------------------------------------------------------------------

def test_fy2019_resolves_to_both_halves(tmp_path):
    """The core assertion. FY2019 must come from BOTH runs."""
    files = resolve_sources(_build(tmp_path))
    fy19 = [f for f in files if f.fiscal_year == "2019"]

    assert len(fy19) == 2, "FY2019 is split across two runs; both are required"
    assert {f.run for f in fy19} == {RUN1, RUN2}
    assert {f.period_half for f in fy19} == {"P1-6 Oct-Mar", "P7-12 Apr-Sep"}


def test_fy2019_run1_half_uses_the_corrected_overlay(tmp_path):
    """FY2019 exists in three places; exactly two are wanted, and the run-1
    one must be the corrected copy."""
    files = resolve_sources(_build(tmp_path))
    run1_fy19 = next(
        f for f in files if f.fiscal_year == "2019" and f.run == RUN1
    )
    assert run1_fy19.variant == "corrected"
    assert "deliverables_corrected" in str(run1_fy19.path)


def test_no_other_fiscal_year_appears_twice(tmp_path):
    files = resolve_sources(_build(tmp_path))
    seen: dict[str, int] = {}
    for f in files:
        seen[f.fiscal_year] = seen.get(f.fiscal_year, 0) + 1
    doubled = {fy: n for fy, n in seen.items() if n > 1}
    assert doubled == {"2019": 2}, f"unexpected repeats: {doubled}"


def test_every_file_path_is_distinct(tmp_path):
    """Two entries pointing at one file would double-count it."""
    files = resolve_sources(_build(tmp_path))
    paths = [f.path for f in files]
    assert len(paths) == len(set(paths))


def test_full_coverage_2009_to_2024_with_no_gap(tmp_path):
    files = resolve_sources(_build(tmp_path))
    years = sorted({f.fiscal_year for f in files})
    assert years == [str(y) for y in range(2009, 2025)]
    assert len(files) == 17, "11 from run 1 + 6 from run 2"


def test_the_two_fy2019_halves_cover_disjoint_months():
    """Measured from the real files: no posting month is in both. If the
    extraction boundary ever moves, this constant is wrong and the split
    logic must be revisited rather than trusted."""
    assert not set(RUN1_FY2019_MONTHS) & set(RUN2_FY2019_MONTHS)
    assert len(RUN1_FY2019_MONTHS) + len(RUN2_FY2019_MONTHS) == 12
    # Oct-Sep fiscal variant (ADR-024)
    assert RUN1_FY2019_MONTHS[0] == "2018-10"
    assert RUN2_FY2019_MONTHS[-1] == "2019-09"


# --------------------------------------------------------------------------
# the correction overlay
# --------------------------------------------------------------------------

def test_corrected_years_prefer_the_overlay(tmp_path):
    files = resolve_sources(_build(tmp_path))
    for f in files:
        if f.run == RUN1 and f.fiscal_year in CORRECTED_FY:
            assert f.variant == "corrected", f"FY{f.fiscal_year} used the primary"
        elif f.run == RUN1:
            assert f.variant == "primary"


def test_uncorrected_years_use_the_primary_file(tmp_path):
    files = resolve_sources(_build(tmp_path))
    plain = {f.fiscal_year for f in files
             if f.run == RUN1 and f.variant == "primary"}
    assert plain == {"2009", "2010", "2011", "2016", "2018"}


def test_a_missing_overlay_file_raises_rather_than_falling_back(tmp_path):
    """Silently using the uncorrected file would lose the SGTXT value in
    the 88 rows the overlay repairs. Refusing is the correct behaviour.

    VERIFIED 2026-12-05 (Wave B4): the earlier description of this defect -
    "88 rows with shifted columns" - was wrong. All six pairs were compared
    over 26,554,281 rows: 88 differ, and **0** differ in field count (98 vs
    98). The loss is confined to column 59, empty in the primary and
    populated in the corrected file.

    That makes the error message MORE important, not less. A shifted row
    would be caught by any column-count check; a single blanked text field
    is invisible to one. So the message must say that the loss is silent.
    """
    root = _build(tmp_path, omit={"2013"})
    with pytest.raises(Ke5zSourceError) as exc:
        resolve_sources(root)
    msg = str(exc.value)
    assert "FY2013" in msg
    assert "88" in msg, "the error must quantify what would be lost"
    assert "INVISIBLE" in msg, (
        "the error must say the loss cannot be caught by a column-count "
        "check, which is the whole reason a fallback is unsafe here"
    )


def test_run2_is_never_overlaid(tmp_path):
    """Only run 1 ships a correction overlay; run 2's texts were already
    restored during extraction."""
    files = resolve_sources(_build(tmp_path))
    assert all(f.variant == "primary" for f in files if f.run == RUN2)


# --------------------------------------------------------------------------
# refusal behaviour
# --------------------------------------------------------------------------

def test_missing_root_raises(tmp_path):
    with pytest.raises(Ke5zSourceError, match="not found"):
        resolve_sources(tmp_path / "nope")


def test_a_missing_primary_file_raises(tmp_path):
    root = _build(tmp_path)
    (root / RUN2 / "deliverables" / "csv" / "KE5Z_final_FY2022.csv").unlink()
    with pytest.raises(Ke5zSourceError, match="FY2022"):
        resolve_sources(root)


def test_a_missing_fy2019_half_raises(tmp_path):
    """The exact failure this module exists to prevent: losing half a year."""
    root = _build(tmp_path)
    (root / RUN2 / "deliverables" / "csv" / "KE5Z_final_FY2019.csv").unlink()
    with pytest.raises(Ke5zSourceError, match="FY2019"):
        resolve_sources(root)


# --------------------------------------------------------------------------
# reconciliation constants
# --------------------------------------------------------------------------

def test_expected_total_matches_the_sum_of_both_runs():
    assert EXPECTED_RECORDS[RUN1] + EXPECTED_RECORDS[RUN2] == EXPECTED_TOTAL
    assert expected_total_records() == 88_051_776


def test_expected_total_is_the_figure_the_extraction_team_reconciled():
    """88,051,776 comes from the delivery README, which states SAP counts
    were checked per period and SAP totals reconciled. Never adjust this to
    match what a load happened to produce."""
    assert EXPECTED_TOTAL == 88_051_776
    assert EXPECTED_RECORDS[RUN1] == 49_331_220
    assert EXPECTED_RECORDS[RUN2] == 38_720_556


def test_describe_states_the_split_and_the_overlay():
    text = describe()
    assert "88,051,776" in text
    assert "split" in text.lower()
    assert "Both halves are required" in text
    for fy in CORRECTED_FY:
        assert fy in text


# --------------------------------------------------------------------------
# the measured scan - full-byte verification of all 17 files, 2026-12-04
# --------------------------------------------------------------------------

class TestMeasuredCoverage:
    """These constants came from scanning every byte of all 17 files.

    They are the arithmetic proof that there is no duplication and no gap.
    If a future delivery changes, these tests fail and the resolver's
    assumptions must be re-established by measurement - not by adjusting the
    numbers to match.
    """

    def test_measured_counts_sum_to_the_sap_reconciled_total(self):
        from app.etl.ke5z_sources import MEASURED

        assert sum(n for n, _, _ in MEASURED.values()) == EXPECTED_TOTAL == 88_051_776

    def test_each_run_sums_to_its_documented_count(self):
        from app.etl.ke5z_sources import MEASURED

        for run in (RUN1, RUN2):
            got = sum(n for (r, _), (n, _, _) in MEASURED.items() if r == run)
            assert got == EXPECTED_RECORDS[run], f"{run}: {got:,}"

    def test_one_measured_entry_per_resolved_file(self, tmp_path):
        from app.etl.ke5z_sources import MEASURED

        files = resolve_sources(_build(tmp_path))
        assert len(MEASURED) == len(files) == 17
        assert {(f.run, f.fiscal_year) for f in files} == set(MEASURED)

    def test_no_posting_month_appears_in_two_files(self):
        """The scan reported 0. This reproduces that from the windows."""
        from app.etl.ke5z_sources import MEASURED

        def months(lo, hi):
            out, cur = [], lo
            while cur <= hi:
                out.append(cur)
                y, m = int(cur[:4]), int(cur[5:7]) + 1
                if m == 13:
                    y, m = y + 1, 1
                cur = f"{y:04d}-{m:02d}"
            return out

        seen: dict[str, list] = {}
        for key, (_, lo, hi) in MEASURED.items():
            for mo in months(lo, hi):
                seen.setdefault(mo, []).append(key)

        dupes = {k: v for k, v in seen.items() if len(v) > 1}
        assert not dupes, f"overlapping months: {dupes}"

    def test_coverage_is_unbroken_from_2009_07_to_2024_03(self):
        from app.etl.ke5z_sources import (
            COVERAGE_FIRST_MONTH,
            COVERAGE_LAST_MONTH,
            COVERAGE_MONTH_COUNT,
            MEASURED,
        )

        covered = set()
        for _, lo, hi in MEASURED.values():
            cur = lo
            while cur <= hi:
                covered.add(cur)
                y, m = int(cur[:4]), int(cur[5:7]) + 1
                if m == 13:
                    y, m = y + 1, 1
                cur = f"{y:04d}-{m:02d}"

        assert min(covered) == COVERAGE_FIRST_MONTH
        assert max(covered) == COVERAGE_LAST_MONTH
        assert len(covered) == COVERAGE_MONTH_COUNT == 177, "a month is missing"

    def test_the_fiscal_variant_change_is_visible_in_the_windows(self):
        """ADR-024, confirmed independently by KE5Z's own windows:
        calendar years through FY2016, a 9-month FY2017 stub, then Oct-Sep."""
        from app.etl.ke5z_sources import MEASURED

        assert MEASURED[(RUN1, "2016")][1:] == ("2016-01", "2016-12")
        assert MEASURED[(RUN1, "2017")][1:] == ("2017-01", "2017-09")
        assert MEASURED[(RUN1, "2018")][1:] == ("2017-10", "2018-09")
        assert MEASURED[(RUN2, "2020")][1:] == ("2019-10", "2020-09")

    def test_fy2019_halves_match_the_measured_split(self):
        from app.etl.ke5z_sources import MEASURED

        assert MEASURED[(RUN1, "2019")] == (5_972_236, "2018-10", "2019-03")
        assert MEASURED[(RUN2, "2019")] == (6_328_349, "2019-04", "2019-09")
        assert 5_972_236 + 6_328_349 == 12_300_585, "the whole of FY2019"
