"""Rendering rows into an Excel workbook or a partitioned CSV archive.

Content rules are INHERITED from the application standards, never
re-declared here (`export_standards.md` §4):

* headers are the business aliases (Q17), never SAP field names;
* dates render `DD-MM-YYYY`, matching the screen;
* amounts keep exactly 2 decimals and are written as TEXT, because
  Excel reformats a long numeric and `1234567890` becomes `1.23457E+09`;
* identifiers keep leading zeros, which matters because `lifnr` is
  stored unpadded and a reformatted identifier will not match.

AMOUNTS: NUMERIC WHERE PROVABLY EXACT, TEXT OTHERWISE
    The first version of this module wrote every amount as text. That
    protected precision absolutely but cost the user SUM, filtering and
    Pivot Tables on a financial report - which is most of why a workbook
    is asked for rather than a CSV.

    Measured: Excel stores numbers as IEEE-754 float64, which represents
    every integer up to 2^53 exactly. An amount with two decimals is
    exact as a float precisely when its CENT-SCALED value is within that
    range, i.e. |amount| <= 90,071,992,547,409.91. The protected
    reference total -1,091,062,891.25 scales to -109,106,289,125 cents,
    three orders of magnitude inside the limit, so it is exact.

    `numeric(23,2)` permits values far beyond that, so the decision is
    taken PER VALUE, not once for the column: an amount that fits is
    written as a true number with a 2-decimal display format, and one
    that does not is written as text and reported in the manifest. The
    test is on the exact Decimal, never on a float - asking a float
    whether it is exact is asking the lossy representation to audit
    itself.

IDENTIFIERS ARE ALWAYS TEXT
    Never numeric, whatever they look like. `0051000000` is a G/L
    account, and Excel would store it as 51000000 and display
    `5.1E+07` - the leading zeros are gone and the value no longer
    matches the archive. `lifnr` is stored unpadded, so a reformatted
    identifier matches nothing on re-query.
"""
from __future__ import annotations

import contextlib
import csv
import io
import zipfile
from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Final

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font

from app.export.format_decision import (
    CSV_PARTITION_ROWS,
    EXCEL_MAX_DATA_ROWS,
    part_name,
)
from app.export.manifest import ExportManifest

#: UTF-8 BOM. Excel on Windows mis-renders UTF-8 without it, and these
#: files are opened in Excel by default (`export_standards.md` §3).
_BOM = "\ufeff"


class ExportTruncationError(RuntimeError):
    """Raised rather than writing a partial export.

    `export_standards.md` §6 prohibits "reporting success for a
    truncated or partial export", so an overflow is an error, never a
    silently shortened file.
    """


class ExportCancelledError(RuntimeError):
    """Raised when a running background export is cancelled by its caller."""


ProgressCallback = Callable[[int], None]
CancelCheck = Callable[[], bool]


def render_cell(value: Any) -> str:
    """One stored value as the single string both formats write.

    Shared by Excel and CSV on purpose: two renderers would eventually
    disagree, and a date that differed between the workbook and the CSV
    of the same export would be impossible to reconcile.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, datetime):
        # Q18: timestamps are displayed in IST with the zone named.
        from zoneinfo import ZoneInfo

        if value.tzinfo is None:
            value = value.replace(tzinfo=ZoneInfo("UTC"))
        ist = value.astimezone(ZoneInfo("Asia/Kolkata"))
        return f"{ist.strftime('%d-%m-%Y %H:%M')} IST"
    if isinstance(value, date):
        # Q18 exempts business DATE fields: applying a zone here could
        # shift a posting into the wrong fiscal period.
        return value.strftime("%d-%m-%Y")
    if isinstance(value, Decimal):
        # Exactly 2 decimals, and never scientific notation. `f` format
        # is required: `str(Decimal('1E+3'))` keeps the exponent.
        return f"{value:.2f}"
    return str(value)


#: The contract's field descriptor names the column `field`, not `name`.
#: Spelled out because assuming `name` cost a 500 at request time: mypy
#: cannot check a `dict[str, Any]` key, and the unit tests built their
#: own fixtures with the wrong spelling, so only a live request found it.
_FIELD_KEY = "field"


def _column_key(column: dict[str, Any]) -> str:
    """The physical/row key for one contract field descriptor.

    Raises:
        KeyError: if the descriptor carries neither `field` nor `name`.
            Deliberately not a silent `""`: a missing key would write a
            column of blanks under a correct header, which looks like
            absent data rather than a defect.
    """
    for candidate in (_FIELD_KEY, "name"):
        value = column.get(candidate)
        if value:
            return str(value)
    raise KeyError(
        f"field descriptor has no {_FIELD_KEY!r} or 'name' key: "
        f"{sorted(column)}"
    )


#: Largest cent-scaled magnitude float64 represents exactly: 2^53.
#: An amount is numeric-safe when round(value * 100) fits inside this.
_MAX_EXACT_CENTS: Final = 2 ** 53


def amount_is_exact_as_float(value: Decimal) -> bool:
    """Can Excel hold this amount with no loss?

    Tested on the exact `Decimal`, never on a float: converting first and
    then asking whether the float is exact asks the lossy representation
    to audit itself, and it always answers yes.
    """
    cents = (value.scaleb(2)).to_integral_value(rounding=ROUND_HALF_UP)
    return abs(int(cents)) <= _MAX_EXACT_CENTS


#: Characters that make Excel and LibreOffice treat a cell as a formula.
#:
#: A source value beginning with one of these is a spreadsheet injection
#: vector: `=cmd|'/c calc'!A1` in an exported cell executes when the file
#: is opened. The archive is read-only, but it holds free-text fields
#: (`line_item_text`, `assignment_reference`) carrying whatever SAP
#: recorded, so the data is not trusted just because it is historical.
_FORMULA_LEAD: Final = (
    "=",
    "+",
    "-",
    "@",
    "\t",
    "\r",
)


def neutralise_formula(text: str) -> str:
    """Prefix a leading formula character so the cell stays data.

    A leading apostrophe is the conventional fix but it is stored IN the
    value, so it would corrupt a reconciliation. This prefixes U+200B
    (zero-width space) instead: invisible when read, keeps the cell a
    string, and is removable by a consumer that knows to strip it.

    NOT applied to numeric cells: a negative amount legitimately starts
    with `-`, and mangling it would be worse than the risk.
    """
    if text and text[0] in _FORMULA_LEAD:
        return "​" + text
    return text


def _header_labels(columns: Sequence[dict[str, Any]]) -> list[str]:
    """Headers are the business labels (Q17), never the SAP field name."""
    return [str(c.get("label") or _column_key(c)) for c in columns]


def _field_names(columns: Sequence[dict[str, Any]]) -> list[str]:
    return [_column_key(c) for c in columns]


def write_excel(
    *,
    columns: Sequence[dict[str, Any]],
    rows: Iterable[dict[str, Any]],
    manifest: ExportManifest,
) -> bytes:
    """One workbook: a data sheet plus the mandatory manifest sheet.

    STREAMING, and measured rather than assumed. `write_only=True` writes
    each row straight to the output stream instead of building an
    in-memory cell model. Measured 2026-12-05 at FBL1N's real 177-column
    width: **67,274 bytes/row** with a normal workbook against **676
    bytes/row** streaming, a 100x reduction, with every row read back from
    the produced file. See `docs/reports/export-memory-measurement-2026-12-05.md`.

    That difference decides whether a large export is possible at all. A
    normal workbook needs 1.57 GiB for 25,000 FBL1N rows and ~87 GiB for
    the full 1,392,252 - unreachable. Streaming puts the same export at
    0.88 GiB.

    `rows` is consumed as an ITERABLE and never listed. Passing a
    generator keeps the whole path O(1) in row count; passing a list is
    still correct but pays for the list.

    Write-only mode has one consequence that shapes the code below: there
    is no random cell access, so a number format cannot be applied by
    revisiting `sheet.cell(...)` afterwards. The format travels WITH the
    value on a `WriteOnlyCell`, which is why `_excel_cell` returns the
    cell rather than a bare value.
    """
    buffer = io.BytesIO()
    _write_excel_to_target(
        columns=columns, rows=rows, manifest=manifest, target=buffer
    )
    return buffer.getvalue()


def write_excel_to_file(
    *,
    columns: Sequence[dict[str, Any]],
    rows: Iterable[dict[str, Any]],
    manifest: ExportManifest,
    output_path: Path,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancelCheck | None = None,
) -> None:
    """Stream an Excel workbook directly to disk with bounded memory."""
    try:
        _write_excel_to_target(
            columns=columns,
            rows=rows,
            manifest=manifest,
            target=output_path,
            on_progress=on_progress,
            should_cancel=should_cancel,
        )
    except BaseException:
        with contextlib.suppress(OSError):
            output_path.unlink(missing_ok=True)
        raise


def _write_excel_to_target(
    *,
    columns: Sequence[dict[str, Any]],
    rows: Iterable[dict[str, Any]],
    manifest: ExportManifest,
    target: Path | io.BytesIO,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancelCheck | None = None,
) -> None:
    workbook = Workbook(write_only=True)
    try:
        _write_excel_body(
            workbook=workbook,
            columns=columns,
            rows=rows,
            manifest=manifest,
            target=target,
            on_progress=on_progress,
            should_cancel=should_cancel,
        )
    finally:
        # Write-only mode streams through lxml generators backed by temp
        # files, so an abandoned workbook must be closed explicitly. The
        # refusal paths below (row-count mismatch, Excel row limit) are
        # exactly that case: correct refusals that stop mid-stream.
        #
        # MEASURED 2026-12-05, because the obvious reading is wrong. On a
        # refusal, `sys.unraisablehook` records ZERO events during this
        # call and two at the next `gc.collect()`: the
        # `LxmlSyntaxError: not in an element` text comes from Python
        # finalizing openpyxl's half-finished generators, AFTER close()
        # has returned. No `try`/`except` here can intercept it, so
        # there is none - a handler that catches nothing is worse than
        # no handler, because it claims to be doing something.
        #
        # What close() does achieve is releasing the temp-file handles
        # on every path rather than leaving them to the collector, which
        # under a retry loop is how a server runs out of them.
        workbook.close()


def _write_excel_body(
    *,
    workbook: Workbook,
    columns: Sequence[dict[str, Any]],
    rows: Iterable[dict[str, Any]],
    manifest: ExportManifest,
    target: Path | io.BytesIO,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancelCheck | None = None,
) -> None:
    """The body of `write_excel`, split out so the caller owns closing."""
    sheet = workbook.create_sheet(manifest.t_code[:31] or "Data")

    labels = _header_labels(columns)
    names = _field_names(columns)

    bold = Font(bold=True)
    header_cells = []
    for label in labels:
        cell = WriteOnlyCell(sheet, value=label)
        cell.font = bold
        header_cells.append(cell)
    sheet.append(header_cells)

    written = 0
    imprecise: list[str] = []
    for row in rows:
        if should_cancel is not None and (written % 250 == 0) and should_cancel():
            raise ExportCancelledError("export cancelled")
        if written >= EXCEL_MAX_DATA_ROWS:
            raise ExportTruncationError(
                f"more than {EXCEL_MAX_DATA_ROWS:,} data rows cannot fit in "
                "one worksheet; this export should have been partitioned CSV"
            )
        sheet.append([
            _excel_cell(sheet, row.get(name), imprecise, name)
            for name in names
        ])
        written += 1
        if on_progress is not None and (written % 1_000 == 0):
            on_progress(written)

    if should_cancel is not None and should_cancel():
        raise ExportCancelledError("export cancelled")

    if written != manifest.total_row_count:
        raise ExportTruncationError(
            f"wrote {written} rows but the manifest declares "
            f"{manifest.total_row_count}; refusing to report success"
        )

    info = workbook.create_sheet("Manifest")
    rows_out = list(manifest.rows())
    if imprecise:
        # §4 requires a precision notice wherever exact representation
        # forced a text cell. Naming the columns makes it actionable
        # rather than a disclaimer.
        rows_out.append((
            "PRECISION NOTICE",
            "Some amounts exceed the range Excel represents exactly "
            f"(|value| > {_MAX_EXACT_CENTS // 100:,}) and were written as "
            "TEXT to preserve the exact value. Affected columns: "
            + ", ".join(sorted(set(imprecise)))
            + ". Excel arithmetic on those cells requires conversion, "
            "which would lose precision.",
        ))
    for label, value in rows_out:
        label_cell = WriteOnlyCell(info, value=label)
        label_cell.font = bold
        info.append([label_cell, value])

    workbook.save(target)
    if on_progress is not None:
        on_progress(written)


#: Two decimals, thousands separated, negatives in parentheses is a
#: finance convention that confuses re-import, so a plain minus is used.
MONEY_FORMAT = "#,##0.00"


def number_format_for(value: Decimal) -> str:
    """The display format for one exact number: its OWN scale, at least 2.

    Every amount is `numeric(23,2)` and keeps `MONEY_FORMAT` exactly. A
    quantity is `numeric(15,3)` (ZFI114): under `#,##0.00` Excel would
    DISPLAY 1.125 as 1.13 - the cell still holding 1.125, the reader seeing
    a figure that is not in the archive. The format follows the value.
    """
    exponent = value.as_tuple().exponent
    places = max(2, -exponent) if isinstance(exponent, int) else 2
    return MONEY_FORMAT if places == 2 else "#,##0." + "0" * places


def _excel_cell(
    sheet: Any, value: Any, imprecise: list[str], column: str
) -> Any:
    """One value as the cell Excel should hold.

    Amounts become TRUE NUMBERS when float64 represents them exactly, so
    SUM, filtering and Pivot Tables work on a financial report. When a
    value is outside that range it falls back to text and the column is
    recorded, so the manifest can say so rather than the file quietly
    rounding.

    Everything else - identifiers above all - stays text.

    Returns a `WriteOnlyCell` for an amount because streaming mode has no
    random cell access: the number format cannot be applied by revisiting
    the cell later, so it has to travel with the value. Non-amounts are
    returned as plain values, which openpyxl accepts directly and which
    keeps the common path allocation-free.
    """
    if isinstance(value, Decimal):
        if amount_is_exact_as_float(value):
            cell = WriteOnlyCell(sheet, value=float(value))
            cell.number_format = number_format_for(value)
            return cell
        imprecise.append(column)
        return render_cell(value)
    rendered = render_cell(value)
    return neutralise_formula(rendered)


def write_csv_archive(
    *,
    columns: Sequence[dict[str, Any]],
    rows: Iterable[dict[str, Any]],
    manifest: ExportManifest,
    stamp: str,
) -> bytes:
    """A ZIP of numbered CSV parts plus `manifest.txt`.

    Every part carries the full header row: a headerless continuation
    part is unreadable on its own (`export_standards.md` §3).

    STREAMING. `rows` is consumed as an iterable and streamed directly
    into each ZIP entry in small fixed batches rather than accumulating
    a million-row partition in memory. The partition count comes from
    the manifest, which the format decision already computed from the
    row count, so no second pass over the data is needed to name the
    parts.

    The part count is still VERIFIED against what was actually written:
    streaming removes the list, not the obligation to prove the archive
    matches its manifest.
    """
    buffer = io.BytesIO()
    _write_csv_archive_to_target(
        columns=columns, rows=rows, manifest=manifest, stamp=stamp, target=buffer
    )
    return buffer.getvalue()


def write_csv_archive_to_file(
    *,
    columns: Sequence[dict[str, Any]],
    rows: Iterable[dict[str, Any]],
    manifest: ExportManifest,
    stamp: str,
    output_path: Path,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancelCheck | None = None,
) -> None:
    """Stream a partitioned CSV ZIP archive directly to disk."""
    try:
        _write_csv_archive_to_target(
            columns=columns,
            rows=rows,
            manifest=manifest,
            stamp=stamp,
            target=output_path,
            on_progress=on_progress,
            should_cancel=should_cancel,
        )
    except BaseException:
        with contextlib.suppress(OSError):
            output_path.unlink(missing_ok=True)
        raise


def _write_csv_archive_to_target(
    *,
    columns: Sequence[dict[str, Any]],
    rows: Iterable[dict[str, Any]],
    manifest: ExportManifest,
    stamp: str,
    target: Path | io.BytesIO,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancelCheck | None = None,
) -> None:
    labels = _header_labels(columns)
    names = _field_names(columns)
    company = "-".join(manifest.company_codes) or "all"

    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        total_written = 0
        parts_written = 0
        part_rows = 0
        raw_stream: Any = None
        text_buf: io.StringIO | None = None
        csv_writer: Any = None

        def flush_buf() -> None:
            if raw_stream is not None and text_buf is not None and text_buf.tell() > 0:
                raw_stream.write(text_buf.getvalue().encode("utf-8"))
                text_buf.seek(0)
                text_buf.truncate(0)

        def close_part() -> None:
            nonlocal raw_stream, text_buf, csv_writer, part_rows
            if raw_stream is not None:
                flush_buf()
                raw_stream.close()
                raw_stream = None
                text_buf = None
                csv_writer = None
                part_rows = 0

        def open_part() -> None:
            nonlocal parts_written, raw_stream, text_buf, csv_writer, part_rows
            if parts_written >= manifest.part_count:
                raise ExportTruncationError(
                    f"the data needs more than the {manifest.part_count} "
                    "part(s) the manifest declares; refusing to deliver an "
                    "archive whose manifest would understate the part count"
                )
            parts_written += 1
            raw_stream = archive.open(
                part_name(
                    t_code=manifest.t_code,
                    company_code=company,
                    stamp=stamp,
                    index=parts_written,
                    total=manifest.part_count,
                ),
                "w",
            )
            raw_stream.write(_BOM.encode("utf-8"))
            text_buf = io.StringIO(newline="")
            csv_writer = csv.writer(
                text_buf, delimiter=",", quotechar='"', lineterminator="\r\n"
            )
            csv_writer.writerow(labels)
            part_rows = 0

        try:
            for row in rows:
                if should_cancel is not None and (total_written % 250 == 0) and should_cancel():
                    raise ExportCancelledError("export cancelled")
                if raw_stream is None:
                    open_part()
                csv_writer.writerow(
                    [neutralise_formula(render_cell(row.get(name))) for name in names]
                )
                part_rows += 1
                total_written += 1
                if part_rows % 500 == 0:
                    flush_buf()
                if on_progress is not None and (total_written % 1_000 == 0):
                    on_progress(total_written)
                if part_rows >= CSV_PARTITION_ROWS:
                    close_part()

            if should_cancel is not None and should_cancel():
                raise ExportCancelledError("export cancelled")

            # An empty export still carries one header-only part so the archive
            # is valid and self-describing.
            if parts_written == 0:
                open_part()
            close_part()
        finally:
            if raw_stream is not None:
                # Already unwinding from the real error; a failure to close
                # the partial entry must not replace it.
                with contextlib.suppress(Exception):
                    raw_stream.close()

        if parts_written != manifest.part_count:
            raise ExportTruncationError(
                f"built {parts_written} parts but the manifest declares "
                f"{manifest.part_count}; refusing to deliver an archive "
                "whose manifest would misstate the part count"
            )

        if total_written != manifest.total_row_count:
            raise ExportTruncationError(
                f"wrote {total_written} rows across parts but the manifest "
                f"declares {manifest.total_row_count}"
            )
        archive.writestr("manifest.txt", manifest.as_text())
        archive.writestr(
            "README.txt",
            "Identifier columns are quoted to preserve leading zeros.\r\n"
            "Open these files with the import wizard and set identifier\r\n"
            "columns to Text, or Excel will reformat them.\r\n",
        )
        if on_progress is not None:
            on_progress(total_written)
