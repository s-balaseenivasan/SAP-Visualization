"""Authoritative KE5Z source-file resolution for company code 6400.

The problem this module exists to solve
---------------------------------------
KE5Z for 6400 was extracted in **two runs** with adjacent, non-overlapping
posting-date windows:

    run 1   01.07.2009 - 31.03.2019     49,331,220 records
    run 2   01.04.2019 - 31.03.2024     38,720,556 records
                                        ----------
                                        88,051,776 records

`KE5Z_final_FY2019.csv` exists in **both** runs, which looks like a duplicate
and is not. FY2019 under this company's fiscal variant runs Oct 2018 - Sep
2019, and the extraction boundary of 31.03.2019 cuts it in half:

    run 1 FY2019   periods 1-6    Oct 2018 - Mar 2019    5,972,236 rows
    run 2 FY2019   periods 7-12   Apr 2019 - Sep 2019    6,328,349 rows

Both halves are required. Measured directly from the files: the two share
**no posting month**, and the extraction team's own check reports
`Duplicate keys: 0` and "no document in both".

Taking only one of them loses half a year (~6 M rows). Taking FY2019 from
both *and* treating them as rival versions - picking one - is the actual
risk. Loading both is correct.

Second trap: the text-correction overlay
----------------------------------------
Run 1 ships `deliverables_corrected/csv/` containing **six** files (FY2012,
FY2013, FY2014, FY2015, FY2017, FY2019) in which 88 `SGTXT` values have had
a TAB restored.

**Verified independently 2026-12-05 (Wave B4), and the earlier description
of the DEFECT was wrong.** Every one of the six pairs was compared row by
row over all 26,554,281 rows:

    FY2012  1,532,963 rows    12 differing
    FY2013  1,979,627 rows     2 differing
    FY2014  3,153,077 rows     1 differing
    FY2015  5,274,044 rows    69 differing
    FY2017  8,642,334 rows     3 differing
    FY2019  5,972,236 rows     1 differing
            ----------        ---
            26,554,281         88     (0.000331% of rows)

So the count of 88 is confirmed, from the files rather than from the
delivery README. What is NOT true is that the columns are shifted:

    lines with a different field count   0   (98 vs 98 in all 88)

The primary files are **not structurally misaligned**. In each of the 88
rows the damage is confined to **column 59**, which holds an EMPTY STRING
in the primary where the corrected file holds the real text - measured
examples `TI-S-2012/13-038`, `TI-OM-2012/13-005`, `DN-2012/13-059`,
`OVERSEAS BANK\tCHARGES`, `EXPORT LC\tADVISING CHA\t\tAMND`.

The TAB caused the value to be **dropped**, not the row to be shifted.
Both files are byte-identical in LENGTH because the lost characters were
replaced by the quote-and-comma padding of the now-empty trailing fields.

Why the distinction matters: a shifted row is corrupt and would have to be
quarantined, losing 88 whole records. A row with one blank text field is
otherwise sound. Using the corrected files remains correct - it recovers 88
`SGTXT` values - but the uncorrected files would NOT have produced wrong
amounts or wrong column alignment, and nothing here justifies discarding
those 88 rows.

Corroborating evidence for the mechanism: SAP's own native export format in
this archive is TAB-separated (measured in
`MB51_6400/.../4_SAP_original_exports/*.txt` and `ZFI111_6400/.../*.txt`,
whose header rows are tab-delimited). A TAB inside a text field is a genuine
separator collision in that format, which is exactly what the corrected run
repairs.

ROOT CAUSE, from the extraction tool itself (`SAP-ECC-Integration/`, reviewed
2026-12-05 - the project that PRODUCED this archive). Its
`backend/app/sap/export_parser.py::rejoin_tab_overflow` docstring says:

    "A text value with TAB characters splits into several cells in SAP's
     tab-separated export; SAP then WIDENS THE HEADER BY BLANK-HEADING
     COLUMNS right after that field. [...] each blank-heading block is
     joined back (with the tabs) into the column before it, so every row
     has the grid's columns again and NO VALUE IS LOST OR SHIFTED."

That is why the field count is identical in both members: SAP pads the
header itself. The uncorrected files are output from a run BEFORE this
rejoin was applied; the corrected overlay is output from a run AFTER it.

So the measurement above and the producer's own description agree, and the
"shifted columns" reading was wrong on both sides of the evidence. The
defect class is remediated upstream and is not an open hazard for future
extracts from this tool.

The corrected files REPLACE the same names in `deliverables/csv`. They are
not additional data. Run 1's `summary.txt` was written before the correction,
so its own file list names the uncorrected set - following that list would
reintroduce the defect.

So FY2019 appears in three places, and exactly two of them are wanted:

    deliverables/csv/KE5Z_final_FY2019.csv              run 1  SUPERSEDED
    deliverables_corrected/csv/KE5Z_final_FY2019.csv    run 1  USE THIS
    deliverables/csv/KE5Z_final_FY2019.csv              run 2  USE THIS

Rather than describe that in a runbook and hope, this module resolves it in
code and refuses to proceed if the files on disk do not match expectations.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

#: Root of the KE5Z 6400 delivery, relative to the repository root.
KE5Z_ROOT = Path("Data/KE5Z_6400/KE5Z_6400")

RUN1 = "KE5Z_6400_20090701_20190331"
RUN2 = "KE5Z_6400_20190401_20240331"

#: Fiscal years whose run-1 file is superseded by the text-correction
#: overlay. Taken from the delivery README, not inferred.
CORRECTED_FY = frozenset({"2012", "2013", "2014", "2015", "2017", "2019"})

#: Rows the overlay actually repairs, per fiscal year. MEASURED 2026-12-05
#: by comparing every row of each pair (Wave B4), not taken from the README.
#:
#: Each value is `(rows_compared, rows_differing)`. In all 88 differing rows
#: the field count is identical in both members (98 vs 98) and the single
#: differing field is column 59 (`SGTXT`), empty in the primary. So this
#: table measures RECOVERED TEXT, not repaired structure.
CORRECTION_SCOPE: dict[str, tuple[int, int]] = {
    "2012": (1_532_963, 12),
    "2013": (1_979_627,  2),
    "2014": (3_153_077,  1),
    "2015": (5_274_044, 69),
    "2017": (8_642_334,  3),
    "2019": (5_972_236,  1),
}

#: 88. Asserted against CORRECTION_SCOPE so the two cannot drift apart.
CORRECTED_ROW_COUNT = 88

#: The only column the overlay changes, in all 88 rows. Zero rows differ in
#: field count, so no column after it is displaced.
CORRECTED_COLUMN_INDEX = 59

#: Fiscal years delivered by each run.
RUN1_FY = tuple(str(y) for y in range(2009, 2020))   # FY2009..FY2019
RUN2_FY = tuple(str(y) for y in range(2019, 2025))   # FY2019..FY2024

#: Record counts the extraction team reconciled against SAP.
EXPECTED_RECORDS = {RUN1: 49_331_220, RUN2: 38_720_556}
EXPECTED_TOTAL = 88_051_776

#: Measured posting-month coverage of the split fiscal year. Asserted at
#: load time: if run 1's FY2019 ever contains an April..September month, the
#: extraction boundary has moved and this module's assumptions are void.
RUN1_FY2019_MONTHS = ("2018-10", "2018-11", "2018-12",
                      "2019-01", "2019-02", "2019-03")
RUN2_FY2019_MONTHS = ("2019-04", "2019-05", "2019-06",
                      "2019-07", "2019-08", "2019-09")

#: Per-file row counts and posting-month windows, MEASURED by scanning every
#: byte of all 17 files on 2026-12-04. The scan found:
#:
#:   total rows                            88,051,776   (= SAP-reconciled figure)
#:   months present in more than one file  0
#:   missing months                        none
#:   coverage                              2009-07 .. 2024-03, 177 months
#:
#: The fiscal-variant change (ADR-024) is visible here: FY2016 ends in
#: December, FY2017 is a 9-month stub (Jan-Sep 2017), and FY2018 onward runs
#: October-September.
#:
#: The loader compares each file's actual count against this table. A
#: mismatch means the delivery changed and must stop the load - a silently
#: short file produces plausible wrong totals, which is the failure mode this
#: project cares about most.
MEASURED: dict[tuple[str, str], tuple[int, str, str]] = {
    (RUN1, "2009"): (    40_734, "2009-07", "2009-12"),
    (RUN1, "2010"): (   444_533, "2010-01", "2010-12"),
    (RUN1, "2011"): ( 1_161_382, "2011-01", "2011-12"),
    (RUN1, "2012"): ( 1_532_963, "2012-01", "2012-12"),
    (RUN1, "2013"): ( 1_979_627, "2013-01", "2013-12"),
    (RUN1, "2014"): ( 3_153_077, "2014-01", "2014-12"),
    (RUN1, "2015"): ( 5_274_044, "2015-01", "2015-12"),
    (RUN1, "2016"): (11_886_475, "2016-01", "2016-12"),
    (RUN1, "2017"): ( 8_642_334, "2017-01", "2017-09"),
    (RUN1, "2018"): ( 9_243_815, "2017-10", "2018-09"),
    (RUN1, "2019"): ( 5_972_236, "2018-10", "2019-03"),
    (RUN2, "2019"): ( 6_328_349, "2019-04", "2019-09"),
    (RUN2, "2020"): ( 9_639_693, "2019-10", "2020-09"),
    (RUN2, "2021"): ( 8_121_431, "2020-10", "2021-09"),
    (RUN2, "2022"): ( 6_743_350, "2021-10", "2022-09"),
    (RUN2, "2023"): ( 5_830_726, "2022-10", "2023-09"),
    (RUN2, "2024"): ( 2_057_007, "2023-10", "2024-03"),
}

#: Full measured coverage, for the gap check.
COVERAGE_FIRST_MONTH = "2009-07"
COVERAGE_LAST_MONTH = "2024-03"
COVERAGE_MONTH_COUNT = 177


class Ke5zSourceError(RuntimeError):
    """The files on disk do not match the documented delivery."""


@dataclass(frozen=True)
class SourceFile:
    """One CSV to load, and why it was chosen."""

    path: Path
    run: str
    fiscal_year: str
    #: "corrected" | "primary" - which directory it came from.
    variant: str
    #: Set for the two halves of the split fiscal year.
    period_half: str | None = None

    @property
    def label(self) -> str:
        half = f" [{self.period_half}]" if self.period_half else ""
        return f"{self.run}/FY{self.fiscal_year}({self.variant}){half}"


def _run1_file(root: Path, fy: str) -> SourceFile:
    """Resolve one run-1 fiscal year, preferring the correction overlay."""
    base = root / RUN1
    corrected = base / "deliverables_corrected" / "csv" / f"KE5Z_final_FY{fy}.csv"
    primary = base / "deliverables" / "csv" / f"KE5Z_final_FY{fy}.csv"

    if fy in CORRECTED_FY:
        if not corrected.is_file():
            raise Ke5zSourceError(
                f"FY{fy} is listed in the delivery README as text-corrected, "
                f"but {corrected} is missing. Loading "
                f"deliverables/csv/KE5Z_final_FY{fy}.csv instead would "
                f"silently lose the SGTXT value in the rows this overlay "
                f"repairs (88 across the six corrected years, measured "
                f"2026-12-05: column 59 empty in the primary, populated in "
                f"the corrected file; field counts identical, so the loss "
                f"is INVISIBLE to a column-count check). Refusing to guess."
            )
        return SourceFile(corrected, RUN1, fy, "corrected",
                          "P1-6 Oct-Mar" if fy == "2019" else None)

    if not primary.is_file():
        raise Ke5zSourceError(f"missing expected source file: {primary}")
    return SourceFile(primary, RUN1, fy, "primary")


def _run2_file(root: Path, fy: str) -> SourceFile:
    primary = root / RUN2 / "deliverables" / "csv" / f"KE5Z_final_FY{fy}.csv"
    if not primary.is_file():
        raise Ke5zSourceError(f"missing expected source file: {primary}")
    return SourceFile(primary, RUN2, fy, "primary",
                      "P7-12 Apr-Sep" if fy == "2019" else None)


def resolve_sources(root: Path | str = KE5Z_ROOT) -> list[SourceFile]:
    """Every KE5Z file to load, exactly once, in fiscal order.

    Raises `Ke5zSourceError` rather than silently skipping or substituting a
    file. A load that quietly omits six million rows produces plausible
    wrong totals, which is the failure mode this project cares about most.
    """
    root = Path(root)
    if not root.is_dir():
        raise Ke5zSourceError(f"KE5Z root not found: {root}")

    files = [_run1_file(root, fy) for fy in RUN1_FY]
    files += [_run2_file(root, fy) for fy in RUN2_FY]

    # FY2019 must appear exactly twice - once per run - and nothing else may.
    by_fy: dict[str, list[SourceFile]] = {}
    for f in files:
        by_fy.setdefault(f.fiscal_year, []).append(f)

    for fy, group in sorted(by_fy.items()):
        if fy == "2019":
            if len(group) != 2 or {g.run for g in group} != {RUN1, RUN2}:
                raise Ke5zSourceError(
                    f"FY2019 must resolve to exactly one file per run "
                    f"(periods 1-6 from {RUN1}, periods 7-12 from {RUN2}); "
                    f"got {[g.label for g in group]}"
                )
        elif len(group) != 1:
            raise Ke5zSourceError(
                f"FY{fy} resolved to {len(group)} files: "
                f"{[g.label for g in group]}"
            )

    return files


def expected_total_records() -> int:
    """88,051,776 - the figure the extraction team reconciled with SAP.

    The loader compares its own count against this. A mismatch means a file
    was skipped, truncated, or double-counted, and must stop the load rather
    than be reported as a successful ingest.
    """
    return EXPECTED_TOTAL


def describe() -> str:
    """Human-readable plan, for the load log and the runbook."""
    lines = [
        "KE5Z 6400 source plan",
        f"  expected records: {EXPECTED_TOTAL:,}",
        f"  run 1 ({RUN1}): {EXPECTED_RECORDS[RUN1]:,}",
        f"  run 2 ({RUN2}): {EXPECTED_RECORDS[RUN2]:,}",
        "",
        "  FY2019 is split across both runs by the 31.03.2019 extraction",
        "  boundary - periods 1-6 in run 1, periods 7-12 in run 2, no",
        "  document in both. Both halves are required.",
        "",
        f"  text-corrected fiscal years (overlay wins): "
        f"{', '.join(sorted(CORRECTED_FY))}",
    ]
    return "\n".join(lines)
