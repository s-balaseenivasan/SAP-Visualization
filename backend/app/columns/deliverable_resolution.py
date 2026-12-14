"""Find which delivered file a column map describes, by its HEADER.

WHY THIS EXISTS
---------------
Every wrong column count measured on 2026-12-06 came from choosing a
file by its NAME or its SIZE and then reading whatever was there:

    claimed              truth   cause
    FBL1N_1885  16 cols    182   a log file was the largest match
    FBL5N      179 cols    177   picked the BSID/BSAD table dump, not
                                 the deliverable, from the same folder
    KSB1_6400    1 col     139   delimiter guessed from `,` vs `\t`
                                 only; the file is `;`
    MKVZ/VCUST  "no extract file, needs the Extraction Team"
                         complete  `.xlsx` was never scanned, and a
                                 per-list CSV existed beside every sheet

Three of those were reported as findings before being re-measured. A
plausible number from the wrong file is the most expensive failure mode
in this archive, because nothing looks broken - the same shape as the
capped `Data/` scan that reported 108 GiB against a real 291, and the
bare-stem grouping that discarded 6,328,349 real rows.

THE FIX IS NOT A BETTER HEURISTIC
---------------------------------
The map already states the answer: it says how many columns it
describes and what each heading is. A file whose header agrees with the
map at EVERY position over its FULL width is the file that map
describes. So resolution and verification are one act, not two, and no
name or size heuristic is involved at any point.

This module therefore does not rank candidates. It either finds an
exact positional agreement or it reports that it found none.

WHAT THIS BUYS BEYOND CORRECTNESS
---------------------------------
* **R-67 becomes structural.** Positional transfer is licensed only by
  `LayoutVerdict.POSITION_VERIFIED`. Because this resolver returns a
  file only when that verdict holds, an unverified layout cannot be
  resolved at all - so it cannot be loaded. The control stops depending
  on a reviewer remembering to check.
* **Multi-file layouts stay visible.** Measured: `ME2M_6400` resolves
  to 64 files (one per year) and `ME80FN_6400` to EKKO headers plus
  EKPO items per year. A "largest file" rule flattens those to one and
  silently loses the rest.
* **T-Code onboarding stays additive.** A new T-Code arrives with a
  map; its files are found with no code change.

WHAT THIS DOES NOT DO
---------------------
It does not decide business meaning, approve a mapping, or rule on a
duplicate label. A `POSITION_VERIFIED` file is proof of LAYOUT only -
`LIFNR`/`U_LIFNR` remains PENDING however exactly the header agrees.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Final

from app.columns.discovery import (
    DiscoveredColumn,
    DiscoveredLayout,
    DiscoveryError,
    discover_layout,
    normalise_label,
)
from app.columns.layout_validation import (
    LayoutVerdict,
    MapEntry,
    validate_layout,
)

__all__ = [
    "CANDIDATE_SUFFIXES",
    "DeliverableMatch",
    "ResolutionOutcome",
    "ResolvedDeliverable",
    "candidate_files",
    "resolve_deliverable",
]

#: Suffixes a delimited extract may carry in this archive, measured.
#: `.txt` is included because the SAP-original exports use it (and are
#: the ones WITHOUT a BOM); `.xlsx` is deliberately ABSENT - it is a
#: binary container, `discover_layout` refuses it by magic bytes, and
#: measurement showed every workbook sheet has an equivalent per-list
#: CSV beside it, so excluding it loses nothing.
CANDIDATE_SUFFIXES: Final[tuple[str, ...]] = (
    ".csv", ".txt", ".tsv", ".dat",
)

#: Directory names whose contents are never a deliverable. Excluded to
#: bound the search, NOT to decide correctness: a file that slipped
#: through would still have to agree with the map at every position, so
#: this list can only make the search slower if it is wrong, never
#: wronger. That asymmetry is the point - a name-based exclusion that
#: could change the ANSWER is exactly what this module exists to avoid.
_NOISE_DIRECTORIES: Final[frozenset[str]] = frozenset({
    "logs", "_report", "_superseded", "attachments",
    "attachments_reused", "work", "__pycache__",
})

#: Smallest file that could carry a header row with two columns.
#:
#: Deliberately tiny. A larger floor looks prudent and protects against
#: nothing: measured, the smallest `.csv` anywhere in the three
#: narrowest T-Code directories is **265 bytes** (a GOS download log),
#: and the narrowest real deliverable header - `VCUST_6400_ADR6.csv` at
#: 15 columns - is longer than that on its own. So a 64-byte floor
#: excluded only test fixtures while every real file sailed past it:
#: a guard that never fires on real data is not a guard, it is a
#: constraint on the tests.
#:
#: A stub file is excluded by the POSITIONAL match instead, which is
#: the check that cannot be fooled by a plausible size.
_MIN_BYTES: Final = 3


class ResolutionOutcome(str, Enum):
    """Why a resolution ended as it did."""

    #: At least one file agrees with the map at every position.
    RESOLVED = "RESOLVED"
    #: Files were read, none agreed at every position.
    NO_POSITIONAL_MATCH = "NO_POSITIONAL_MATCH"
    #: The directory holds no readable delimited file at all.
    NO_CANDIDATE_FILE = "NO_CANDIDATE_FILE"
    #: The map itself is empty, so there is nothing to match.
    EMPTY_MAP = "EMPTY_MAP"


@dataclass(frozen=True)
class DeliverableMatch:
    """One file proven to carry the map's layout."""

    path: Path
    layout: DiscoveredLayout
    column_count: int
    header_fingerprint: str

    def describe(self) -> str:
        return (
            f"{self.path.name}: {self.column_count} columns, "
            f"fingerprint {self.header_fingerprint[:16]}"
        )


@dataclass(frozen=True)
class ResolvedDeliverable:
    """The result of searching one directory for one map's layout."""

    dataset_id: str
    t_code: str
    outcome: ResolutionOutcome
    matches: tuple[DeliverableMatch, ...] = field(default=())
    files_examined: int = 0
    files_unreadable: int = 0
    map_entry_count: int = 0
    #: Distinct header widths seen, so a near miss is diagnosable
    #: without a second scan. Measured use: `ME2M_6400`'s map describes
    #: 695 columns while its deliverables carry 615, and that gap is
    #: the finding - not something to round away.
    widths_seen: tuple[int, ...] = field(default=())

    @property
    def resolved(self) -> bool:
        return self.outcome is ResolutionOutcome.RESOLVED

    @property
    def positional_transfer_allowed(self) -> bool:
        """True only when a file was proven POSITION_VERIFIED.

        The single property a caller may gate a positional mapping on,
        mirroring `LayoutValidation.positional_transfer_allowed` so
        there is one spelling of this licence in the codebase.
        """
        return self.resolved

    def explain(self) -> str:
        head = (
            f"{self.dataset_id}: {self.outcome.value} "
            f"({len(self.matches)} match(es) of {self.files_examined} "
            f"file(s) examined, map has {self.map_entry_count} entries"
        )
        if self.files_unreadable:
            head += f", {self.files_unreadable} unreadable"
        head += ")"
        if not self.matches and self.widths_seen:
            head += (
                "\n  header widths seen: "
                + ", ".join(str(w) for w in self.widths_seen)
                + f" - none equals the map's {self.map_entry_count}"
            )
        return head


def candidate_files(root: Path | str) -> list[Path]:
    """Delimited files under `root` that could be a deliverable.

    Sorted by path so a resolution is reproducible: an unordered walk
    would make the FIRST match arbitrary, and a result that changes
    between runs cannot be cited as evidence.
    """
    base = Path(root)
    if not base.is_dir():
        return []
    out: list[Path] = []
    for path in base.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in CANDIDATE_SUFFIXES:
            continue
        if _NOISE_DIRECTORIES & {p.lower() for p in path.parts}:
            continue
        try:
            if path.stat().st_size < _MIN_BYTES:
                continue
        except OSError:
            continue
        out.append(path)
    return sorted(out)


def _as_delivered(entry: MapEntry, column: DiscoveredColumn) -> MapEntry:
    """Restate a map entry in the delivered header's own notation.

    `validate_layout` compares a map heading against the column's
    `original_header` - the RAW cell. A `LABEL_AND_TECH` file spells
    that `Vendor (LIFNR)` while the map's heading column holds the bare
    label `Vendor`, so a byte-exact file scores **0 of 187 agreeing**
    and is called INCOMPATIBLE.

    MEASURED 2026-12-06 on `MKVZ_6400_LFA1.csv`: all 187 headings AND
    all 187 technical names agree, yet the verdict was INCOMPATIBLE
    with `HEADER_SEQUENCE_MISMATCH`. The defect was here, not in
    `validate_layout`, which is applied and relied on elsewhere - so
    the adaptation belongs in the caller.

    The test is whether THIS column's raw header really carries the
    `Label (TECH)` notation - not merely whether both sides know the
    technical name.

    MEASURED: the first version tested `column.sap_field_name == tech`,
    which REGRESSED `ME2K_1885`. That file is `LABEL_ONLY` and its bare
    headings already agreed 733 of 733, but **11 of its 733 columns
    happen to expose a technical name**, so ~10 headings were rewritten
    to `Label (TECH)` and then no longer matched the bare header. A fix
    that breaks a previously-passing case is a defect in the fix: the
    reconstruction must apply only where the delivered notation
    actually is `Label (TECH)`.

    Inventing agreement is the one outcome this module must never
    produce, so where the forms genuinely differ nothing is rewritten
    and the position is left to fail.
    """
    tech = (entry.sap_field_name or "").strip()
    if not tech or column.sap_field_name != tech:
        return entry
    restated = f"{entry.heading.strip()} ({tech})"
    # Only adopt the restatement if it is what the file actually says.
    if normalise_label(restated) != normalise_label(column.original_header):
        return entry
    return MapEntry(
        position=entry.position,
        heading=restated,
        sap_field_name=entry.sap_field_name,
        lines_filled=entry.lines_filled,
    )


def _verified(
    layout: DiscoveredLayout,
    entries: tuple[MapEntry, ...],
    *,
    dataset_id: str,
    t_code: str,
    source_system: str,
) -> bool:
    """Is this layout POSITION_VERIFIED against these entries?

    Delegated to `validate_layout` rather than re-implemented. A second
    comparison written here could drift from the one that actually
    gates a mapping, and then this module would license something the
    validator refuses.
    """
    # `strict=True`, not ruff's suggested `strict=False`: the caller
    # has already refused any file whose width differs from the map, so
    # unequal lengths here mean that guard was bypassed. Truncating
    # silently would validate a PREFIX of the layout and could return
    # POSITION_VERIFIED for a file that is merely a prefix match.
    adapted = tuple(
        _as_delivered(e, c)
        for e, c in zip(entries, layout.columns, strict=True)
    )
    verdict = validate_layout(
        layout=layout,
        map_entries=adapted,
        dataset_id=dataset_id,
        t_code=t_code,
        source_system=source_system,
    )
    return verdict.verdict is LayoutVerdict.POSITION_VERIFIED


def resolve_deliverable(
    *,
    dataset_id: str,
    t_code: str,
    map_entries: Sequence[MapEntry],
    search_root: Path | str,
    source_system: str = "SAP-ECC",
    files: Iterable[Path] | None = None,
) -> ResolvedDeliverable:
    """Find every file whose header IS this map's layout.

    Returns all matches, not the first: a map list legitimately spans
    many files (measured: `ME2M_6400` 64 yearly files sharing one
    615-column layout), and collapsing them to one would silently drop
    the rest - the same defect class as the bare-stem grouping that
    discarded 6,328,349 rows.

    A file is a match ONLY on `LayoutVerdict.POSITION_VERIFIED`. There
    is no "best effort" return and no tolerance: a near miss resolves
    to nothing, with the widths seen reported so the gap is visible.
    """
    entries = tuple(map_entries)
    if not entries:
        return ResolvedDeliverable(
            dataset_id=dataset_id,
            t_code=t_code,
            outcome=ResolutionOutcome.EMPTY_MAP,
            map_entry_count=0,
        )

    paths = list(files) if files is not None else candidate_files(search_root)
    matches: list[DeliverableMatch] = []
    widths: set[int] = set()
    examined = 0
    unreadable = 0

    for path in paths:
        try:
            layout = discover_layout(
                t_code=t_code, dataset_id=dataset_id, source_file=path
            )
        except DiscoveryError:
            # Includes the binary refusal: a workbook read as text
            # returned 2 columns before `_refuse_if_binary` existed.
            unreadable += 1
            continue
        examined += 1
        widths.add(len(layout.columns))
        if len(layout.columns) != len(entries):
            continue
        if _verified(
            layout,
            entries,
            dataset_id=dataset_id,
            t_code=t_code,
            source_system=source_system,
        ):
            matches.append(DeliverableMatch(
                path=path,
                layout=layout,
                column_count=len(layout.columns),
                header_fingerprint=layout.header_fingerprint or "",
            ))

    if matches:
        outcome = ResolutionOutcome.RESOLVED
    elif examined == 0:
        outcome = ResolutionOutcome.NO_CANDIDATE_FILE
    else:
        outcome = ResolutionOutcome.NO_POSITIONAL_MATCH

    return ResolvedDeliverable(
        dataset_id=dataset_id,
        t_code=t_code,
        outcome=outcome,
        matches=tuple(matches),
        files_examined=examined,
        files_unreadable=unreadable,
        map_entry_count=len(entries),
        widths_seen=tuple(sorted(widths)),
    )
