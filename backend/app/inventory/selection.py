"""Wave B4: which file is authoritative for a logical dataset.

The problem, measured rather than assumed
-----------------------------------------
Scanning the archive (Wave B1) found 2,867 candidate data files over 1 MiB
across 32 logical datasets, and in 20 of those datasets the SAME file stem
appears more than once. Importing every candidate would double or triple
real business data. Importing the wrong member would silently lose it.

Wave B4's instruction is explicit on the trap:

    "Do not assume identical filenames imply identical content."
    "Distinguish file-level duplication from business-record duplication."

Those are two different things and this module keeps them apart:

* **File-level duplication** - two FILES carrying the same rows. Exactly one
  must be chosen. This module decides that.
* **Business-record duplication** - two rows that are genuinely the same
  business event. This module NEVER decides that, and nothing here may
  deduplicate rows. The archive legitimately contains identical-looking
  records: `"Do not deduplicate legitimate business records solely because
  their values are identical."`

The four collision kinds found in the archive
---------------------------------------------
Measured 2026-12-05. Each needs a different rule, which is why a single
"prefer CSV" or "prefer newest" heuristic would be wrong.

1. **CORRECTION OVERLAY** - same name, same extension, same byte length,
   different content. Only KE5Z@6400: six fiscal years in both
   `deliverables/` and `deliverables_corrected/`. Verified by hashing: all
   six DIFFER. The corrected member is authoritative and the primary is
   superseded. See `app.etl.ke5z_sources`, which already resolves this and
   whose figures were re-verified in Wave B4.

   Decided by: an explicit, documented overlay rule. NOT by size, which is
   identical, and NOT by mtime, which is not evidence of correctness.

2. **FORMAT TWIN** - same rows, two formats, from SAP's own download:
   `4_SAP_original_exports/job*.txt` and `job*.XLSX`. Measured on four
   pairs: row counts match EXACTLY (110,970 / 115,382 / 5,841 / 4,670,
   delta +0 in every case), single sheet, identical 102-field headers.
   392 such stems in MB51@6400, 85 in ZFI114@6400, 79 in ZFI111@6400.

   Exactly one member is authoritative. Which one is NOT obvious and was
   measured - see `FormatTwinEvidence` below.

3. **EXTENSION TWIN** - a delivered extract published as both `.csv` and
   `.xlsx` at the top level of a T-Code directory (FBL1N@6400, ME2N@6400,
   ME2K@6400, FBL3N@1885, and 9 others). Same stem, different extension,
   different size.

   NOT resolvable from the inventory alone: Excel's 1,048,576-row ceiling
   means a `.xlsx` beside a large `.csv` may be a TRUNCATED rendering of it,
   which is precisely the failure that looks like success. So this kind
   resolves to `UNDETERMINED` and defers to Wave C2 layout verification,
   which must compare row counts before either member is trusted.

4. **WORK-COPY TWIN** - a `work/` intermediate beside a `deliverables/`
   output (FBL1N@1885: `FBL1N_final_dataset.csv` 11.47 MiB in
   `deliverables/csv/` vs `.tsv` 7.41 MiB in `work/`). The deliverable is
   authoritative; `work/` is provenance.

What this module deliberately does not do
-----------------------------------------
* It does not delete anything. `"Do not delete duplicate, temporary or
  superseded source files."` A superseded file stays on disk and stays in
  the inventory, marked.
* It does not concatenate extraction runs. `"Do not concatenate overlapping
  extraction runs blindly."` KE5Z's two runs are both required and are NOT
  rivals - that is established by measured non-overlapping posting months,
  not by this module.
* It does not guess. An unresolved collision becomes `UNDETERMINED` with a
  reason, and blocks import of that dataset rather than picking a member.
"""
from __future__ import annotations

import posixpath
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum

from app.inventory.records import AuthoritativeStatus


class CollisionKind(str, Enum):
    """Why two files share a stem. Each kind resolves differently."""

    CORRECTION_OVERLAY = "correction_overlay"
    FORMAT_TWIN = "format_twin"
    EXTENSION_TWIN = "extension_twin"
    WORK_COPY_TWIN = "work_copy_twin"
    #: Same stem, no rule covers the pairing.
    UNEXPLAINED = "unexplained"


#: Measured preference for a FORMAT TWIN, and the reasoning, because the
#: obvious answer is wrong.
#:
#: The instinct is "prefer the text file, Excel mangles data" - CLAUDE.md
#: warns `"Leading zeros matter"`, and Excel coercing `0611900301` to a
#: number would destroy an identifier irrecoverably.
#:
#: MEASURED 2026-12-05 on `job100_ZFI111` (399-row sample, 102 fields):
#:
#:     leading-zero values in the .txt          652
#:     NOT preserved as the same string in .xlsx  0
#:
#: So Excel did NOT coerce them - SAP wrote them as text cells. The .xlsx
#: additionally carries real `datetime` values (200 in the sample) where the
#: .txt carries date STRINGS, and ambiguous date strings are what forced
#: 2,183 quarantines in FBL1N_6400.
#:
#: Against that, the .txt is TAB-separated with no quoting, and a TAB inside
#: a text field silently truncates the value - the exact defect the KE5Z
#: overlay exists to repair (88 rows, measured). The .xlsx cannot suffer a
#: separator collision at all.
#:
#: Both arguments therefore favour the .xlsx, so that is the default. But it
#: is a DEFAULT, not a law: Excel's row ceiling is 1,048,576, so a .xlsx
#: member is only trustworthy once its row count is verified to equal the
#: .txt's. `resolve_format_twin` enforces that and refuses otherwise.
FORMAT_TWIN_PREFERRED_EXTENSION = ".xlsx"

#: Excel cannot hold more rows than this, header included. A .xlsx member at
#: or above it is presumed truncated.
EXCEL_ROW_CEILING = 1_048_576

_CORRECTED_SEGMENT = "deliverables_corrected"
_PRIMARY_SEGMENT = "deliverables"
_WORK_SEGMENT = "work"
_SAP_ORIGINAL_SEGMENT = "4_sap_original_exports"

_TEXT_EXT = frozenset({".txt", ".csv", ".tsv"})
_EXCEL_EXT = frozenset({".xlsx", ".xls", ".xlsm"})

_JOB_STEM = re.compile(r"^job\d+_", re.IGNORECASE)

#: An extraction-run directory: `<TCODE>_<company>_<from>_<to>` or
#: `<TCODE>_<company>_<Mon><Year>-<Mon><Year>`. Two files under DIFFERENT
#: run directories are not rival versions of each other, however identical
#: their names.
_RUN_SEGMENT = re.compile(
    r"^[a-z0-9]+_\d{4}_\d{8}_\d{8}$"          # KE5Z_6400_20090701_20190331
    r"|^[a-z0-9]+_\d{4}_[a-z]{3}\d{4}-[a-z]{3}\d{4}$"  # MB51_6400_Jul2009-Mar2024
    r"|^[a-z0-9]+_\d{4}_\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}$",
    re.IGNORECASE,
)


def extraction_run(relative_path: str) -> str | None:
    """The extraction run a file belongs to, or None if not identifiable.

    THE REASON THIS EXISTS - a measured near-miss, 2026-12-05.

    `KE5Z_final_FY2019.csv` exists in THREE places:

        KE5Z_6400_20090701_20190331/deliverables/csv/            3.157 GiB
        KE5Z_6400_20090701_20190331/deliverables_corrected/csv/  3.157 GiB
        KE5Z_6400_20190401_20240331/deliverables/csv/            3.320 GiB

    Grouping those by bare file stem puts all three in one overlay group.
    The overlay rule then picks the run-1 corrected file and marks the
    other two superseded - which silently discards run 2's FY2019, the
    Apr-Sep 2019 half of a fiscal year split by the 31.03.2019 extraction
    boundary. Measured: 6,328,349 rows, 0 overlapping posting months with
    run 1. It is NOT a duplicate (ADR-024, `app.etl.ke5z_sources`).

    The owner instruction warns `"Do not concatenate overlapping extraction
    runs blindly."` The mirror of that error is just as destructive:
    DEDUPLICATING across runs blindly. A file name is scoped to its run, so
    selection must be too - collisions are resolved WITHIN a run, never
    across runs.
    """
    for seg in _segments(relative_path):
        if _RUN_SEGMENT.match(seg):
            return seg
    return None


def _segments(relative_path: str) -> tuple[str, ...]:
    norm = relative_path.replace("\\", "/")
    return tuple(p.lower() for p in norm.split("/") if p)


def _stem(file_name: str) -> str:
    return file_name.rsplit(".", 1)[0].lower() if "." in file_name else file_name.lower()


def _ext(file_name: str) -> str:
    return "." + file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""


@dataclass(frozen=True)
class Candidate:
    """One file competing to be the authoritative source for a stem."""

    relative_path: str
    file_name: str
    size_bytes: int
    #: SHA-256 if Wave B3 has hashed it, else None. Used ONLY to prove two
    #: files differ - never to establish that a row is a duplicate.
    sha256: str | None = None
    #: Verified row count, if something has counted it. None means unknown,
    #: and an unknown row count is why several kinds stay UNDETERMINED.
    row_count: int | None = None

    @property
    def extension(self) -> str:
        return _ext(self.file_name)

    @property
    def stem(self) -> str:
        return _stem(self.file_name)

    @property
    def segments(self) -> tuple[str, ...]:
        return _segments(self.relative_path)

    @property
    def run(self) -> str | None:
        """The extraction run this file belongs to. See `extraction_run`."""
        return extraction_run(self.relative_path)

    @property
    def selection_key(self) -> str:
        """Stem scoped to its extraction run.

        Files only compete to be authoritative WITHIN one run. Two runs
        delivering the same file name are delivering different data - the
        measured KE5Z FY2019 case, where treating them as rivals would
        discard 6,328,349 rows.
        """
        return f"{self.run or '-'}::{self.stem}"

    @property
    def directory(self) -> str:
        return posixpath.dirname(self.relative_path.replace("\\", "/"))


@dataclass(frozen=True)
class Resolution:
    """The outcome for one colliding stem.

    `authoritative` is None when the collision could not be resolved. That
    is a legitimate, recorded outcome - not a failure to be papered over -
    and it blocks the dataset from import until Wave C2 settles it.
    """

    stem: str
    kind: CollisionKind
    authoritative: Candidate | None
    superseded: tuple[Candidate, ...]
    status: AuthoritativeStatus
    reason: str
    #: Set when the pairing needs work that has not happened yet.
    blocks_import: bool = False

    @property
    def resolved(self) -> bool:
        return self.authoritative is not None


@dataclass
class FormatTwinEvidence:
    """What must be true before a FORMAT TWIN can be resolved.

    Kept as an object rather than inlined so the preconditions are
    inspectable and testable: a selection rule that cannot be examined is
    one nobody can audit.
    """

    text: Candidate
    excel: Candidate
    row_counts_match: bool | None = None
    excel_at_ceiling: bool | None = None
    notes: list[str] = field(default_factory=list)

    def assess(self) -> tuple[bool, str]:
        """Return `(safe_to_prefer_excel, reason)`."""
        if self.excel.row_count is None or self.text.row_count is None:
            return False, (
                "row counts not verified for both members; Excel's "
                f"{EXCEL_ROW_CEILING:,}-row ceiling means the .xlsx could be "
                "a truncated rendering of the text file, and a short import "
                "produces plausible wrong totals. Verify both counts first."
            )
        if self.excel.row_count >= EXCEL_ROW_CEILING:
            return False, (
                f"the .xlsx holds {self.excel.row_count:,} rows, at or above "
                f"Excel's {EXCEL_ROW_CEILING:,} ceiling, so it is presumed "
                "truncated; prefer the text member"
            )
        if self.excel.row_count != self.text.row_count:
            return False, (
                f"row counts disagree: text={self.text.row_count:,} "
                f"xlsx={self.excel.row_count:,}. These are not twins; one is "
                "incomplete and neither may be chosen by rule."
            )
        return True, (
            f"both members carry {self.text.row_count:,} rows; the .xlsx is "
            "preferred because it cannot suffer the TAB separator collision "
            "measured in the .txt format (88 KE5Z rows) and preserves typed "
            "dates, while measurement showed it does NOT coerce leading "
            "zeros (652 of 652 preserved)"
        )


def classify_collision(candidates: Sequence[Candidate]) -> CollisionKind:
    """Why do these files share a stem? Structure decides, not size."""
    if len(candidates) < 2:
        raise ValueError("a collision needs at least two candidates")

    segs = [c.segments for c in candidates]
    exts = {c.extension for c in candidates}

    has_corrected = any(_CORRECTED_SEGMENT in s for s in segs)
    has_primary = any(
        _PRIMARY_SEGMENT in s and _CORRECTED_SEGMENT not in s for s in segs
    )
    if has_corrected and has_primary:
        return CollisionKind.CORRECTION_OVERLAY

    if any(_SAP_ORIGINAL_SEGMENT in s for s in segs) and len(exts) > 1:
        if exts & _TEXT_EXT and exts & _EXCEL_EXT:
            return CollisionKind.FORMAT_TWIN

    has_work = any(_WORK_SEGMENT in s for s in segs)
    has_deliv = any(_PRIMARY_SEGMENT in s for s in segs)
    if has_work and has_deliv:
        return CollisionKind.WORK_COPY_TWIN

    if len(exts) > 1 and len({c.directory for c in candidates}) == 1:
        return CollisionKind.EXTENSION_TWIN

    return CollisionKind.UNEXPLAINED


def resolve_correction_overlay(
    candidates: Sequence[Candidate],
) -> Resolution:
    """The corrected member wins, and the primary is kept but superseded.

    Refuses to resolve if the two are provably IDENTICAL: an overlay that
    changes nothing means the documented premise is wrong, and the right
    response is to say so rather than pick one arbitrarily.
    """
    corrected = [c for c in candidates if _CORRECTED_SEGMENT in c.segments]
    primary = [c for c in candidates if c not in corrected]
    stem = candidates[0].stem

    if len(corrected) != 1:
        return Resolution(
            stem, CollisionKind.CORRECTION_OVERLAY, None,
            tuple(candidates), AuthoritativeStatus.UNDETERMINED,
            f"expected exactly one corrected member, found {len(corrected)}",
            blocks_import=True,
        )

    hashes = {c.sha256 for c in candidates if c.sha256}
    if len(hashes) == 1 and len([c for c in candidates if c.sha256]) > 1:
        return Resolution(
            stem, CollisionKind.CORRECTION_OVERLAY, None,
            tuple(candidates), AuthoritativeStatus.UNDETERMINED,
            "the corrected and primary members are BYTE-IDENTICAL, so the "
            "documented correction overlay changed nothing for this stem. "
            "That contradicts the premise and must be explained before "
            "either is used.",
            blocks_import=True,
        )

    return Resolution(
        stem, CollisionKind.CORRECTION_OVERLAY, corrected[0],
        tuple(primary), AuthoritativeStatus.AUTHORITATIVE,
        "the correction overlay replaces the primary file of the same name "
        "(ADR-024). Verified 2026-12-05: all six KE5Z pairs differ, in 88 "
        "rows total, each a text value dropped at a TAB in the primary. "
        "The primary is retained on disk and marked superseded, never "
        "deleted.",
    )


def resolve_format_twin(candidates: Sequence[Candidate]) -> Resolution:
    """One of the two SAP download formats; both carry the same rows."""
    stem = candidates[0].stem
    text = [c for c in candidates if c.extension in _TEXT_EXT]
    excel = [c for c in candidates if c.extension in _EXCEL_EXT]

    if len(text) != 1 or len(excel) != 1:
        return Resolution(
            stem, CollisionKind.FORMAT_TWIN, None, tuple(candidates),
            AuthoritativeStatus.UNDETERMINED,
            f"expected one text and one Excel member, found "
            f"{len(text)} and {len(excel)}",
            blocks_import=True,
        )

    ev = FormatTwinEvidence(text=text[0], excel=excel[0])
    safe, why = ev.assess()
    if not safe:
        return Resolution(
            stem, CollisionKind.FORMAT_TWIN, None, tuple(candidates),
            AuthoritativeStatus.UNDETERMINED, why, blocks_import=True,
        )
    return Resolution(
        stem, CollisionKind.FORMAT_TWIN, ev.excel, (ev.text,),
        AuthoritativeStatus.AUTHORITATIVE, why,
    )


def resolve_work_copy_twin(candidates: Sequence[Candidate]) -> Resolution:
    """A `deliverables/` output beats a `work/` intermediate."""
    stem = candidates[0].stem
    deliv = [
        c for c in candidates
        if _PRIMARY_SEGMENT in c.segments and _WORK_SEGMENT not in c.segments
    ]
    work = [c for c in candidates if _WORK_SEGMENT in c.segments]

    if len(deliv) != 1:
        return Resolution(
            stem, CollisionKind.WORK_COPY_TWIN, None, tuple(candidates),
            AuthoritativeStatus.UNDETERMINED,
            f"expected exactly one deliverable, found {len(deliv)}",
            blocks_import=True,
        )
    return Resolution(
        stem, CollisionKind.WORK_COPY_TWIN, deliv[0], tuple(work),
        AuthoritativeStatus.COMPLEMENTARY,
        "the delivered file is authoritative; the `work/` copy is retained "
        "as provenance. Measured example FBL1N@1885: the deliverable is "
        "11.47 MiB and the work copy 7.41 MiB, so they are NOT "
        "interchangeable and the work copy must never be imported as data.",
    )


def resolve_extension_twin(candidates: Sequence[Candidate]) -> Resolution:
    """Deliberately unresolved: Excel's row ceiling makes this unsafe."""
    stem = candidates[0].stem
    ev_excel = [c for c in candidates if c.extension in _EXCEL_EXT]
    ev_text = [c for c in candidates if c.extension in _TEXT_EXT]
    if len(ev_excel) == 1 and len(ev_text) == 1:
        ev = FormatTwinEvidence(text=ev_text[0], excel=ev_excel[0])
        safe, why = ev.assess()
        if safe:
            return Resolution(
                stem, CollisionKind.EXTENSION_TWIN, ev.text, (ev.excel,),
                AuthoritativeStatus.AUTHORITATIVE,
                "row counts verified equal, so the text member is chosen as "
                "the authoritative delivered extract and the Excel "
                "rendering is superseded. " + why,
            )
        return Resolution(
            stem, CollisionKind.EXTENSION_TWIN, None, tuple(candidates),
            AuthoritativeStatus.UNDETERMINED, why, blocks_import=True,
        )
    return Resolution(
        stem, CollisionKind.EXTENSION_TWIN, None, tuple(candidates),
        AuthoritativeStatus.UNDETERMINED,
        "same stem published in several extensions in one directory; "
        "neither member may be chosen until Wave C2 verifies both row "
        "counts, because a .xlsx beside a large .csv may be a truncated "
        f"rendering (Excel ceiling {EXCEL_ROW_CEILING:,} rows).",
        blocks_import=True,
    )


_RESOLVERS = {
    CollisionKind.CORRECTION_OVERLAY: resolve_correction_overlay,
    CollisionKind.FORMAT_TWIN: resolve_format_twin,
    CollisionKind.WORK_COPY_TWIN: resolve_work_copy_twin,
    CollisionKind.EXTENSION_TWIN: resolve_extension_twin,
}


def resolve(candidates: Sequence[Candidate]) -> Resolution:
    """Resolve one colliding stem, or record why it cannot be resolved."""
    if len(candidates) == 1:
        c = candidates[0]
        return Resolution(
            c.stem, CollisionKind.UNEXPLAINED, c, (),
            AuthoritativeStatus.AUTHORITATIVE,
            "only one candidate carries this stem",
        )
    runs = {c.run for c in candidates}
    if len(runs) > 1:
        return Resolution(
            candidates[0].stem, CollisionKind.UNEXPLAINED, None,
            tuple(candidates), AuthoritativeStatus.UNDETERMINED,
            "these files share a name but belong to DIFFERENT extraction "
            f"runs ({', '.join(sorted(str(r) for r in runs))}). They are "
            "not rival versions and must not be resolved against each "
            "other: the measured KE5Z FY2019 case shows one fiscal year "
            "split across two runs by an extraction boundary, where "
            "discarding either half loses millions of real rows. Resolve "
            "within a run, then load every run.",
            blocks_import=True,
        )

    kind = classify_collision(candidates)
    resolver = _RESOLVERS.get(kind)
    if resolver is None:
        return Resolution(
            candidates[0].stem, kind, None, tuple(candidates),
            AuthoritativeStatus.UNDETERMINED,
            "files share a stem but no documented rule explains the "
            "pairing. Selecting one by size, date or extension would be a "
            "guess; this blocks the dataset until it is investigated.",
            blocks_import=True,
        )
    return resolver(candidates)


def group_by_stem(
    candidates: Iterable[Candidate],
) -> dict[str, list[Candidate]]:
    """Group candidates into sets that genuinely compete with each other.

    Keyed by `selection_key` - stem scoped to extraction run - NOT by bare
    stem. See `extraction_run` for the measured KE5Z FY2019 case that makes
    the distinction load-bearing: bare-stem grouping discards 6,328,349
    rows of real data while reporting success.
    """
    out: dict[str, list[Candidate]] = {}
    for c in candidates:
        out.setdefault(c.selection_key, []).append(c)
    return out


def resolve_all(candidates: Iterable[Candidate]) -> list[Resolution]:
    """Resolve every stem. Deterministic order, for reproducible reports."""
    groups = group_by_stem(candidates)
    return [resolve(groups[s]) for s in sorted(groups)]
