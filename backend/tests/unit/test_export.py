"""Export format decision, manifest and writers (Q21).

The threshold rules here are the ones the owner approved, so the tests
assert the two numbers that are easy to conflate: the ~1,000,000-row
format threshold, and Excel's absolute 1,048,576-row worksheet limit
INCLUDING the header.

Truncation is forbidden outright, so several tests assert that a
mismatch RAISES rather than producing a shorter file.
"""
from __future__ import annotations

import io
import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal

import openpyxl
import pytest

from app.export.format_decision import (
    CSV_PARTITION_ROWS,
    EXCEL_MAX_DATA_ROWS,
    EXCEL_MAX_ROWS_INCLUDING_HEADER,
    EXPORT_THRESHOLD_ROWS,
    ExportFormat,
    decide,
    part_name,
)
from app.export.manifest import ExportManifest
from app.export.writer import (
    MONEY_FORMAT,
    ExportTruncationError,
    amount_is_exact_as_float,
    neutralise_formula,
    render_cell,
    write_csv_archive,
    write_excel,
)

COLUMNS = [
    {"field": "company_code", "label": "Company Code"},
    {"field": "accounting_document_number", "label": "Accounting Document"},
    {"field": "posting_date", "label": "Posting Date"},
    {"field": "amount_company_currency", "label": "Amount in Company Currency"},
]


def _rows(n: int) -> list[dict[str, object]]:
    return [
        {
            "company_code": "6400",
            "accounting_document_number": f"{1900000000 + i:013d}",
            "posting_date": date(2019, 9, 24),
            "amount_company_currency": Decimal(f"-{i}.50"),
        }
        for i in range(n)
    ]


def _manifest(rows: int, parts: int = 1, fmt: str = "xlsx") -> ExportManifest:
    return ExportManifest(
        t_code="FBL1N",
        dataset="sap_synthetic.fbl1n_line_item_synthetic",
        filters={"mode": "A", "start_date": "2019-01-01"},
        company_codes=("6400",),
        total_row_count=rows,
        part_count=parts,
        export_format=fmt,
        format_reason="because",
        currency_normalisation="RMB reported as CNY (Q19)",
        columns_omitted=({"name": "vendor_code", "reason": "Q20 pending"},),
        exported_at_ist="05-12-2026 09:20 IST",
        correlation_id="cid-123",
        source_system="SYNTHETIC_FIXTURE",
        synthetic=True,
    )


class TestTheTwoThresholdsAreNotTheSameNumber:
    def test_excel_hard_limit_includes_the_header_row(self) -> None:
        assert EXCEL_MAX_ROWS_INCLUDING_HEADER == 1_048_576
        assert EXCEL_MAX_DATA_ROWS == 1_048_575

    def test_the_format_threshold_is_below_the_hard_limit(self) -> None:
        """Headroom, so a count that grows slightly cannot overflow."""
        assert EXPORT_THRESHOLD_ROWS == 1_000_000
        assert EXPORT_THRESHOLD_ROWS < EXCEL_MAX_DATA_ROWS

    def test_the_hard_limit_is_never_used_as_the_threshold(self) -> None:
        assert decide(EXPORT_THRESHOLD_ROWS).fmt is ExportFormat.PARTITIONED_CSV


class TestFormatDecision:
    @pytest.mark.parametrize("count", [0, 1, 500, 999_999])
    def test_below_the_threshold_is_one_excel_workbook(self, count: int) -> None:
        d = decide(count)
        assert d.fmt is ExportFormat.EXCEL
        assert d.part_count == 1
        assert not d.is_partitioned

    @pytest.mark.parametrize("count", [1_000_000, 1_500_000, 2_300_000])
    def test_at_or_above_the_threshold_is_partitioned_csv(self, count: int) -> None:
        assert decide(count).fmt is ExportFormat.PARTITIONED_CSV

    def test_a_remainder_gets_its_own_part(self) -> None:
        """A dropped remainder would be a silently truncated export."""
        d = decide(CSV_PARTITION_ROWS * 2 + 1)
        assert d.part_count == 3

    def test_the_owner_documented_example_is_reproduced(self) -> None:
        """export_standards.md §6 fixes the wording by example."""
        notice = decide(2_300_000).notice
        assert "2,300,000 rows" in notice
        assert "exceeds Excel's capacity" in notice
        assert "3 CSV files in a single ZIP archive" in notice

    def test_a_count_within_excel_capacity_does_not_blame_excel(self) -> None:
        """1,000,000 fits in a worksheet; it crossed OUR threshold.

        Saying "exceeds Excel's capacity" next to a single-part archive
        would be false and would read as a bug.
        """
        notice = decide(EXPORT_THRESHOLD_ROWS).notice
        assert "exceeds Excel's capacity" not in notice
        assert "threshold" in notice

    def test_beyond_excel_capacity_does_blame_excel(self) -> None:
        assert "exceeds Excel's capacity" in decide(EXCEL_MAX_ROWS_INCLUDING_HEADER).notice

    def test_one_row_is_singular(self) -> None:
        assert decide(1).notice.startswith("1 row.")

    def test_a_negative_count_is_a_defect_not_an_empty_export(self) -> None:
        with pytest.raises(ValueError, match="negative"):
            decide(-1)


class TestPartNaming:
    def test_lexical_order_equals_logical_order(self) -> None:
        names = [
            part_name(
                t_code="FBL1N", company_code="6400", stamp="20191231",
                index=i, total=12,
            )
            for i in range(1, 13)
        ]
        assert names == sorted(names), "zero-padding must make part-10 sort after part-2"

    def test_the_documented_shape_is_produced(self) -> None:
        assert part_name(
            t_code="FBL1N", company_code="6400", stamp="20191231",
            index=1, total=3,
        ) == "FBL1N_6400_20191231_part-001-of-003.csv"

    @pytest.mark.parametrize("index", [0, -1, 4])
    def test_an_index_outside_the_range_is_refused(self, index: int) -> None:
        with pytest.raises(ValueError, match="outside"):
            part_name(
                t_code="F", company_code="6400", stamp="s",
                index=index, total=3,
            )


class TestCellRendering:
    def test_a_business_date_renders_ddmmyyyy(self) -> None:
        assert render_cell(date(2019, 9, 24)) == "24-09-2019"

    def test_an_amount_keeps_two_decimals_and_never_goes_scientific(self) -> None:
        assert render_cell(Decimal("-1091062891.25")) == "-1091062891.25"
        # str(Decimal('1E+3')) keeps the exponent; the formatter must not.
        assert render_cell(Decimal("1E+3")) == "1000.00"

    def test_leading_zeros_survive(self) -> None:
        """`lifnr` is stored unpadded; a reformatted id matches nothing."""
        assert render_cell("0001900000018") == "0001900000018"

    def test_a_timestamp_is_converted_to_ist_and_labelled(self) -> None:
        stamp = datetime(2019, 9, 24, 12, 0, tzinfo=UTC)
        rendered = render_cell(stamp)
        assert rendered == "24-09-2019 17:30 IST"

    def test_a_naive_timestamp_is_treated_as_utc(self) -> None:
        assert render_cell(datetime(2019, 9, 24, 12, 0)) == "24-09-2019 17:30 IST"

    def test_none_is_empty_not_the_word_none(self) -> None:
        assert render_cell(None) == ""


class TestExcelWriter:
    def test_headers_are_the_business_labels(self) -> None:
        blob = write_excel(columns=COLUMNS, rows=_rows(3), manifest=_manifest(3))
        sheet = openpyxl.load_workbook(io.BytesIO(blob))["FBL1N"]
        assert [c.value for c in sheet[1]] == [
            "Company Code", "Accounting Document", "Posting Date",
            "Amount in Company Currency",
        ]

    def test_identifiers_are_text_so_excel_cannot_reformat_them(self) -> None:
        """Never numeric, whatever they look like.

        `0051000000` stored as a number becomes 51000000 and displays as
        `5.1E+07`: the leading zeros are gone and it no longer matches
        the archive.
        """
        blob = write_excel(columns=COLUMNS, rows=_rows(1), manifest=_manifest(1))
        sheet = openpyxl.load_workbook(io.BytesIO(blob))["FBL1N"]
        headers = [str(c.value) for c in sheet[1]]
        index = headers.index("Accounting Document")
        cell = sheet[2][index]
        assert isinstance(cell.value, str)
        assert cell.value.startswith("0")

    def test_dates_are_text_in_display_format(self) -> None:
        blob = write_excel(columns=COLUMNS, rows=_rows(1), manifest=_manifest(1))
        sheet = openpyxl.load_workbook(io.BytesIO(blob))["FBL1N"]
        headers = [str(c.value) for c in sheet[1]]
        cell = sheet[2][headers.index("Posting Date")]
        assert cell.value == "24-09-2019"

    def test_the_manifest_sheet_is_always_present(self) -> None:
        blob = write_excel(columns=COLUMNS, rows=_rows(2), manifest=_manifest(2))
        assert "Manifest" in openpyxl.load_workbook(io.BytesIO(blob)).sheetnames

    def test_synthetic_data_is_classified_inside_the_file(self) -> None:
        """The file outlives the screen that said "synthetic"."""
        blob = write_excel(columns=COLUMNS, rows=_rows(1), manifest=_manifest(1))
        text = "\n".join(
            str(v)
            for row in openpyxl.load_workbook(io.BytesIO(blob))["Manifest"].iter_rows(
                values_only=True
            )
            for v in row
        )
        assert "SYNTHETIC" in text.upper()

    def test_a_row_count_mismatch_refuses_rather_than_truncating(self) -> None:
        with pytest.raises(ExportTruncationError, match="refusing to report success"):
            write_excel(columns=COLUMNS, rows=_rows(3), manifest=_manifest(99))


class TestCsvArchive:
    def _archive(self, rows: int, parts: int) -> zipfile.ZipFile:
        blob = write_csv_archive(
            columns=COLUMNS, rows=_rows(rows),
            manifest=_manifest(rows, parts, "csv-archive"), stamp="20191231",
        )
        return zipfile.ZipFile(io.BytesIO(blob))

    def test_the_archive_carries_a_manifest_and_a_readme(self) -> None:
        names = self._archive(5, 1).namelist()
        assert "manifest.txt" in names
        assert "README.txt" in names

    def test_every_part_carries_the_full_header(self) -> None:
        """A headerless continuation part is unreadable alone."""
        archive = self._archive(5, 1)
        for name in (n for n in archive.namelist() if n.endswith(".csv")):
            first = archive.read(name).decode("utf-8-sig").split("\r\n")[0]
            assert first.startswith("Company Code")

    def test_csv_is_utf8_with_bom_and_crlf(self) -> None:
        archive = self._archive(3, 1)
        raw = archive.read(next(n for n in archive.namelist() if n.endswith(".csv")))
        assert raw.startswith(b"\xef\xbb\xbf")
        assert b"\r\n" in raw

    def test_no_row_is_lost_across_parts(self) -> None:
        archive = self._archive(7, 1)
        written = sum(
            len(archive.read(n).decode("utf-8-sig").rstrip("\r\n").split("\r\n")) - 1
            for n in archive.namelist()
            if n.endswith(".csv")
        )
        assert written == 7

    def test_a_part_count_mismatch_refuses(self) -> None:
        with pytest.raises(ExportTruncationError, match="part"):
            write_csv_archive(
                columns=COLUMNS, rows=_rows(3),
                manifest=_manifest(3, 9, "csv-archive"), stamp="s",
            )


class TestManifestContent:
    def test_every_standard_field_appears(self) -> None:
        labels = [label for label, _ in _manifest(10).rows()]
        for required in (
            "T-Code", "Dataset", "Company code(s)", "Filters applied",
            "Total row count", "Format", "Currency normalisation",
            "Columns omitted", "Exported at (IST)", "Correlation ID",
            "Source system",
        ):
            assert required in labels, f"manifest is missing {required!r}"

    def test_a_blocked_column_is_named_with_its_reason(self) -> None:
        text = _manifest(10).as_text()
        assert "vendor_code" in text
        assert "Q20" in text

    def test_unset_filters_are_omitted_not_rendered_as_none(self) -> None:
        """`start_date: None` cannot be told from a bug by a reader."""
        manifest = ExportManifest(
            t_code="FBL1N", dataset="d", filters={"mode": "A", "fy_from": None},
            company_codes=("6400",), total_row_count=1, part_count=1,
            export_format="xlsx", format_reason="r", currency_normalisation="c",
            columns_omitted=(), exported_at_ist="t", correlation_id="c",
            source_system="s", synthetic=False,
        )
        text = manifest.as_text()
        assert "mode=A" in text
        assert "None" not in text

    def test_no_omitted_column_reads_as_none_not_as_blank(self) -> None:
        manifest = ExportManifest(
            t_code="F", dataset="d", filters={}, company_codes=("6400",),
            total_row_count=1, part_count=1, export_format="xlsx",
            format_reason="r", currency_normalisation="c", columns_omitted=(),
            exported_at_ist="t", correlation_id="c", source_system="s",
            synthetic=False,
        )
        assert "Columns omitted        : none" in manifest.as_text()


class TestAmountsAreNumericWhereThatIsProvablyExact:
    """§4: do not sacrifice precision, but do not sacrifice usability either.

    Excel stores numbers as IEEE-754 float64, exact for every integer up
    to 2^53. A 2-decimal amount is exact precisely when its cent-scaled
    value fits, i.e. |amount| <= 90,071,992,547,409.91. `numeric(23,2)`
    allows more than that, so the decision is per value.
    """

    def _sheet(self, rows, columns=None):
        blob = write_excel(
            columns=columns or COLUMNS, rows=rows,
            manifest=_manifest(len(rows)),
        )
        return openpyxl.load_workbook(io.BytesIO(blob))["FBL1N"]

    def test_the_boundary_is_two_to_the_fifty_three_cents(self) -> None:
        assert amount_is_exact_as_float(Decimal("90071992547409.91"))
        assert not amount_is_exact_as_float(Decimal("90071992547409.93"))

    def test_the_protected_reference_total_is_exact(self) -> None:
        """-1,091,062,891.25 is three orders inside the limit."""
        assert amount_is_exact_as_float(Decimal("-1091062891.25"))

    def test_an_in_range_amount_is_a_real_number(self) -> None:
        sheet = self._sheet(_rows(1))
        headers = [str(c.value) for c in sheet[1]]
        cell = sheet[2][headers.index("Amount in Company Currency")]
        assert isinstance(cell.value, float), (
            "an exactly-representable amount must be a number so SUM, "
            "filtering and Pivot Tables work"
        )

    def test_an_in_range_amount_carries_a_money_format(self) -> None:
        sheet = self._sheet(_rows(1))
        headers = [str(c.value) for c in sheet[1]]
        cell = sheet[2][headers.index("Amount in Company Currency")]
        assert cell.number_format == MONEY_FORMAT

    def test_an_out_of_range_amount_falls_back_to_exact_text(self) -> None:
        rows = [{
            "company_code": "6400",
            "accounting_document_number": "0001900000018",
            "posting_date": date(2019, 9, 24),
            "amount_company_currency": Decimal("12345678901234567890.99"),
        }]
        sheet = self._sheet(rows)
        headers = [str(c.value) for c in sheet[1]]
        cell = sheet[2][headers.index("Amount in Company Currency")]
        assert cell.value == "12345678901234567890.99", (
            "an amount Excel cannot hold exactly must stay text, with "
            "every digit preserved"
        )

    def test_an_out_of_range_amount_raises_a_precision_notice(self) -> None:
        rows = [{
            "company_code": "6400",
            "accounting_document_number": "0001900000018",
            "posting_date": date(2019, 9, 24),
            "amount_company_currency": Decimal("12345678901234567890.99"),
        }]
        blob = write_excel(columns=COLUMNS, rows=rows, manifest=_manifest(1))
        text = "\n".join(
            str(v)
            for row in openpyxl.load_workbook(io.BytesIO(blob))[
                "Manifest"
            ].iter_rows(values_only=True)
            for v in row
        )
        assert "PRECISION NOTICE" in text
        assert "amount_company_currency" in text

    def test_no_precision_notice_when_everything_fits(self) -> None:
        """A standing disclaimer on every export would be noise."""
        blob = write_excel(columns=COLUMNS, rows=_rows(3), manifest=_manifest(3))
        text = "\n".join(
            str(v)
            for row in openpyxl.load_workbook(io.BytesIO(blob))[
                "Manifest"
            ].iter_rows(values_only=True)
            for v in row
        )
        assert "PRECISION NOTICE" not in text

    def test_negative_amounts_survive_the_round_trip(self) -> None:
        rows = [{
            "company_code": "6400",
            "accounting_document_number": "0001900000018",
            "posting_date": date(2019, 9, 24),
            "amount_company_currency": Decimal("-1091062891.25"),
        }]
        sheet = self._sheet(rows)
        headers = [str(c.value) for c in sheet[1]]
        cell = sheet[2][headers.index("Amount in Company Currency")]
        assert Decimal(repr(cell.value)) == Decimal("-1091062891.25")

    def test_summing_the_numeric_cells_reconciles_exactly(self) -> None:
        """The whole point of numeric cells, proven rather than assumed."""
        amounts = (
            [Decimal("-1091062891.25")]
            + [Decimal("0.01")] * 50
            + [Decimal("-0.01")] * 50
        )
        rows = [{
            "company_code": "6400",
            "accounting_document_number": f"{i:013d}",
            "posting_date": date(2019, 9, 24),
            "amount_company_currency": a,
        } for i, a in enumerate(amounts)]
        sheet = self._sheet(rows)
        headers = [str(c.value) for c in sheet[1]]
        index = headers.index("Amount in Company Currency") + 1
        total = sum(
            sheet.cell(row=r, column=index).value
            for r in range(2, sheet.max_row + 1)
        )
        assert Decimal(repr(total)) == Decimal("-1091062891.25")


class TestSpreadsheetFormulaInjection:
    """A cell beginning `=`, `+`, `-`, `@`, tab or CR executes on open.

    The archive is read-only but holds free-text SAP fields, so the data
    is not trusted merely because it is historical.
    """

    def test_a_formula_lead_is_neutralised(self) -> None:
        for payload in ("=cmd|'/c calc'!A1", "+1+1", "@SUM(A1)", "-2+3"):
            out = neutralise_formula(payload)
            assert out.startswith("\u200b"), payload
            assert out[1:] == payload, "the original value must be intact"

    def test_ordinary_text_is_untouched(self) -> None:
        assert neutralise_formula("Transformer spares") == "Transformer spares"

    def test_an_empty_value_is_untouched(self) -> None:
        assert neutralise_formula("") == ""

    def test_a_numeric_amount_is_not_mangled(self) -> None:
        """A negative amount legitimately starts with `-`.

        It reaches Excel as a number, not through the text path, so the
        guard must never see it.
        """
        rows = [{
            "company_code": "6400",
            "accounting_document_number": "0001900000018",
            "posting_date": date(2019, 9, 24),
            "amount_company_currency": Decimal("-500.00"),
        }]
        blob = write_excel(columns=COLUMNS, rows=rows, manifest=_manifest(1))
        sheet = openpyxl.load_workbook(io.BytesIO(blob))["FBL1N"]
        headers = [str(c.value) for c in sheet[1]]
        cell = sheet[2][headers.index("Amount in Company Currency")]
        assert cell.value == -500.0

    def test_csv_neutralises_too(self) -> None:
        """The CSV path opens in Excel as readily as the workbook."""
        rows = [{
            "company_code": "6400",
            "accounting_document_number": "=cmd|'/c calc'!A1",
            "posting_date": date(2019, 9, 24),
            "amount_company_currency": Decimal("1.00"),
        }]
        blob = write_csv_archive(
            columns=COLUMNS, rows=rows,
            manifest=_manifest(1, 1, "csv-archive"), stamp="20191231",
        )
        archive = zipfile.ZipFile(io.BytesIO(blob))
        body = archive.read(
            next(n for n in archive.namelist() if n.endswith(".csv"))
        ).decode("utf-8-sig")
        assert "\u200b=cmd" in body


class TestTheWritersStreamRatherThanMaterialise:
    """§5: "does not accumulate an entire large result set in memory".

    These are structural assertions, not timing or memory assertions - a
    memory threshold would be flaky across machines. Instead they prove
    the property that MAKES the memory bounded: the writers consume a
    one-shot iterator and never index, len() or re-read it.

    Why this needs a test at all: the accumulating version also passed
    every correctness test in this file. Nothing about the OUTPUT
    distinguishes a streaming writer from a buffering one, so the only
    way to pin the behaviour is to feed it something a buffering writer
    cannot handle.
    """

    def _cols(self):
        return COLUMNS

    def _gen(self, n):
        """A generator, not a list: consumable exactly once."""
        for i in range(n):
            yield {
                "company_code": "6400",
                "accounting_document_number": f"{i:013d}",
                "posting_date": date(2019, 9, 24),
                "amount_company_currency": Decimal("-1.01"),
            }

    def test_excel_accepts_a_one_shot_iterator(self) -> None:
        blob = write_excel(
            columns=self._cols(), rows=self._gen(500), manifest=_manifest(500)
        )
        sheet = openpyxl.load_workbook(io.BytesIO(blob))["FBL1N"]
        assert sheet.max_row == 501, "500 data rows plus the header"

    def test_csv_accepts_a_one_shot_iterator(self) -> None:
        blob = write_csv_archive(
            columns=self._cols(), rows=self._gen(500),
            manifest=_manifest(500, 1, "csv-archive"), stamp="20191231",
        )
        archive = zipfile.ZipFile(io.BytesIO(blob))
        body = archive.read(
            next(n for n in archive.namelist() if n.endswith(".csv"))
        ).decode("utf-8-sig")
        assert len(body.strip().split("\r\n")) == 501

    def test_excel_consumes_the_iterator_exactly_once(self) -> None:
        """Counts the pulls. A writer that re-read it would double."""
        pulled = 0

        def counting(n):
            nonlocal pulled
            for row in self._gen(n):
                pulled += 1
                yield row

        write_excel(
            columns=self._cols(), rows=counting(300), manifest=_manifest(300)
        )
        assert pulled == 300, f"the writer pulled {pulled} rows for 300"

    def test_csv_consumes_the_iterator_exactly_once(self) -> None:
        pulled = 0

        def counting(n):
            nonlocal pulled
            for row in self._gen(n):
                pulled += 1
                yield row

        write_csv_archive(
            columns=self._cols(), rows=counting(300),
            manifest=_manifest(300, 1, "csv-archive"), stamp="20191231",
        )
        assert pulled == 300

    def test_the_amount_total_survives_streaming(self) -> None:
        """The reconciliation property, through the streaming path.

        A streaming writer that dropped or duplicated a row would still
        produce a valid file; only the money reveals it.
        """
        blob = write_excel(
            columns=self._cols(), rows=self._gen(777), manifest=_manifest(777)
        )
        sheet = openpyxl.load_workbook(io.BytesIO(blob))["FBL1N"]
        headers = [str(c.value) for c in sheet[1]]
        index = headers.index("Amount in Company Currency") + 1
        total = sum(
            sheet.cell(row=r, column=index).value
            for r in range(2, sheet.max_row + 1)
        )
        assert Decimal(repr(round(total, 2))) == Decimal("-784.77"), (
            "777 rows of -1.01 must total -784.77 exactly"
        )


class TestPartitionedCsvStreamsCorrectly:
    """The multi-part path, which is where a streaming bug would hide.

    `CSV_PARTITION_ROWS` is 1,000,000, so the real boundary cannot be
    exercised with real data in a unit test. It is patched DOWN here -
    the partition size is a threshold, not a behaviour, and reducing it
    tests the identical code path. Nothing else is stubbed: real rows, a
    real ZIP, read back.
    """

    def _gen(self, n):
        for i in range(n):
            yield {
                "company_code": "6400",
                "accounting_document_number": f"{i:013d}",
                "posting_date": date(2019, 9, 24),
                "amount_company_currency": Decimal("2.50"),
            }

    def _archive(self, rows, parts, monkeypatch, size=100):
        monkeypatch.setattr("app.export.writer.CSV_PARTITION_ROWS", size)
        blob = write_csv_archive(
            columns=COLUMNS, rows=self._gen(rows),
            manifest=_manifest(rows, parts, "csv-archive"),
            stamp="20191231",
        )
        return zipfile.ZipFile(io.BytesIO(blob))

    def _data_rows(self, archive, name):
        text = archive.read(name).decode("utf-8-sig")
        lines = text.strip().split("\r\n")
        return lines[0], lines[1:]

    def test_every_part_is_written(self, monkeypatch) -> None:
        archive = self._archive(250, 3, monkeypatch)
        csvs = sorted(n for n in archive.namelist() if n.endswith(".csv"))
        assert len(csvs) == 3, csvs

    def test_no_row_is_lost_or_duplicated_across_parts(
        self, monkeypatch
    ) -> None:
        """The property that matters: 250 in, 250 out, all distinct."""
        archive = self._archive(250, 3, monkeypatch)
        seen: list[str] = []
        for name in sorted(n for n in archive.namelist() if n.endswith(".csv")):
            _, rows = self._data_rows(archive, name)
            seen.extend(r.split(",")[1].strip('"') for r in rows)
        assert len(seen) == 250, f"{len(seen)} rows across the parts"
        assert len(set(seen)) == 250, "a row was duplicated across parts"
        assert set(seen) == {f"{i:013d}" for i in range(250)}

    def test_every_part_repeats_the_header(self, monkeypatch) -> None:
        """A headerless continuation part is unreadable on its own."""
        archive = self._archive(250, 3, monkeypatch)
        headers = {
            self._data_rows(archive, n)[0]
            for n in archive.namelist() if n.endswith(".csv")
        }
        assert len(headers) == 1, "every part must carry the same header"

    def test_the_part_sizes_are_full_then_remainder(
        self, monkeypatch
    ) -> None:
        archive = self._archive(250, 3, monkeypatch)
        sizes = [
            len(self._data_rows(archive, n)[1])
            for n in sorted(
                x for x in archive.namelist() if x.endswith(".csv")
            )
        ]
        assert sizes == [100, 100, 50], sizes

    def test_an_exact_multiple_does_not_emit_an_empty_trailing_part(
        self, monkeypatch
    ) -> None:
        """200 rows at 100 per part is 2 parts, not 3."""
        archive = self._archive(200, 2, monkeypatch)
        csvs = [n for n in archive.namelist() if n.endswith(".csv")]
        assert len(csvs) == 2, csvs

    def test_a_manifest_understating_the_parts_is_refused(
        self, monkeypatch
    ) -> None:
        """Declaring 1 part for 250 rows must not silently produce 3."""
        with pytest.raises(ExportTruncationError, match="part"):
            self._archive(250, 1, monkeypatch)

    def test_a_manifest_overstating_the_parts_is_refused(
        self, monkeypatch
    ) -> None:
        with pytest.raises(ExportTruncationError, match="part"):
            self._archive(250, 9, monkeypatch)

    def test_the_manifest_and_readme_are_still_present(
        self, monkeypatch
    ) -> None:
        archive = self._archive(250, 3, monkeypatch)
        assert "manifest.txt" in archive.namelist()
        assert "README.txt" in archive.namelist()

    def test_the_money_reconciles_across_every_part(
        self, monkeypatch
    ) -> None:
        """250 rows of 2.50 is 625.00, however the parts fall."""
        archive = self._archive(250, 3, monkeypatch)
        total = Decimal("0")
        for name in (n for n in archive.namelist() if n.endswith(".csv")):
            header, rows = self._data_rows(archive, name)
            index = next(
                i for i, h in enumerate(header.split(","))
                if "Amount" in h
            )
            for row in rows:
                total += Decimal(row.split(",")[index].strip('"'))
        assert total == Decimal("625.00"), total


class TestExplicitFormatAndScopeContracts:
    def test_explicit_csv_under_threshold_uses_csv_archive_without_claiming_threshold(
        self,
    ) -> None:
        decision = decide(500, requested_format="csv")
        assert decision.fmt is ExportFormat.PARTITIONED_CSV
        assert decision.part_count == 1
        assert "500 rows." in decision.notice
        assert "threshold" not in decision.notice.lower()
        assert "1 CSV file in a single ZIP archive" in decision.notice

    def test_export_request_supports_format_and_scope(self) -> None:
        from app.api.v1.retrieval_routes import ExportRequest

        req = ExportRequest(
            mode="M",
            format="csv",
            scope="selected",
            selected_indices=[0, 2],
            columns=["invoice_number"],
            page_size=25,
        )
        assert req.format == "csv"
        assert req.scope == "selected"
        assert req.selected_indices == [0, 2]
