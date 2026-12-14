"""Read-only discovery of source column layouts.

Reads ONLY the header row of a source extract. Never opens a data row,
never writes to `Data/`, never modifies a source file.

The three header conventions are measured fact, not assumption
(docs/architecture/column-matching-engine-plan.md 2):

    LABEL_AND_TECH   'Posting Date (BUDAT)'   2 of 15 datasets
    BARE_TECH        'BLDAT'                  1 of 15 datasets
    LABEL_ONLY       'Posting Date'          12 of 15 datasets

Measured consequence: the SAP technical field name is recoverable for
431 of 2,312 column instances (18.6%). For the other 81.4% it is simply
not present in the source, which is why exact-field matching cannot be
the primary rule.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Final

#: 'Posting Date (BUDAT)' -> label 'Posting Date', field 'BUDAT'
#: `Label (FIELD)`, and also `Label (/NAMESPACE/FIELD)`.
#:
#: The namespace form was added after measuring the MKVZ/VCUST/ZLO04
#: extracts (2026-12-04): SAP add-on fields carry a slash-delimited
#: namespace - `/VSO/R_PALHGT`, `/BEV1/EMLGPFAND`, `/SAPCEM/DBER` - and the
#: original `[A-Z][A-Z0-9_]+` pattern rejected them, so 20 recoverable field
#: names across 4 files were being dropped. Silently discarding a field is
#: forbidden, so the pattern admits the namespace.
#:
#: `.*?` for the label is deliberately non-greedy but anchored to the LAST
#: parenthesised group, so a label that itself contains parentheses is kept
#: intact: `Expiration date (MA) (ZZFECHASISTMA)` yields label
#: 'Expiration date (MA)' and field 'ZZFECHASISTMA'.
_PAREN_TECH: Final = re.compile(
    r"^(?P<label>.*?)\s*\((?P<tech>/[A-Z0-9_]{1,10}/[A-Z0-9_]{1,29}"
    r"|[A-Z][A-Z0-9_]{1,29})\)\s*$"
)
#: 'BLDAT' - a bare SAP technical name
_BARE_TECH: Final = re.compile(r"^[A-Z][A-Z0-9_]{1,29}$")

#: Delimiters seen in the real extracts: comma, tab, semicolon, pipe.
_DELIMITERS: Final = ("\t", ",", ";", "|")

#: Majority share at which a dataset is called one convention rather than MIXED.
_CONVENTION_THRESHOLD: Final = 0.5

#: Magic bytes of the binary containers that sit beside the delimited
#: deliverables in `Data/`, so one can be REFUSED rather than parsed as
#: text. Detected by CONTENT, not by extension: a renamed file is still
#: the same bytes, and the archive's own naming is not reliable (a
#: 177-column deliverable and a 179-column table dump sit in one
#: directory, and `check_new_parser.csv` is not a deliverable).
#:
#: MEASURED 2026-12-06, and this is why the guard exists: reading
#: `MKVZ_6400_Export.xlsx` as text returned **2 columns** and
#: `VCUST_6400_Export.xlsx` returned **1**, with NO error - the zip
#: container's first bytes happen to split on a tab. A plausible wrong
#: answer is the most expensive failure in this project (the ad-hoc
#: scans that preceded this guard reported FBL1N_1885 as 16 columns
#: against a real 182, and KSB1_6400 as 1 against a real 139), so the
#: only safe behaviour is to refuse.
#:
#: Refusing costs nothing: measured, EVERY sheet of both workbooks has
#: an equivalent per-list CSV beside it (`MKVZ_6400_LFA1.csv` 187 cols
#: = sheet `LFA1`; `VCUST_6400_ADR6.csv` 15 = sheet `ADR6`), so the
#: workbook is a convenience copy and never the only source.
_BINARY_MAGIC: Final[tuple[tuple[bytes, str], ...]] = (
    (b"PK\x03\x04", "a zip container (xlsx/xlsm/docx/zip)"),
    (b"\xd0\xcf\x11\xe0", "a legacy OLE2 workbook (xls/doc/msg)"),
    (b"%PDF", "a PDF"),
    (b"\x89PNG", "a PNG image"),
    (b"\xff\xd8\xff", "a JPEG image"),
    (b"SQLite format 3\x00", "an SQLite database"),
)


def _refuse_if_binary(path: Path) -> None:
    """Raise `DiscoveryError` if `path` is not a delimited text file.

    Checked BEFORE any text decoding, because `errors="replace"` turns
    arbitrary bytes into a string that `sniff_delimiter` will happily
    split - which is exactly how a workbook came back as 2 columns.
    """
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError as exc:
        raise DiscoveryError(f"cannot read {path}: {exc}") from exc
    for magic, what in _BINARY_MAGIC:
        if head.startswith(magic):
            raise DiscoveryError(
                f"{path} is {what}, not a delimited text extract. "
                f"Read the per-list CSV beside it instead - every "
                f"sheet of the measured workbooks has one. Parsing "
                f"these bytes as text returns a plausible WRONG "
                f"column count rather than an error."
            )


class HeaderConvention(str, Enum):
    LABEL_ONLY = "LABEL_ONLY"
    BARE_TECH = "BARE_TECH"
    LABEL_AND_TECH = "LABEL_AND_TECH"
    MIXED = "MIXED"


class DiscoveryError(RuntimeError):
    """A source layout could not be read."""


@dataclass(frozen=True)
class DiscoveredColumn:
    """One physical column of one source layout.

    `position` is 1-based and is part of the column's identity: header
    text is NOT unique within a dataset (FBL1N_6400 has two columns both
    labelled 'Vendor' - the Q20 defect), so a name-keyed registry would
    collapse them.
    """

    position: int
    original_header: str
    label: str | None
    sap_field_name: str | None

    @property
    def has_technical_name(self) -> bool:
        return self.sap_field_name is not None


@dataclass(frozen=True)
class DiscoveredLayout:
    t_code: str
    dataset_id: str
    source_file_path: str
    delimiter: str
    convention: HeaderConvention
    header_fingerprint: str
    columns: tuple[DiscoveredColumn, ...] = field(default=())

    @property
    def column_count(self) -> int:
        return len(self.columns)

    def duplicate_label_positions(self) -> dict[str, tuple[int, ...]]:
        """Normalised label -> positions, for labels used more than once.

        These are Rule D (ambiguous) candidates by construction: a label
        that appears twice in one layout cannot identify a single concept.
        """
        seen: dict[str, list[int]] = {}
        for col in self.columns:
            key = normalise_label(col.original_header)
            seen.setdefault(key, []).append(col.position)
        return {k: tuple(v) for k, v in seen.items() if len(v) > 1}


def normalise_label(raw: str) -> str:
    """Lowercase, collapse non-alphanumerics. For comparison only.

    Never used as an identity: see DiscoveredColumn.position.
    """
    return re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")


def parse_header_cell(raw: str) -> tuple[str | None, str | None]:
    """Split one header cell into (label, sap_field_name).

    Returns (None, None) for a blank cell - 5 exist across the real
    extracts and they are retained, never dropped.
    """
    cell = raw.strip().strip('"').strip()
    if not cell:
        return None, None
    m = _PAREN_TECH.match(cell)
    if m:
        return m.group("label").strip() or None, m.group("tech")
    if _BARE_TECH.match(cell):
        return None, cell
    return cell, None


def classify_convention(columns: tuple[DiscoveredColumn, ...]) -> HeaderConvention:
    """Which convention a layout follows, by majority share."""
    if not columns:
        return HeaderConvention.MIXED
    n = len(columns)
    both = sum(1 for c in columns if c.label and c.sap_field_name)
    bare = sum(1 for c in columns if c.sap_field_name and not c.label)
    label = sum(1 for c in columns if c.label and not c.sap_field_name)
    if both / n > _CONVENTION_THRESHOLD:
        return HeaderConvention.LABEL_AND_TECH
    if bare / n > _CONVENTION_THRESHOLD:
        return HeaderConvention.BARE_TECH
    if label / n > _CONVENTION_THRESHOLD:
        return HeaderConvention.LABEL_ONLY
    return HeaderConvention.MIXED


def sniff_delimiter(header_line: str) -> str:
    """The delimiter that splits the header into the most fields."""
    return max(_DELIMITERS, key=header_line.count)


def fingerprint_header(columns: tuple[DiscoveredColumn, ...]) -> str:
    """SHA-256 over the normalised header: the LAYOUT's identity.

    A reordered or changed header produces a different fingerprint, which
    forces a NEW source_schema_version row rather than silently reusing
    the old positional mappings.
    """
    payload = "\x1f".join(f"{c.position}:{c.original_header.strip()}" for c in columns)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def discover_layout(
    *, t_code: str, dataset_id: str, source_file: Path | str, encoding: str = "utf-8-sig"
) -> DiscoveredLayout:
    """Read ONE header row. Read-only; never writes to the source tree.

    `utf-8-sig` by default because the real extracts carry a BOM, which
    would otherwise become part of the first column's name.
    """
    path = Path(source_file)
    _refuse_if_binary(path)
    try:
        with open(path, encoding=encoding, errors="replace", newline="") as fh:
            first = fh.readline()
    except OSError as exc:
        raise DiscoveryError(f"cannot read header of {path}: {exc}") from exc

    header_line = first.rstrip("\r\n")
    if not header_line.strip():
        raise DiscoveryError(f"{path} has an empty header row")

    delimiter = sniff_delimiter(header_line)
    cells = header_line.split(delimiter)
    columns: list[DiscoveredColumn] = []
    for idx, raw in enumerate(cells, start=1):
        label, tech = parse_header_cell(raw)
        columns.append(
            DiscoveredColumn(
                position=idx,
                original_header=raw.strip().strip('"'),
                label=label,
                sap_field_name=tech,
            )
        )
    cols = tuple(columns)
    return DiscoveredLayout(
        t_code=t_code,
        dataset_id=dataset_id,
        source_file_path=str(path).replace("\\", "/"),
        delimiter=delimiter,
        convention=classify_convention(cols),
        header_fingerprint=fingerprint_header(cols),
        columns=cols,
    )


def build_rosetta(layouts: list[DiscoveredLayout]) -> dict[str, set[str]]:
    """normalised label -> {SAP field names}, from layouts that expose both.

    A sibling dataset can resolve a label-only dataset's columns: measured,
    FBL5N_1885's header resolves 171 of FBL1N_6400's 177 labels (96.6%).

    A label mapping to MORE THAN ONE field is ambiguous - measured 29 such
    labels - so the value is a set, never a single field. Callers must treat
    len(value) > 1 as Rule D, not pick one.
    """
    out: dict[str, set[str]] = {}
    for layout in layouts:
        for col in layout.columns:
            if col.label and col.sap_field_name:
                out.setdefault(normalise_label(col.label), set()).add(col.sap_field_name)
    return out
