"""PDF export: the format decision, column bands and the writer.

A PDF is a printable view, so the rules tested here are the ones that
stop it misrepresenting the data: no row cut short (refused above the
limit, verified against the manifest), no column dropped (wide reports
continue in column sets), no cell text clipped (it wraps), and no
non-Latin text silently lost (fallback fonts, otherwise counted).
"""
from __future__ import annotations

import io
from datetime import date
from decimal import Decimal

import pypdf
import pytest

from app.export import pdf_writer
from app.export.format_decision import (
    PDF_MAX_ROWS,
    ExportFormat,
    PdfTooLargeError,
    decide,
)
from app.export.manifest import ExportManifest
from app.export.pdf_writer import USABLE_WIDTH_MM, plan_column_bands, write_pdf
from app.export.writer import ExportTruncationError


def _manifest(rows: int, *, synthetic: bool = False) -> ExportManifest:
    return ExportManifest(
        t_code="ME2M",
        dataset="ME2M_6400",
        filters={"company_code": "6400"},
        company_codes=("6400",),
        total_row_count=rows,
        part_count=1,
        export_format="pdf",
        format_reason="test",
        currency_normalisation="RMB reported as CNY",
        columns_omitted=(),
        exported_at_ist="10-12-2026 12:00 IST",
        correlation_id="corr-123",
        source_system="SAP",
        synthetic=synthetic,
    )


def _text(payload: bytes) -> list[str]:
    reader = pypdf.PdfReader(io.BytesIO(payload))
    return [page.extract_text() for page in reader.pages]


COLUMNS = [
    {"field": "doc", "label": "Purchasing Document Number"},
    {"field": "text", "label": "Short Text"},
    {"field": "amount", "label": "Net Order Value"},
    {"field": "date", "label": "Purchase Order Date"},
]


def _rows(n: int) -> list[dict[str, object]]:
    return [
        {
            "doc": f"{4500000000 + i}",
            "text": f"item {i}",
            "amount": Decimal("-1091062891.25"),
            "date": date(2019, 3, 31),
        }
        for i in range(n)
    ]


class TestPdfFormatDecision:
    def test_pdf_at_the_limit_is_one_pdf(self) -> None:
        decision = decide(PDF_MAX_ROWS, requested_format="pdf")
        assert decision.fmt is ExportFormat.PDF
        assert decision.part_count == 1
        assert decision.to_dict()["format"] == "pdf"
        assert "PDF document" in decision.notice
        assert "Excel or CSV" in decision.notice

    def test_pdf_over_the_limit_is_refused_not_truncated(self) -> None:
        with pytest.raises(PdfTooLargeError) as caught:
            decide(PDF_MAX_ROWS + 1, requested_format="pdf")
        assert caught.value.row_count == PDF_MAX_ROWS + 1
        assert "Excel or CSV" in str(caught.value)

    def test_auto_never_chooses_pdf(self) -> None:
        assert decide(10, requested_format="auto").fmt is ExportFormat.EXCEL


class TestColumnBands:
    def test_every_column_appears_once_and_the_anchor_repeats(self) -> None:
        widths = [30.0] + [60.0] * 20
        bands = plan_column_bands(widths)
        assert len(bands) > 1
        assert all(band[0] == 0 for band in bands)
        rest = [i for band in bands for i in band[1:]]
        assert rest == list(range(1, 21))
        for band in bands:
            assert sum(widths[i] for i in band) <= USABLE_WIDTH_MM

    def test_a_narrow_report_is_one_band(self) -> None:
        assert plan_column_bands([20.0, 20.0, 20.0]) == [[0, 1, 2]]


class TestPdfWriter:
    def test_manifest_page_then_every_row(self) -> None:
        payload = write_pdf(columns=COLUMNS, rows=iter(_rows(120)), manifest=_manifest(120))
        assert payload.startswith(b"%PDF-")
        pages = _text(payload)
        first = pages[0]
        assert "This PDF is a printable view" in first
        assert "Total row count" in first and "120" in first
        assert "corr-123" in first
        body = "\n".join(pages[1:])
        for i in range(120):
            assert f"{4500000000 + i}" in body
        # Rendered exactly as the Excel/CSV writers render them.
        assert "-1091062891.25" in body
        assert "31-03-2019" in body
        assert "Purchasing Document Number" in body

    def test_row_count_must_match_the_manifest(self) -> None:
        with pytest.raises(ExportTruncationError):
            write_pdf(columns=COLUMNS, rows=iter(_rows(9)), manifest=_manifest(10))

    def test_more_rows_than_the_limit_raise(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(pdf_writer, "PDF_MAX_ROWS", 5)
        with pytest.raises(ExportTruncationError):
            write_pdf(columns=COLUMNS, rows=iter(_rows(6)), manifest=_manifest(6))

    def test_long_text_wraps_and_is_kept_whole(self) -> None:
        words = " ".join(f"word{n:03d}" for n in range(200))
        rows = [{"doc": "4500000001", "text": words, "amount": None, "date": None}]
        pages = _text(write_pdf(columns=COLUMNS, rows=iter(rows), manifest=_manifest(1)))
        body = "".join(pages[1:]).replace("\n", " ")
        for n in range(200):
            assert f"word{n:03d}" in body

    def test_wide_report_prints_every_column_in_column_sets(self) -> None:
        columns = [{"field": "doc", "label": "Document"}] + [
            {"field": f"c{i}", "label": f"Column Number {i:02d}"} for i in range(40)
        ]
        rows = [{"doc": "4500000009", **{f"c{i}": f"value-{i:02d}" for i in range(40)}}]
        pages = _text(write_pdf(columns=columns, rows=iter(rows), manifest=_manifest(1)))
        assert "column sets" in pages[0]
        body = "\n".join(pages[1:])
        for i in range(40):
            assert f"value-{i:02d}" in body
        data_pages = pages[1:]
        assert len(data_pages) > 1
        # The anchor column identifies the row on every column set.
        assert all("4500000009" in page for page in data_pages)

    def test_chinese_text_is_drawn_by_a_fallback_font(self) -> None:
        if not pdf_writer._fonts()[1]:
            pytest.fail("no fallback font found; CJK text cannot be verified here")
        rows = [{"doc": "1", "text": "上海供应商 Shanghai", "amount": None, "date": None}]
        pages = _text(write_pdf(columns=COLUMNS, rows=iter(rows), manifest=_manifest(1)))
        assert "上海供应商" in "".join(pages[1:])
        assert "Characters not drawn" not in pages[0]

    def test_undrawable_characters_are_reported(self) -> None:
        # U+10FFFD is a private-use code point no installed font draws.
        rows = [{"doc": "1", "text": "x\U0010fffd", "amount": None, "date": None}]
        pages = _text(write_pdf(columns=COLUMNS, rows=iter(rows), manifest=_manifest(1)))
        assert "Characters not drawn" in pages[0]

    def test_synthetic_data_is_marked_on_every_page(self) -> None:
        pages = _text(
            write_pdf(columns=COLUMNS, rows=iter(_rows(2)), manifest=_manifest(2, synthetic=True))
        )
        assert all("SYNTHETIC DEVELOPMENT DATA" in page for page in pages)

    def test_empty_export_still_has_manifest_and_header(self) -> None:
        pages = _text(write_pdf(columns=COLUMNS, rows=iter([]), manifest=_manifest(0)))
        assert len(pages) == 2
        assert "Purchasing Document Number" in pages[1]
