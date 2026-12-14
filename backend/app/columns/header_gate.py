"""The header check that must pass BEFORE a T-Code is processed.

WHY THIS MODULE EXISTS
----------------------
Owner instruction, 2026-12-06: *"not each tcode data process first
header name find all column name are correct then start the process no
mistake"*. Processing a T-Code before its header is understood is how
every column defect in this project has been introduced, so the check
is a **gate**: it returns a verdict a caller must act on, and
`require_processable` RAISES rather than returning a bool.

WHAT THIS IS NOT
----------------
It is **not** a new header reader. `app/columns/discovery.py` already
reads every real convention - four delimiters, the `(FIELD)` and
`(/NAMESPACE/FIELD)` forms, the UTF-8 BOM, and binary refusal. Three
hand-rolled scanners were written during this work and **all three were
wrong** (semicolon extracts reported as 1 column; then a data row
mistaken for the header, which produced four confidently wrong column
counts). This module adds a DECISION on top of `discover_layout`, never
a second parser.

WHAT IT CHECKS, and why each check earns its place
--------------------------------------------------
Each rule below exists because the archive really contains the defect.

1. `UNREADABLE` - the file's header cannot be read at all.
2. `EMPTY_HEADER` - measured: a 60-byte 'final_dataset.csv' stub whose
   header exists but whose file holds no data rows.
3. `WRONG_ENCODING` - measured: all 17 `FBL1N_1885/raw/*.txt` files are
   **UTF-16LE**. Read as UTF-8 they do NOT raise; they return headers
   with a NUL between every character and still report a plausible
   column count. A silently garbled name is the dangerous outcome, so
   the encoding is taken from the BOM and a mismatch is a FAILURE.
4. `BLANK_HEADER` - measured: FBL1N_6400 positions 162-166 are blank
   and carry real data (ZZVBUND 60,604 populated rows, ZZKOSTL 348,520,
   ZZAUFNR 14,405, ZZPROJK 235,826, ZZPRCTR 860,645). A blank-named
   column must never be processed as if nameless; it must be NAMED from
   evidence first.
5. `DUPLICATE_LABEL` - measured: FBL1N_6400 has `User Name` at 24/37,
   `Vendor` at 28/84, `Cleared/open items symbol` at 29/100 (Q20); ME2N_6400
   has 13 duplicate groups with `item category` three times. A duplicate
   label is NOT automatically fatal - it is fatal only for the columns
   that share it, which is why the verdict is per-column.
6. `BOM_IN_FIRST_LABEL` - measured: an unstripped BOM makes FBL1N's
   first column `﻿Company Code`, which never matches
   `Company Code`, so the column carrying COMPANY IDENTITY silently
   fails to resolve. `discover_layout` strips it; this asserts it did.

THE CENTRAL RULE
----------------
A duplicate or blank label makes **those columns** unprocessable, not
the dataset. Measured consequence: FBL1N_6400 was refused outright over
6 ambiguous columns while 0 of the 13 columns its report actually needs
were ambiguous - 1,392,252 reconciled records withheld over columns
nobody had asked to see. So `require_processable` takes the columns a
caller INTENDS to use and judges exactly those.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Final

from app.columns.discovery import (
    DiscoveredLayout,
    DiscoveryError,
    discover_layout,
    normalise_label,
)


class HeaderFailure(str, Enum):
    """Why a header, or one of its columns, cannot be processed."""

    UNREADABLE = "UNREADABLE"
    EMPTY_HEADER = "EMPTY_HEADER"
    WRONG_ENCODING = "WRONG_ENCODING"
    BLANK_HEADER = "BLANK_HEADER"
    DUPLICATE_LABEL = "DUPLICATE_LABEL"
    BOM_IN_FIRST_LABEL = "BOM_IN_FIRST_LABEL"


#: ZERO WIDTH NO-BREAK SPACE. NFKC does not remove it and `str.split()`
#: does not treat it as whitespace, so it must be tested for explicitly.
_BOM: Final = "﻿"


class HeaderGateError(RuntimeError):
    """Raised by `require_processable`. Carries the verdict, so a caller
    that catches it can still report precisely what failed."""

    def __init__(self, report: HeaderReport, requested: tuple[str, ...]) -> None:
        self.report = report
        self.requested = requested
        super().__init__(report.explain_refusal(requested))


@dataclass(frozen=True)
class HeaderReport:
    """The gate's verdict for one source file.

    `ok` means every column is individually processable. It is
    deliberately NOT the thing callers gate on - use
    `require_processable`, which judges the columns actually wanted.
    """

    dataset_id: str
    t_code: str
    source_file: str
    encoding: str
    delimiter: str
    column_count: int
    convention: str
    #: label (normalised) -> the 1-based positions sharing it
    duplicate_labels: dict[str, tuple[int, ...]] = field(default_factory=dict)
    blank_positions: tuple[int, ...] = field(default=())
    failures: tuple[HeaderFailure, ...] = field(default=())
    #: Position -> name, for every column that IS unambiguously named.
    usable_columns: dict[int, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.failures

    @property
    def unprocessable_positions(self) -> frozenset[int]:
        """Positions no caller may process: blank, or sharing a label."""
        out = set(self.blank_positions)
        for positions in self.duplicate_labels.values():
            out.update(positions)
        return frozenset(out)

    def position_of(self, label: str) -> int | None:
        """The single position carrying `label`, or None if it is absent
        or ambiguous. Case- and punctuation-insensitive, because the same
        business column is spelled `Amount in Local Currency` in the 6400
        extract and `Amount in local currency` in the 1885 one."""
        want = normalise_label(label)
        if want in self.duplicate_labels:
            return None
        for pos, name in self.usable_columns.items():
            if normalise_label(name) == want:
                return pos
        return None

    def explain(self) -> str:
        parts = [
            f"{self.dataset_id}: {self.column_count} columns",
            f"{self.convention}",
            f"{self.encoding}",
        ]
        if self.duplicate_labels:
            dups = ", ".join(
                f"{lbl!r}@{list(pos)}" for lbl, pos in sorted(self.duplicate_labels.items())
            )
            parts.append(f"duplicate labels: {dups}")
        if self.blank_positions:
            parts.append(f"blank at {list(self.blank_positions)}")
        if self.failures:
            parts.append("FAILURES: " + ",".join(f.value for f in self.failures))
        return " | ".join(parts)

    def explain_refusal(self, requested: tuple[str, ...]) -> str:
        """A refusal names the columns at fault and nothing else."""
        bad: list[str] = []
        for label in requested:
            want = normalise_label(label)
            if want in self.duplicate_labels:
                bad.append(
                    f"{label!r} is ambiguous - positions "
                    f"{list(self.duplicate_labels[want])} share this label"
                )
            elif self.position_of(label) is None:
                bad.append(f"{label!r} is not present in the header")
        detail = "; ".join(bad) if bad else ", ".join(f.value for f in self.failures)
        return (
            f"{self.dataset_id} cannot be processed for the requested "
            f"columns: {detail}. Header read from {self.source_file} "
            f"({self.column_count} columns, {self.encoding})."
        )


def detect_encoding(path: Path) -> str:
    """The file's encoding, from its own first bytes - never assumed.

    Measured: the `.csv` deliverables carry a UTF-8 BOM and the 1885
    `raw/*.txt` files are UTF-16LE. Guessing either way produces column
    names that are wrong without being obviously wrong.
    """
    with open(path, "rb") as fh:
        first = fh.read(4)
    if first[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    return "utf-8-sig"


def inspect_header(
    *, t_code: str, dataset_id: str, source_file: Path | str
) -> HeaderReport:
    """Read ONE header and judge every column in it. Never processes data.

    Delegates the parsing entirely to `discover_layout`, which already
    handles every convention the archive really uses.
    """
    path = Path(source_file)
    try:
        encoding = detect_encoding(path)
    except OSError:
        return HeaderReport(
            dataset_id=dataset_id,
            t_code=t_code,
            source_file=str(path).replace("\\", "/"),
            encoding="unknown",
            delimiter="",
            column_count=0,
            convention="UNKNOWN",
            failures=(HeaderFailure.UNREADABLE,),
        )

    try:
        layout: DiscoveredLayout = discover_layout(
            t_code=t_code,
            dataset_id=dataset_id,
            source_file=path,
            encoding=encoding,
        )
    except DiscoveryError:
        return HeaderReport(
            dataset_id=dataset_id,
            t_code=t_code,
            source_file=str(path).replace("\\", "/"),
            encoding=encoding,
            delimiter="",
            column_count=0,
            convention="UNKNOWN",
            failures=(HeaderFailure.EMPTY_HEADER,),
        )

    failures: list[HeaderFailure] = []

    # A NUL in a header name is the UTF-16-read-as-single-byte signature.
    # Checked on the ORIGINAL header text, because a label may be None.
    if any("\x00" in c.original_header for c in layout.columns):
        failures.append(HeaderFailure.WRONG_ENCODING)

    if layout.columns and _BOM in layout.columns[0].original_header:
        failures.append(HeaderFailure.BOM_IN_FIRST_LABEL)

    blanks = tuple(
        c.position for c in layout.columns if not c.original_header.strip()
    )
    if blanks:
        failures.append(HeaderFailure.BLANK_HEADER)

    named = [c for c in layout.columns if c.original_header.strip()]
    counts = Counter(normalise_label(c.original_header) for c in named)
    duplicates = {
        label: tuple(
            c.position
            for c in named
            if normalise_label(c.original_header) == label
        )
        for label, n in counts.items()
        if n > 1
    }
    if duplicates:
        failures.append(HeaderFailure.DUPLICATE_LABEL)

    ambiguous = {p for positions in duplicates.values() for p in positions}
    usable = {
        c.position: c.original_header.strip()
        for c in named
        if c.position not in ambiguous
    }

    return HeaderReport(
        dataset_id=dataset_id,
        t_code=t_code,
        source_file=str(path).replace("\\", "/"),
        encoding=encoding,
        delimiter=layout.delimiter,
        column_count=len(layout.columns),
        convention=layout.convention.value,
        duplicate_labels=duplicates,
        blank_positions=blanks,
        failures=tuple(failures),
        usable_columns=usable,
    )


def require_processable(
    report: HeaderReport, requested_labels: tuple[str, ...]
) -> dict[str, int]:
    """Resolve `requested_labels` to positions, or RAISE.

    Raises rather than returning a bool, and offers **no** `force`,
    `allow_ambiguous` or `skip_check` parameter: a gate with a bypass is
    a gate in name only, and the same reasoning already applies to
    `assert_connection_is_safe`.

    Judges only the columns asked for. A dataset with ambiguous columns
    elsewhere is still processable for the columns that are unambiguous -
    which is exactly the FBL1N_6400 case: 3 duplicated labels over 6
    positions, and 0 of the 13 report columns among them.
    """
    blocking = {
        HeaderFailure.UNREADABLE,
        HeaderFailure.EMPTY_HEADER,
        HeaderFailure.WRONG_ENCODING,
        HeaderFailure.BOM_IN_FIRST_LABEL,
    }
    if blocking.intersection(report.failures):
        raise HeaderGateError(report, requested_labels)

    resolved: dict[str, int] = {}
    for label in requested_labels:
        pos = report.position_of(label)
        if pos is None:
            raise HeaderGateError(report, requested_labels)
        resolved[label] = pos
    return resolved
