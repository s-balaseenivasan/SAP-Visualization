"""Wave C3: bounded-memory source parsing.

Requirements, and the measured reason each one exists
-----------------------------------------------------
C3 asks for bounded-memory CSV/Excel/TXT processing supporting "mixed
verified date formats, quoted multiline fields, duplicate headers, blank
headers, exact financial values and leading-zero identifiers", and
forbids reading whole files into memory, naive line splitting where
multiline quoted fields are possible, and silently discarding records.

Every one of those maps to something measured in THIS archive:

| requirement | measured reality |
|---|---|
| bounded memory | the largest single file is 7.08 GiB; the archive is 291 GiB |
| no naive line splitting | `.csv` deliverables are quoted; a quoted field may hold a newline |
| TAB-separated `.txt` | `job1021_MB51.txt` is tab-delimited with a header row |
| per-file BOM | `.csv` files begin `ef bb bf`; `.txt` files do not |
| duplicate headers | FBL1N_6400 has 4 groups, ME2N_6400 has 13 |
| blank headers | FBL1N_6400 has 5 at positions 161-165 |
| exact financial values | the protected reference is `-1,091,062,891.25` |
| leading zeros | `lifnr` is unpadded; a zero-padded query returns 0 rows |
| mixed date formats | at least three, varying PER COLUMN |

Design consequences that are not obvious
----------------------------------------
**Rows are returned as positional tuples, not dicts keyed by header.**
A dict silently collapses duplicate headers - FBL1N_6400 would lose one
of its two `vendor` columns and ME2N_6400 two of its three
`item_category` columns. Since a duplicate header is normal here, the
only safe row identity is POSITION, and the caller resolves meaning
through the registry using the verified layout.

**Nothing is parsed into a business type here.** This module yields raw
text cells. Date and decimal conversion is C4's job, because conversion
needs the verified per-column format, and a parser that guessed would
reintroduce exactly the silent misreading C1 refuses to allow.

**A short or long row is a finding, never a fix.** The measured KE5Z
defect came from a parser version that dropped a value; its successor
padded short rows. Padding is the right behaviour, but it must be
REPORTED, because a row whose width changed is evidence about the file.
"""
from __future__ import annotations

import csv
import io
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Final

#: Zero width no-break space. Appears as a UTF-8 BOM at the start of the
#: archive's `.csv` deliverables and not its `.txt` ones (measured).
BOM: Final[str] = "﻿"

#: csv's default field limit (131,072) is too small for this archive:
#: KE5Z rows carry long free-text `SGTXT` values. Raised per-parse rather
#: than globally so importing this module cannot change another module's
#: behaviour.
FIELD_SIZE_LIMIT: Final[int] = 10_000_000

#: Read this many bytes at a time. Bounded memory means peak usage is
#: independent of file size: the largest file here is 7.08 GiB.
READ_CHUNK_BYTES: Final[int] = 1 << 20


class RowIssue(str, Enum):
    """Something notable about one row. Never a reason to drop it."""

    #: Fewer cells than the header. Padded, and reported.
    SHORT_ROW = "SHORT_ROW"
    #: More cells than the header. Kept in full, and reported - the
    #: overflow may be a TAB inside a text field (the KE5Z mechanism).
    LONG_ROW = "LONG_ROW"
    #: The row held no non-empty cell.
    EMPTY_ROW = "EMPTY_ROW"
    #: A cell contained a character that could not be decoded.
    DECODE_REPLACEMENT = "DECODE_REPLACEMENT"


@dataclass(frozen=True)
class ParsedRow:
    """One source row, as text, with its position and any issues.

    `cells` is POSITIONAL. See the module docstring: a dict keyed by
    header would silently collapse the duplicate headers that are normal
    in this archive.
    """

    #: 1-based line number in the source file, header included, so it can
    #: be quoted in a quarantine report.
    source_line: int
    #: 1-based index among DATA rows, header excluded.
    record_number: int
    cells: tuple[str, ...]
    issues: tuple[RowIssue, ...] = ()

    @property
    def is_clean(self) -> bool:
        return not self.issues

    def cell(self, position: int) -> str:
        """The cell at a zero-based position, or '' if the row is short.

        Returns '' rather than raising: a short row is already recorded
        as a `SHORT_ROW` issue, and raising here would turn a reported
        anomaly into a crash mid-stream.
        """
        if 0 <= position < len(self.cells):
            return self.cells[position]
        return ""


@dataclass
class ParseStats:
    """Counters for one parse. Reported, never used to decide success."""

    rows_read: int = 0
    clean_rows: int = 0
    short_rows: int = 0
    long_rows: int = 0
    empty_rows: int = 0
    bytes_read: int = 0
    #: Bounded sample, so a pathological file cannot exhaust memory
    #: through its own error list.
    issue_samples: list[str] = field(default_factory=list)

    MAX_SAMPLES: int = 50

    def note(self, message: str) -> None:
        if len(self.issue_samples) < self.MAX_SAMPLES:
            self.issue_samples.append(message)

    def as_dict(self) -> dict[str, Any]:
        return {
            "rows_read": self.rows_read,
            "clean_rows": self.clean_rows,
            "short_rows": self.short_rows,
            "long_rows": self.long_rows,
            "empty_rows": self.empty_rows,
            "bytes_read": self.bytes_read,
            "issue_sample": list(self.issue_samples),
            "issue_sample_truncated": (
                len(self.issue_samples) >= self.MAX_SAMPLES
            ),
        }


class ParseError(RuntimeError):
    """The source could not be parsed at all.

    Distinct from a row issue: a row issue is reported and the row kept,
    while this means no reliable reading is possible. Raising beats
    returning a partial table that looks complete.
    """


def strip_bom(text: str) -> str:
    """Remove a leading BOM from a header cell.

    Measured: present in the archive's `.csv` deliverables, absent from
    its `.txt` ones, so it varies per file. Unstripped, FBL1N's first
    column is named `﻿Company Code` and never matches
    `Company Code` - and that column carries company identity.
    """
    return text.lstrip(BOM)


def sniff_delimiter(sample: str, *, candidates: str = ",\t;|") -> str | None:
    """Guess a delimiter from a header line, for ONBOARDING only.

    Returns None when the evidence is not clear, rather than defaulting
    to a comma. A dataset's delimiter belongs in its `ParsingConfig`
    after verification; this only helps a human propose one. Measured
    precedent for why a default is unsafe: the archive's `.txt` files are
    TAB-separated, and reading one as comma-separated yields a single
    enormous column per row - which parses "successfully".
    """
    counts = {c: sample.count(c) for c in candidates}
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    best, best_n = ranked[0]
    if best_n == 0:
        return None
    runner_up = ranked[1][1] if len(ranked) > 1 else 0
    if best_n <= runner_up:
        return None
    return best


def _normalise_headers(raw: Sequence[str]) -> tuple[str, ...]:
    """Header cells with a BOM stripped and outer whitespace trimmed.

    Blank headers are PRESERVED as empty strings. SAP inserts
    blank-headed columns when a TAB splits a text field, so dropping
    them would discard real data and shift every later position - the
    exact defect the KE5Z overlay exists to repair.
    """
    return tuple(strip_bom(h).strip() for h in raw)


def iter_delimited(
    path: Path,
    *,
    delimiter: str,
    encoding: str = "utf-8",
    quote_char: str = '"',
    has_header: bool = True,
    expected_columns: int | None = None,
    stats: ParseStats | None = None,
    cancel: Callable[[], bool] | None = None,
) -> Iterator[ParsedRow]:
    """Stream a delimited text file (CSV or TAB-separated TXT).

    Uses `csv.reader`, which handles quoted fields containing the
    delimiter, embedded quotes AND embedded newlines. C3 forbids naive
    line splitting precisely because a quoted field may span lines; a
    hand-rolled `split(delimiter)` would silently truncate such a record.

    Memory is bounded: the file is read through a buffered text stream
    and one row is yielded at a time. Nothing accumulates.

    The header is yielded as `record_number=0` only via `read_header`;
    this generator yields DATA rows. A short row is padded and reported,
    a long row kept whole and reported. Nothing is dropped.
    """
    st = stats if stats is not None else ParseStats()
    previous_limit = csv.field_size_limit()
    csv.field_size_limit(FIELD_SIZE_LIMIT)
    try:
        with path.open(
            "r", encoding=encoding, errors="replace", newline=""
        ) as handle:
            reader = csv.reader(
                handle, delimiter=delimiter, quotechar=quote_char
            )
            width = expected_columns
            record = 0
            header_consumed = not has_header
            for raw in reader:
                if cancel is not None and cancel():
                    return
                line_no = reader.line_num
                if not header_consumed:
                    # The FIRST row the reader yields is the header,
                    # whatever its line number. Keying off `line_num == 1`
                    # would be wrong for a header containing a quoted
                    # newline, which `csv.reader` correctly returns as one
                    # row spanning several lines.
                    header_consumed = True
                    if width is None:
                        width = len(_normalise_headers(raw))
                    continue
                record += 1
                st.rows_read += 1
                cells = tuple(raw)
                issues: list[RowIssue] = []

                if not any(c.strip() for c in cells):
                    issues.append(RowIssue.EMPTY_ROW)
                    st.empty_rows += 1
                elif width is not None:
                    if len(cells) < width:
                        issues.append(RowIssue.SHORT_ROW)
                        st.short_rows += 1
                        st.note(
                            f"line {line_no}: {len(cells)} cells, expected "
                            f"{width}; padded and kept"
                        )
                        cells = cells + ("",) * (width - len(cells))
                    elif len(cells) > width:
                        issues.append(RowIssue.LONG_ROW)
                        st.long_rows += 1
                        st.note(
                            f"line {line_no}: {len(cells)} cells, expected "
                            f"{width}; kept in full (a TAB inside a text "
                            "field produces this)"
                        )

                if "�" in "".join(cells):
                    issues.append(RowIssue.DECODE_REPLACEMENT)

                if not issues:
                    st.clean_rows += 1
                yield ParsedRow(
                    source_line=line_no,
                    record_number=record,
                    cells=cells,
                    issues=tuple(issues),
                )
    finally:
        csv.field_size_limit(previous_limit)


def read_header(
    path: Path,
    *,
    delimiter: str,
    encoding: str = "utf-8",
    quote_char: str = '"',
) -> tuple[str, ...]:
    """Read ONLY the header row. Reads no data rows.

    Used by C2, which must see the delivered header without opening a
    multi-GiB file beyond its first record.
    """
    previous_limit = csv.field_size_limit()
    csv.field_size_limit(FIELD_SIZE_LIMIT)
    try:
        with path.open(
            "r", encoding=encoding, errors="replace", newline=""
        ) as handle:
            reader = csv.reader(
                handle, delimiter=delimiter, quotechar=quote_char
            )
            for raw in reader:
                return _normalise_headers(raw)
    finally:
        csv.field_size_limit(previous_limit)
    raise ParseError(
        f"{path} has no header row, so its layout cannot be established. "
        "The deliverable is the authority on its own layout; an empty "
        "file provides no authority to consult."
    )


def iter_excel(
    path: Path,
    *,
    sheet: str | None = None,
    has_header: bool = True,
    expected_columns: int | None = None,
    stats: ParseStats | None = None,
    cancel: Callable[[], bool] | None = None,
) -> Iterator[ParsedRow]:
    """Stream an `.xlsx` workbook row by row.

    `read_only=True` is what makes this bounded: openpyxl streams the
    sheet instead of building the whole worksheet in memory.

    Cells are rendered to TEXT without interpretation. That matters more
    here than it looks: openpyxl returns real `datetime` and `float`
    objects, and a float is the wrong carrier for money (the protected
    reference `-1,091,062,891.25` must stay exact). So numbers are
    stringified without reformatting and dates rendered ISO, leaving the
    typed conversion to C4 where the verified per-column format lives.
    """
    try:
        import openpyxl
    except ImportError as exc:  # pragma: no cover - declared dependency
        raise ParseError(f"openpyxl is required to read {path}") from exc

    st = stats if stats is not None else ParseStats()
    workbook = openpyxl.load_workbook(
        path, read_only=True, data_only=True
    )
    try:
        if sheet is not None and sheet not in workbook.sheetnames:
            raise ParseError(
                f"{path} has no sheet named {sheet!r}; sheets are "
                f"{workbook.sheetnames}"
            )
        worksheet = workbook[sheet or workbook.sheetnames[0]]
        width = expected_columns
        record = 0
        for index, raw in enumerate(
            worksheet.iter_rows(values_only=True), start=1
        ):
            if cancel is not None and cancel():
                return
            if has_header and index == 1:
                if width is None:
                    width = len(
                        _normalise_headers([_excel_text(c) for c in raw])
                    )
                continue
            record += 1
            st.rows_read += 1
            cells = tuple(_excel_text(c) for c in raw)
            issues: list[RowIssue] = []
            if not any(c.strip() for c in cells):
                issues.append(RowIssue.EMPTY_ROW)
                st.empty_rows += 1
            elif width is not None:
                if len(cells) < width:
                    issues.append(RowIssue.SHORT_ROW)
                    st.short_rows += 1
                    st.note(
                        f"row {index}: {len(cells)} cells, expected "
                        f"{width}; padded and kept"
                    )
                    cells = cells + ("",) * (width - len(cells))
                elif len(cells) > width:
                    issues.append(RowIssue.LONG_ROW)
                    st.long_rows += 1
                    st.note(
                        f"row {index}: {len(cells)} cells, expected "
                        f"{width}; kept in full"
                    )
            if not issues:
                st.clean_rows += 1
            yield ParsedRow(
                source_line=index,
                record_number=record,
                cells=cells,
                issues=tuple(issues),
            )
    finally:
        workbook.close()


def _excel_text(value: Any) -> str:
    """Render one Excel cell as text without interpreting it.

    The rules, each for a measured reason:

    * `None` -> `""`. Excel's empty cell is not the string "None".
    * `bool` BEFORE `int` - `isinstance(True, int)` is True in Python,
      so checking int first would render booleans as "1"/"0".
    * `float` with an integral value -> no trailing ".0", because
      `1234.0` as an identifier would become "1234.0" and never match
      "1234".
    * `datetime`/`date` -> ISO. Not the display format: a locale-specific
      rendering is how `MM/DD` and `DD.MM` get confused.
    * everything else -> `str`, trimmed of outer whitespace only.

    It deliberately does NOT convert to `Decimal` or `date`. Typed
    conversion is C4's, where the verified per-column format is known.
    """
    import datetime as _dt

    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, _dt.datetime):
        if value.time() == _dt.time(0, 0):
            return value.date().isoformat()
        return value.isoformat()
    if isinstance(value, _dt.date):
        return value.isoformat()
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return repr(value)
    return str(value).strip()


def count_records(
    path: Path,
    *,
    delimiter: str,
    encoding: str = "utf-8",
    quote_char: str = '"',
    has_header: bool = True,
) -> int:
    """Count DATA rows without holding the file in memory.

    Uses the real CSV reader, not a line count: a quoted field may
    contain newlines, so `sum(1 for _ in handle)` over-counts. C1
    requires a verified record count before import, and an over-count
    would make a complete import look short.
    """
    total = 0
    for _ in iter_delimited(
        path,
        delimiter=delimiter,
        encoding=encoding,
        quote_char=quote_char,
        has_header=has_header,
    ):
        total += 1
    return total


def naive_line_count(text: str) -> int:
    """Line count by splitting on newlines. For CONTRAST only.

    Kept so a test can demonstrate the discrepancy against
    `count_records` on a file with a multiline quoted field. It exists to
    prove the forbidden approach is wrong, not to be used.
    """
    return len(text.splitlines())


def rows_from_text(
    text: str,
    *,
    delimiter: str,
    quote_char: str = '"',
    has_header: bool = True,
    expected_columns: int | None = None,
    stats: ParseStats | None = None,
) -> Iterator[ParsedRow]:
    """Parse delimited text from a string. For tests and small inputs.

    Shares the row-issue logic with `iter_delimited` by reading through
    the same `csv.reader` contract, so a test here is evidence about the
    file path too.
    """
    st = stats if stats is not None else ParseStats()
    reader = csv.reader(
        io.StringIO(text, newline=""),
        delimiter=delimiter,
        quotechar=quote_char,
    )
    width = expected_columns
    record = 0
    header_consumed = not has_header
    for raw in reader:
        if not header_consumed:
            # Same contract as `iter_delimited`: the first row yielded is
            # the header, regardless of how many LINES it spans.
            header_consumed = True
            if width is None:
                width = len(_normalise_headers(raw))
            continue
        record += 1
        st.rows_read += 1
        cells = tuple(raw)
        issues: list[RowIssue] = []
        if not any(c.strip() for c in cells):
            issues.append(RowIssue.EMPTY_ROW)
            st.empty_rows += 1
        elif width is not None:
            if len(cells) < width:
                issues.append(RowIssue.SHORT_ROW)
                st.short_rows += 1
                cells = cells + ("",) * (width - len(cells))
            elif len(cells) > width:
                issues.append(RowIssue.LONG_ROW)
                st.long_rows += 1
        if not issues:
            st.clean_rows += 1
        yield ParsedRow(
            source_line=reader.line_num,
            record_number=record,
            cells=cells,
            issues=tuple(issues),
        )
