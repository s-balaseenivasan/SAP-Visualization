"""Does an authoritative column map actually describe the delivered extract?

The defect this module exists to prevent (measured 2026-12-04): the project
has `Columns.xlsx` and `column_names.csv` files that pair a heading with a
SAP technical field by position. They were treated as describing the
delivered extract. They do not always:

* (2026-12-04) `KSB1_1885` matched at 36/130, `ME2M_1885` at 534/615,
  and `ME2K_1885` had a map but no extract file.

⚠ CORRECTED 2026-12-07 - NONE OF THOSE THREE REPRODUCES. Re-measured with
`discover_layout` + this module against today's per-run `column_names.csv`:
`KSB1_1885` is POSITION_VERIFIED 132/132 (Jul2009-Mar2019) and 130/130
(Apr2019-Mar2024); `ME2M_1885` 615/615 (plus 80/80 for schedule lines);
`ME2K_1885` now has its extract and agrees 733/733. A recorded mismatch
figure goes stale exactly as a map does - re-measure before citing one.

What DOES hold, measured: one T-Code's extraction runs differ. KSB1_1885's
two runs are 132 and 130 columns wide, and KSB1_6400's two runs carry the
same 139 columns in a different order (57/139 positions equal), so a map
describes one RUN, never a whole T-Code. FBL1N_6400 against FBL1N_1885
agree at 1/177. See
`docs/reports/ksb1-processed-package-verification-2026-12-07.md` section 2.

Transferring positional mappings across that divergence silently assigns
the wrong SAP field to a column, which then becomes a wrong business name
on an API field and an export header. So positional transfer is permitted
ONLY against a layout proven byte-exact, and every other case must fall
back to an identity that does not depend on position agreeing.

Decision 2 of the Wave 5.0 review enumerates the checks; `validate_layout`
implements them and returns the one verdict a caller is allowed to act on.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Final

from app.columns.discovery import DiscoveredLayout, normalise_label


class LayoutVerdict(str, Enum):
    """What a caller may do with a map, in decreasing order of licence."""

    #: Map and extract agree at every position. Positional transfer allowed.
    POSITION_VERIFIED = "POSITION_VERIFIED"
    #: Positions disagree, but headings are unique, so a column can be
    #: identified by its heading instead. Label-unique transfer allowed.
    LABEL_RESOLVABLE = "LABEL_RESOLVABLE"
    #: Neither identity holds. No transfer of any kind.
    INCOMPATIBLE = "INCOMPATIBLE"
    #: A map with no delivered extract. Evidence only; nothing to transfer.
    METADATA_ONLY = "METADATA_ONLY"


#: Reasons a layout failed, kept explicit so a refusal can explain itself.
class LayoutIssue(str, Enum):
    NO_EXTRACT = "NO_EXTRACT"
    COLUMN_COUNT_MISMATCH = "COLUMN_COUNT_MISMATCH"
    HEADER_SEQUENCE_MISMATCH = "HEADER_SEQUENCE_MISMATCH"
    DUPLICATE_HEADERS = "DUPLICATE_HEADERS"
    BLANK_HEADERS = "BLANK_HEADERS"
    MISSING_IDENTITY = "MISSING_IDENTITY"
    FINGERPRINT_ABSENT = "FINGERPRINT_ABSENT"
    PAIRING_UNVERIFIABLE = "PAIRING_UNVERIFIABLE"


@dataclass(frozen=True)
class MapEntry:
    """One row of an authoritative column map.

    `heading` and `sap_field_name` come from the SAME row of the source
    metadata file, so they cannot be mis-joined to each other. That is the
    property that makes label-based resolution trustworthy when positional
    resolution is not: the pairing travels together.
    """

    position: int
    heading: str
    sap_field_name: str
    lines_filled: int | None = None


@dataclass(frozen=True)
class LayoutValidation:
    verdict: LayoutVerdict
    dataset_id: str
    t_code: str
    source_system: str | None
    extraction_id: str | None
    header_fingerprint: str | None
    extract_column_count: int
    map_entry_count: int
    positions_agreeing: int
    issues: tuple[LayoutIssue, ...] = field(default=())
    duplicate_headings: tuple[str, ...] = field(default=())
    blank_positions: tuple[int, ...] = field(default=())

    @property
    def positional_transfer_allowed(self) -> bool:
        """The ONLY property that may gate a positional mapping."""
        return self.verdict is LayoutVerdict.POSITION_VERIFIED

    @property
    def label_transfer_allowed(self) -> bool:
        return self.verdict in (
            LayoutVerdict.POSITION_VERIFIED,
            LayoutVerdict.LABEL_RESOLVABLE,
        )

    @property
    def position_agreement_ratio(self) -> float:
        if self.extract_column_count == 0:
            return 0.0
        return self.positions_agreeing / self.extract_column_count

    def explain(self) -> str:
        return (
            f"{self.dataset_id}: {self.verdict.value} "
            f"(extract={self.extract_column_count} cols, map={self.map_entry_count} "
            f"entries, positions agreeing={self.positions_agreeing}/"
            f"{self.extract_column_count}"
            f"{', issues=' + ','.join(i.value for i in self.issues) if self.issues else ''})"
        )


#: Required before any mapping decision. Named so a caller cannot quietly
#: skip one: `validate_layout` refuses when an identity field is missing.
REQUIRED_IDENTITY_FIELDS: Final = ("dataset_id", "t_code", "source_system")


def _headings_unique(entries: tuple[MapEntry, ...]) -> bool:
    """Does each normalised heading map to exactly one SAP field?

    Not 'does each heading appear once': FBL1N_6400 has two columns both
    headed 'Vendor' (positions 28 and 84, the Q20 defect). What matters is
    whether the heading resolves to a single field - if two positions share
    a heading AND a field, the heading still identifies the field.
    """
    by_heading: dict[str, set[str]] = {}
    for e in entries:
        by_heading.setdefault(normalise_label(e.heading), set()).add(e.sap_field_name)
    return all(len(v) == 1 for v in by_heading.values())


def validate_layout(
    *,
    layout: DiscoveredLayout | None,
    map_entries: tuple[MapEntry, ...],
    dataset_id: str,
    t_code: str,
    source_system: str | None = None,
    extraction_id: str | None = None,
) -> LayoutValidation:
    """Decide what, if anything, a column map licenses for this extract.

    `layout` is None when the map has no delivered extract: the verdict is
    METADATA_ONLY and nothing may be transferred from it.
    """
    issues: list[LayoutIssue] = []

    if not dataset_id or not t_code or not source_system:
        issues.append(LayoutIssue.MISSING_IDENTITY)

    if layout is None:
        return LayoutValidation(
            verdict=LayoutVerdict.METADATA_ONLY,
            dataset_id=dataset_id,
            t_code=t_code,
            source_system=source_system,
            extraction_id=extraction_id,
            header_fingerprint=None,
            extract_column_count=0,
            map_entry_count=len(map_entries),
            positions_agreeing=0,
            issues=(LayoutIssue.NO_EXTRACT, *issues),
        )

    if not layout.header_fingerprint:
        issues.append(LayoutIssue.FINGERPRINT_ABSENT)

    cols = layout.columns
    n = len(cols)

    blank = tuple(c.position for c in cols if not c.original_header.strip())
    if blank:
        issues.append(LayoutIssue.BLANK_HEADERS)

    dupes = tuple(sorted(layout.duplicate_label_positions()))
    if dupes:
        issues.append(LayoutIssue.DUPLICATE_HEADERS)

    by_pos = {e.position: e for e in map_entries}
    agreeing = sum(
        1
        for c in cols
        if c.position in by_pos
        and normalise_label(by_pos[c.position].heading)
        == normalise_label(c.original_header)
    )

    if len(map_entries) != n:
        issues.append(LayoutIssue.COLUMN_COUNT_MISMATCH)
    if agreeing != n:
        issues.append(LayoutIssue.HEADER_SEQUENCE_MISMATCH)

    # Byte-exact: same count AND every position's heading agrees. Only then
    # may a mapping be taken from the map's position.
    if len(map_entries) == n and agreeing == n:
        verdict = LayoutVerdict.POSITION_VERIFIED
    elif _headings_unique(map_entries):
        verdict = LayoutVerdict.LABEL_RESOLVABLE
    else:
        verdict = LayoutVerdict.INCOMPATIBLE
        issues.append(LayoutIssue.PAIRING_UNVERIFIABLE)

    return LayoutValidation(
        verdict=verdict,
        dataset_id=dataset_id,
        t_code=t_code,
        source_system=source_system,
        extraction_id=extraction_id,
        header_fingerprint=layout.header_fingerprint,
        extract_column_count=n,
        map_entry_count=len(map_entries),
        positions_agreeing=agreeing,
        issues=tuple(issues),
        duplicate_headings=dupes,
        blank_positions=blank,
    )


def resolve_field_name(
    *,
    validation: LayoutValidation,
    layout: DiscoveredLayout,
    map_entries: tuple[MapEntry, ...],
    position: int,
) -> tuple[str | None, str]:
    """The SAP field name for one extract column, plus HOW it was obtained.

    Returns (field_name_or_None, provenance). The provenance string is
    recorded on the mapping: a reviewer must be able to see whether a name
    came from a verified position or from a heading lookup, because the two
    carry different strength of evidence.

    Never guesses. Never strips a `U_` prefix (`LIFNR` and `U_LIFNR`
    coexist in FBL5N_1885, both headed 'Vendor' - Q23).
    """
    if validation.verdict is LayoutVerdict.METADATA_ONLY:
        return None, "metadata_only_no_extract"

    by_pos = {e.position: e for e in map_entries}

    if validation.positional_transfer_allowed:
        e = by_pos.get(position)
        return (e.sap_field_name, "authoritative_position_verified") if e else (
            None,
            "position_absent_from_map",
        )

    if not validation.label_transfer_allowed:
        return None, "layout_incompatible"

    col = next((c for c in layout.columns if c.position == position), None)
    if col is None:
        return None, "position_absent_from_extract"

    key = normalise_label(col.original_header)
    candidates = {
        e.sap_field_name
        for e in map_entries
        if normalise_label(e.heading) == key
    }
    if len(candidates) == 1:
        return candidates.pop(), "authoritative_label_unique"
    if len(candidates) > 1:
        return None, "authoritative_label_ambiguous"
    return None, "heading_absent_from_map"
