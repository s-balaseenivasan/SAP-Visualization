"""Rendering rows into a printable PDF document.

A PDF is a PRINTABLE VIEW of the grid, never the reconcilable copy: its
cells are drawn text, not values, so the first page says to use Excel or
CSV for reconciliation. Everything else is inherited from the export
standards, exactly as the Excel and CSV writers inherit it:

* the first page is the full export manifest (`export_standards.md` §5);
* headers are the business labels (Q17), never SAP field names;
* every cell is rendered by `writer.render_cell`, the ONE renderer both
  other formats use, so a date or amount reads identically in all three;
* nothing is cut short. Long text WRAPS inside its cell rather than being
  clipped, and a report wider than the page continues on further COLUMN
  SETS - each repeating the first column so every printed row can still be
  identified - rather than dropping columns that did not fit;
* the row count written is verified against the manifest, and a mismatch
  raises rather than delivering a partial file.

Characters no available font can draw are COUNTED and reported on the
manifest page instead of disappearing silently.
"""
from __future__ import annotations

import io
import logging
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from app.export.format_decision import PDF_MAX_ROWS
from app.export.manifest import ExportManifest
from app.export.writer import (
    ExportTruncationError,
    _column_key,
    _header_labels,
    render_cell,
)

#: A3 landscape, millimetres.
PAGE_WIDTH_MM: Final = 420.0
MARGIN_MM: Final = 10.0
USABLE_WIDTH_MM: Final = PAGE_WIDTH_MM - 2 * MARGIN_MM

FONT_SIZE_PT: Final = 7.0
LINE_HEIGHT_MM: Final = 3.2
#: A column is never narrower than this (a header must stay legible) nor
#: wider than this (one free-text column must not take the whole page;
#: its text wraps instead).
MIN_COLUMN_MM: Final = 14.0
MAX_COLUMN_MM: Final = 70.0
CELL_PADDING_MM: Final = 2.4

#: Environment override: a directory holding the fonts below. Fonts are
#: looked up by file name so a server without Windows fonts can supply
#: DejaVu or Liberation instead.
FONT_DIR_ENV: Final = "EXPORT_PDF_FONT_DIR"

_FONT_DIRS: Final = (
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/TTF"),
)
#: (regular, bold) pairs, first found wins.
_PRIMARY_FONTS: Final = (
    ("arial.ttf", "arialbd.ttf"),
    ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
    ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf"),
)
#: Glyph fallbacks for scripts the primary font lacks (Chinese supplier
#: names, Indic text). Each is optional.
_FALLBACK_FONTS: Final = (
    ("msyh.ttc", "msyhbd.ttc"),
    ("Nirmala.ttc", "Nirmala.ttc"),
)


class PdfFontUnavailableError(RuntimeError):
    """No Unicode font could be found to draw the export with.

    Raised rather than falling back to a Latin-1 core font, which would
    replace or drop every character outside Latin-1 in the archive's text.
    """


@dataclass(frozen=True)
class _FontFile:
    family: str
    regular: Path
    bold: Path


def _font_dirs() -> tuple[Path, ...]:
    override = os.environ.get(FONT_DIR_ENV)
    return ((Path(override),) if override else ()) + _FONT_DIRS


def _find(names: tuple[str, str]) -> tuple[Path, Path] | None:
    for directory in _font_dirs():
        regular, bold = directory / names[0], directory / names[1]
        if regular.is_file():
            return regular, (bold if bold.is_file() else regular)
    return None


@lru_cache(maxsize=1)
def _fonts() -> tuple[_FontFile, tuple[_FontFile, ...]]:
    primary: _FontFile | None = None
    for names in _PRIMARY_FONTS:
        found = _find(names)
        if found:
            primary = _FontFile("Primary", *found)
            break
    if primary is None:
        raise PdfFontUnavailableError(
            "no Unicode font found for PDF export; set "
            f"{FONT_DIR_ENV} to a directory holding one of "
            + ", ".join(n for n, _ in _PRIMARY_FONTS)
        )
    fallbacks = []
    for index, names in enumerate(_FALLBACK_FONTS):
        found = _find(names)
        if found:
            fallbacks.append(_FontFile(f"Fallback{index}", *found))
    return primary, tuple(fallbacks)


@lru_cache(maxsize=8)
def _codepoints(path: Path) -> frozenset[int]:
    from fontTools.ttLib import TTCollection, TTFont

    if path.suffix.lower() == ".ttc":
        font = TTCollection(str(path), lazy=True).fonts[0]
    else:
        font = TTFont(str(path), lazy=True)
    try:
        return frozenset(font.getBestCmap() or {})
    finally:
        font.close()


def _drawable() -> frozenset[int]:
    primary, fallbacks = _fonts()
    out = set(_codepoints(primary.regular))
    for font in fallbacks:
        out |= _codepoints(font.regular)
    return frozenset(out)


def plan_column_bands(widths: Sequence[float]) -> list[list[int]]:
    """Split column indexes into page-wide bands, losing none.

    Column 0 is the anchor: it is repeated at the start of every later
    band so each printed row stays identifiable. Every other column
    appears in exactly one band, in display order.
    """
    if not widths:
        return [[]]
    anchor = widths[0]
    bands: list[list[int]] = [[0]]
    used = anchor
    for index in range(1, len(widths)):
        if used + widths[index] > USABLE_WIDTH_MM:
            bands.append([0, index])
            used = anchor + widths[index]
        else:
            bands[-1].append(index)
            used += widths[index]
    return bands


def write_pdf(
    *,
    columns: Sequence[dict[str, Any]],
    rows: Iterable[dict[str, Any]],
    manifest: ExportManifest,
) -> bytes:
    """One PDF: the manifest page, then each column band's table."""
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    # fpdf2/fontTools log every unsubsettable table and missing glyph at
    # INFO/WARNING; missing glyphs are counted and reported below instead.
    for name in ("fpdf", "fontTools"):
        logging.getLogger(name).setLevel(logging.ERROR)

    labels = _header_labels(columns)
    names = [_column_key(c) for c in columns]

    # Render every cell once. PDF_MAX_ROWS bounds this: at most 5,000
    # rows, which is the reason the bound exists.
    rendered: list[list[str]] = []
    numeric = [False] * len(names)
    for row in rows:
        if len(rendered) >= PDF_MAX_ROWS:
            raise ExportTruncationError(
                f"more than {PDF_MAX_ROWS:,} rows reached the PDF writer; "
                "refusing to deliver a partial document"
            )
        cells = []
        for i, name in enumerate(names):
            value = row.get(name)
            if isinstance(value, (Decimal, int, float)) and not isinstance(value, bool):
                numeric[i] = True
            cells.append(render_cell(value))
        rendered.append(cells)
    if len(rendered) != manifest.total_row_count:
        raise ExportTruncationError(
            f"wrote {len(rendered)} rows but the manifest declares "
            f"{manifest.total_row_count}"
        )

    drawable = _drawable()
    undrawable = sum(
        1
        for text in (*labels, *(c for r in rendered for c in r))
        for ch in text
        if ord(ch) not in drawable and not ch.isspace()
    )

    primary, fallbacks = _fonts()
    title = f"{manifest.t_code} - {manifest.dataset}"
    marker = "  |  SYNTHETIC DEVELOPMENT DATA" if manifest.synthetic else ""

    class _Doc(FPDF):
        def header(self) -> None:
            self.set_font(primary.family, "B", 8)
            self.cell(0, 5, f"{title}{marker}", new_x="LMARGIN", new_y="NEXT")
            self.ln(1)

        def footer(self) -> None:
            self.set_y(-8)
            self.set_font(primary.family, "", 7)
            self.cell(
                0, 4,
                f"Exported {manifest.exported_at_ist}  |  "
                f"Correlation ID {manifest.correlation_id}  |  "
                f"Page {self.page_no()} of {{nb}}",
                align="R",
            )

    pdf = _Doc(orientation="L", unit="mm", format="A3")
    pdf.set_margins(MARGIN_MM, MARGIN_MM, MARGIN_MM)
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.set_creator("Historical Data Archive")
    pdf.set_title(title)
    for font in (primary, *fallbacks):
        pdf.add_font(font.family, "", str(font.regular))
        pdf.add_font(font.family, "B", str(font.bold))
    if fallbacks:
        pdf.set_fallback_fonts([f.family for f in fallbacks])

    # Character widths, measured once per character and style. The data
    # pages are drawn directly (see below), and fpdf2's own table engine
    # measured 393 s for 5,000 rows x 120 columns - this path exists for
    # that reason.
    char_cache: dict[tuple[str, str], float] = {}
    primary_points = _codepoints(primary.regular)
    primary_chars = frozenset(chr(c) for c in primary_points)
    fallback_points = [(f.family, _codepoints(f.regular)) for f in fallbacks]
    family_cache: dict[str, str] = {}

    def family_for(ch: str) -> str:
        """The font that holds this character's glyph (primary first)."""
        family = family_cache.get(ch)
        if family is None:
            family = primary.family
            if ord(ch) not in primary_points:
                for name, points in fallback_points:
                    if ord(ch) in points:
                        family = name
                        break
            family_cache[ch] = family
        return family

    def char_width(ch: str, style: str) -> float:
        key = (ch, style)
        width = char_cache.get(key)
        if width is None:
            pdf.set_font(family_for(ch), style, FONT_SIZE_PT)
            width = pdf.get_string_width(ch)
            char_cache[key] = width
        return width

    def draw_text(x: float, y: float, text: str, style: str) -> None:
        """`FPDF.text` ignores fallback fonts, so a line mixing scripts
        is drawn as runs, each in the font that holds its glyphs."""
        if primary_chars.issuperset(text):
            pdf.set_font(primary.family, style, FONT_SIZE_PT)
            pdf.text(x, y, text)
            return
        run_family, run = family_for(text[0]), ""
        for ch in text:
            family = family_for(ch)
            if family != run_family and run:
                pdf.set_font(run_family, style, FONT_SIZE_PT)
                pdf.text(x, y, run)
                x += text_width(run, style)
                run = ""
            run_family = family
            run += ch
        pdf.set_font(run_family, style, FONT_SIZE_PT)
        pdf.text(x, y, run)

    def text_width(text: str, style: str = "") -> float:
        return sum(char_width(ch, style) for ch in text)

    def wrap(text: str, width: float, style: str = "") -> list[str]:
        """Greedy word wrap; a word longer than the cell breaks by
        character. Every character is kept - nothing is clipped."""
        # The tolerance absorbs float rounding: a column sized to its
        # longest value must not wrap that value by 1e-15 mm.
        inner = width - CELL_PADDING_MM + 0.01
        lines: list[str] = []
        for paragraph in text.split("\n"):
            if text_width(paragraph, style) <= inner:
                lines.append(paragraph)
                continue
            start = len(lines)
            line, used, last_space = "", 0.0, -1
            for ch in paragraph:
                w = char_width(ch, style)
                if used + w > inner and line:
                    if ch != " " and last_space > 0:
                        lines.append(line[:last_space])
                        line = line[last_space + 1:]
                    else:
                        lines.append(line)
                        line = ""
                    if ch == " " and not line:
                        used, last_space = 0.0, -1
                        continue
                    used = text_width(line, style)
                    last_space = line.rfind(" ")
                if ch == " ":
                    last_space = len(line)
                line += ch
                used += w
            # A trailing space that wrapped leaves an empty last line;
            # spaces draw nothing, so it would only add a blank row.
            if line.strip() or start == len(lines):
                lines.append(line)
        return lines or [""]

    # Column widths from the longest text in each column.
    widths: list[float] = []
    for i, label in enumerate(labels):
        longest = max((r[i] for r in rendered), key=len, default="")
        need = max(text_width(label, "B"), text_width(longest))
        widths.append(min(MAX_COLUMN_MM, max(MIN_COLUMN_MM, need + CELL_PADDING_MM)))
    bands = plan_column_bands(widths)

    # --- Page 1: manifest ---
    pdf.add_page()
    pdf.set_font(primary.family, "B", 14)
    pdf.cell(0, 9, f"{title} - export", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(primary.family, "", 9)
    pdf.multi_cell(
        0, 5,
        "This PDF is a printable view of the report. Use the Excel or CSV "
        "export to reconcile figures.",
        new_x="LMARGIN", new_y="NEXT",
    )
    pdf.ln(3)
    info = list(manifest.rows())
    info.append(("Columns", f"{len(labels):,} in {len(bands)} column set(s)"))
    if len(bands) > 1:
        info.append((
            "Column sets",
            f"The report is wider than one page, so it prints in "
            f"{len(bands)} column sets; each repeats '{labels[0]}' to "
            "identify the row.",
        ))
    if undrawable:
        info.append((
            "Characters not drawn",
            f"{undrawable:,} character(s) have no glyph in the available "
            "fonts and appear blank here; the Excel and CSV exports carry "
            "them exactly.",
        ))
    with pdf.table(
        col_widths=(55, USABLE_WIDTH_MM - 55),
        first_row_as_headings=False,
        line_height=5,
        text_align=("LEFT", "LEFT"),
    ) as table:
        for label, value in info:
            info_row = table.row()
            info_row.cell(label, style=FontFace(emphasis="BOLD"))
            info_row.cell(value)

    # --- Data: one table per column band, drawn directly ---
    pdf.set_auto_page_break(auto=False)
    page_bottom = pdf.h - 12.0
    pad_top = 0.6
    baseline = 2.45

    def draw_row(
        band: list[int], lines: list[list[str]], top: float, first: int,
        count: int, *, heading: bool,
    ) -> float:
        height = count * LINE_HEIGHT_MM + 2 * pad_top
        x = MARGIN_MM
        style = "B" if heading else ""
        pdf.set_font(primary.family, style, FONT_SIZE_PT)
        band_width = sum(widths[i] for i in band)
        if heading:
            pdf.rect(MARGIN_MM, top, band_width, height, style="DF")
        else:
            # One rule under the row; the column lines are drawn once per
            # page by close_page (650k cell rectangles cost ~13 s).
            pdf.line(MARGIN_MM, top + height, MARGIN_MM + band_width, top + height)
        for slot, i in enumerate(band):
            w = widths[i]
            right = numeric[i]
            for k, line in enumerate(lines[slot][first:first + count]):
                if not line:
                    continue
                y = top + pad_top + k * LINE_HEIGHT_MM + baseline
                tx = (
                    x + w - CELL_PADDING_MM / 2 - text_width(line, style)
                    if right else x + CELL_PADDING_MM / 2
                )
                draw_text(tx, y, line, style)
            x += w
        return top + height

    pdf.set_draw_color(150, 150, 150)
    pdf.set_line_width(0.1)
    pdf.set_fill_color(225, 230, 236)
    for band_no, band in enumerate(bands, start=1):
        head_lines = [wrap(labels[i], widths[i], "B") for i in band]
        head_count = max(len(h) for h in head_lines)

        def new_page(
            band: list[int] = band,
            band_no: int = band_no,
            head_lines: list[list[str]] = head_lines,
            head_count: int = head_count,
        ) -> float:
            pdf.add_page()
            y = pdf.get_y()
            if len(bands) > 1:
                pdf.set_font(primary.family, "B", 8)
                pdf.text(MARGIN_MM, y + 3, f"Column set {band_no} of {len(bands)}")
                y += 5
            return draw_row(band, head_lines, y, 0, head_count, heading=True)

        def close_page(
            top: float, table_top: float, band: list[int] = band
        ) -> None:
            x = MARGIN_MM
            for i in (None, *band):
                if i is not None:
                    x += widths[i]
                pdf.line(x, table_top, x, top)

        top = new_page()
        table_top = top
        for cells in rendered:
            lines = [wrap(cells[i], widths[i]) for i in band]
            remaining = max(len(cell) for cell in lines)
            first = 0
            while remaining:
                fits = int((page_bottom - top - 2 * pad_top) // LINE_HEIGHT_MM)
                if fits < min(remaining, 1) or (fits < remaining and top > table_top):
                    # Start the row on a fresh page rather than split it,
                    # unless it is taller than a whole page.
                    close_page(top, table_top)
                    top = new_page()
                    table_top = top
                    continue
                count = min(remaining, fits)
                top = draw_row(band, lines, top, first, count, heading=False)
                first += count
                remaining -= count
        close_page(top, table_top)

    buffer = io.BytesIO()
    pdf.output(buffer)
    return buffer.getvalue()
