"""Wave C3 streaming parsers.

The tests that matter most are the ones demonstrating that the FORBIDDEN
approaches are actually wrong on this archive's data:

* naive line splitting vs a multiline quoted field,
* a dict keyed by header vs duplicate headers,
* a float vs an exact financial value,
* a comma default vs a TAB-separated `.txt`.

Each is a measured property of the real delivery, not a hypothetical.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from app.importer.parsers import (
    BOM,
    FIELD_SIZE_LIMIT,
    ParsedRow,
    ParseError,
    ParseStats,
    RowIssue,
    count_records,
    iter_delimited,
    naive_line_count,
    read_header,
    rows_from_text,
    sniff_delimiter,
    strip_bom,
)


def _write(tmp_path: Path, name: str, text: str,
           encoding: str = "utf-8") -> Path:
    p = tmp_path / name
    p.write_text(text, encoding=encoding, newline="")
    return p


class TestMultilineQuotedFieldsAreNotSplitNaively:
    """C3: "Do not use naive line splitting where multiline quoted fields
    are possible." This proves the naive approach is wrong here.
    """

    #: A quoted field containing a newline - legal CSV, and exactly what
    #: an SAP free-text field can carry.
    TEXT = (
        'Document,Text,Amount\n'
        '100,"first line\nsecond line",10.00\n'
        '101,"plain",20.00\n'
    )

    def test_the_record_count_is_two_not_three(self, tmp_path: Path) -> None:
        p = _write(tmp_path, "multi.csv", self.TEXT)
        assert count_records(p, delimiter=",") == 2

    def test_naive_line_counting_gets_it_wrong(self) -> None:
        """4 lines, 1 header, so the naive answer is 3 data rows. The
        correct answer is 2. A naive count would make a complete import
        look SHORT by one record."""
        assert naive_line_count(self.TEXT) == 4
        rows = list(rows_from_text(self.TEXT, delimiter=","))
        assert len(rows) == 2
        assert naive_line_count(self.TEXT) - 1 != len(rows)

    def test_the_embedded_newline_is_preserved_in_the_cell(self) -> None:
        rows = list(rows_from_text(self.TEXT, delimiter=","))
        assert rows[0].cells[1] == "first line\nsecond line"

    def test_no_row_is_marked_short_or_long(self) -> None:
        """A naive splitter would produce two malformed rows here."""
        st = ParseStats()
        rows = list(rows_from_text(self.TEXT, delimiter=",", stats=st))
        assert all(r.is_clean for r in rows)
        assert st.short_rows == 0 and st.long_rows == 0

    def test_a_header_spanning_lines_is_still_one_header(self) -> None:
        """The reason the parser keys off the FIRST ROW YIELDED rather
        than `line_num == 1`."""
        text = 'A,"B\nwrapped",C\n1,2,3\n'
        rows = list(rows_from_text(text, delimiter=","))
        assert len(rows) == 1
        assert rows[0].cells == ("1", "2", "3")


class TestRowsArePositionalNotKeyedByHeader:
    """Measured: FBL1N_6400 has 4 duplicate header groups (`vendor` at
    0-based 27 and 83) and ME2N_6400 has 13 (`item category` three
    times). A dict keyed by header would silently lose columns.
    """

    TEXT = (
        "Vendor,Plant,Vendor\n"
        "V1,P1,V2\n"
    )

    def test_both_duplicate_columns_survive(self) -> None:
        rows = list(rows_from_text(self.TEXT, delimiter=","))
        assert rows[0].cells == ("V1", "P1", "V2")

    def test_a_dict_keyed_by_header_would_lose_one(self) -> None:
        """Demonstrates the collapse this design avoids."""
        header = self.TEXT.splitlines()[0].split(",")
        values = self.TEXT.splitlines()[1].split(",")
        collapsed = dict(zip(header, values, strict=True))
        assert len(collapsed) == 2
        assert collapsed["Vendor"] == "V2"  # V1 is gone

    def test_cells_are_addressed_by_position(self) -> None:
        row = list(rows_from_text(self.TEXT, delimiter=","))[0]
        assert row.cell(0) == "V1"
        assert row.cell(2) == "V2"

    def test_a_missing_position_returns_empty_not_an_exception(
        self,
    ) -> None:
        """A short row is already reported as an issue; raising here
        would turn a reported anomaly into a crash mid-stream."""
        row = ParsedRow(source_line=2, record_number=1, cells=("a",))
        assert row.cell(5) == ""

    def test_blank_headers_do_not_shift_positions(self) -> None:
        """FBL1N_6400 has 5 blank headers at positions 161-165. Dropping
        them would shift every later column."""
        text = "A,,C\n1,2,3\n"
        rows = list(rows_from_text(text, delimiter=","))
        assert rows[0].cells == ("1", "2", "3")
        assert rows[0].cell(2) == "3"


class TestTabSeparatedTxtIsHandled:
    """Measured: `job1021_MB51.txt` is TAB-separated with a header row,
    110,970 lines, no BOM."""

    def test_a_tab_file_parses(self, tmp_path: Path) -> None:
        p = _write(tmp_path, "mb51.txt",
                   "Plant\tMaterial\tQty\n3710\tB11400064\t1\n")
        rows = list(iter_delimited(p, delimiter="\t"))
        assert rows[0].cells == ("3710", "B11400064", "1")

    def test_reading_a_tab_file_as_comma_yields_one_column(
        self, tmp_path: Path
    ) -> None:
        """And it "parses successfully", which is why a comma default is
        unsafe. The row count is right and every value is in one cell."""
        p = _write(tmp_path, "mb51.txt",
                   "Plant\tMaterial\n3710\tB11400064\n")
        rows = list(iter_delimited(p, delimiter=","))
        assert len(rows) == 1
        assert len(rows[0].cells) == 1
        assert "\t" in rows[0].cells[0]

    def test_sniffing_prefers_tab_for_a_tab_file(self) -> None:
        assert sniff_delimiter("Plant\tMaterial\tQty") == "\t"

    def test_sniffing_prefers_comma_for_a_csv(self) -> None:
        assert sniff_delimiter("Company Code,Document Number") == ","

    def test_sniffing_returns_none_rather_than_guessing(self) -> None:
        """No delimiter, or a tie, means no answer. A default is how a
        TAB file gets read as one column."""
        assert sniff_delimiter("SingleColumnHeader") is None
        assert sniff_delimiter("a,b;c") is None


class TestTheByteOrderMark:
    """Measured: `.csv` deliverables begin `ef bb bf`; `.txt` ones do
    not. FBL1N's first column carries COMPANY IDENTITY."""

    def test_the_bom_is_stripped_from_a_header(self, tmp_path: Path) -> None:
        p = _write(tmp_path, "f.csv", f"{BOM}Company Code,Document\n1,2\n")
        assert read_header(p, delimiter=",") == ("Company Code", "Document")

    def test_without_stripping_the_name_would_not_match(self) -> None:
        raw = f"{BOM}Company Code"
        assert raw != "Company Code"
        assert strip_bom(raw) == "Company Code"

    def test_a_bom_is_not_removed_from_data_cells(self) -> None:
        """Only the header is normalised. A BOM mid-data is a data fact
        and C4 decides what to do with it."""
        rows = list(rows_from_text(f"A\n{BOM}value\n", delimiter=","))
        assert rows[0].cells[0] == f"{BOM}value"

    def test_a_file_without_a_bom_is_unaffected(self, tmp_path: Path) -> None:
        p = _write(tmp_path, "mb51.txt", "Plant\tMaterial\n1\t2\n")
        assert read_header(p, delimiter="\t") == ("Plant", "Material")


class TestShortAndLongRowsAreReportedNeverDropped:
    """"Never silently discard records." The measured KE5Z defect came
    from a parser that dropped a value; its successor padded short rows -
    correct, but it must be REPORTED."""

    def test_a_short_row_is_padded_and_reported(self) -> None:
        st = ParseStats()
        rows = list(rows_from_text("A,B,C\n1,2\n", delimiter=",", stats=st))
        assert rows[0].cells == ("1", "2", "")
        assert RowIssue.SHORT_ROW in rows[0].issues
        assert st.short_rows == 1

    def test_a_long_row_is_kept_whole_and_reported(self) -> None:
        """A TAB inside a text field produces this - the KE5Z mechanism.
        Truncating would lose the overflow."""
        st = ParseStats()
        rows = list(rows_from_text("A,B\n1,2,3,4\n", delimiter=",", stats=st))
        assert rows[0].cells == ("1", "2", "3", "4")
        assert RowIssue.LONG_ROW in rows[0].issues
        assert st.long_rows == 1

    def test_an_empty_row_is_reported_not_skipped(self) -> None:
        st = ParseStats()
        rows = list(rows_from_text("A,B\n,\n1,2\n", delimiter=",", stats=st))
        assert len(rows) == 2
        assert RowIssue.EMPTY_ROW in rows[0].issues
        assert st.empty_rows == 1

    def test_every_row_is_yielded_regardless_of_issues(self) -> None:
        st = ParseStats()
        rows = list(rows_from_text(
            "A,B,C\n1,2\n1,2,3,4\n,,\n1,2,3\n", delimiter=",", stats=st
        ))
        assert len(rows) == 4
        assert st.rows_read == 4
        assert st.clean_rows == 1

    def test_record_numbers_are_contiguous_across_issues(self) -> None:
        """So a quarantine report can cite a record number that matches
        the source."""
        rows = list(rows_from_text(
            "A,B\n1\n2,3\n,\n", delimiter=","
        ))
        assert [r.record_number for r in rows] == [1, 2, 3]

    def test_the_issue_sample_is_bounded(self, tmp_path: Path) -> None:
        """A pathological file must not exhaust memory through its own
        error list.

        Exercised through `iter_delimited` rather than `rows_from_text`:
        only the file path records samples, which is where a 7 GiB file
        could produce millions of them.
        """
        body = "".join("1\n" for _ in range(500))
        p = _write(tmp_path, "short.csv", "A,B\n" + body)
        st = ParseStats()
        list(iter_delimited(p, delimiter=",", stats=st))
        assert st.short_rows == 500
        assert len(st.issue_samples) == ParseStats.MAX_SAMPLES
        assert st.as_dict()["issue_sample_truncated"] is True

    def test_the_counters_stay_exact_even_when_samples_are_capped(
        self, tmp_path: Path
    ) -> None:
        """The SAMPLE is capped; the COUNT must not be, or a report would
        understate how many rows had issues."""
        body = "".join("1\n" for _ in range(500))
        p = _write(tmp_path, "short.csv", "A,B\n" + body)
        st = ParseStats()
        list(iter_delimited(p, delimiter=",", stats=st))
        assert st.as_dict()["short_rows"] == 500


class TestFinancialAndIdentifierFidelity:
    """Cells stay TEXT so no precision or leading zero is lost before
    C4 converts with the verified per-column rules."""

    def test_an_exact_amount_survives_as_text(self) -> None:
        rows = list(rows_from_text(
            "Amount\n-1091062891.25\n", delimiter=","
        ))
        cell = rows[0].cells[0]
        assert cell == "-1091062891.25"
        assert Decimal(cell) == Decimal("-1091062891.25")

    def test_a_float_loses_cents_above_the_exactness_boundary(
        self,
    ) -> None:
        """The real float hazard, measured rather than assumed.

        `repr(float)` DOES round-trip exactly in Python, so a round-trip
        test proves nothing - my first version of this test asserted the
        wrong thing. The genuine failure is MAGNITUDE: float64 holds
        integers exactly only to 2**53, which in cents is
        90,071,992,547,409.91. Beyond that, cents are lost.

        MEASURED: `Decimal("90071992547409.93")` renders as
        `90071992547409.94` through a float - a silent one-cent error in
        a reconciliation that forbids any tolerance at all.

        The protected reference `-1,091,062,891.25` is well inside the
        boundary and survives a float today. That is precisely why the
        cell must stay text anyway: correctness that depends on every
        future value staying small is not correctness.
        """
        boundary_cents = 2 ** 53
        assert boundary_cents == 9007199254740992

        beyond = Decimal("90071992547409.93")
        assert Decimal(repr(float(beyond))) != beyond
        assert repr(float(beyond)) == "90071992547409.94"

        protected = Decimal("-1091062891.25")
        assert Decimal(repr(float(protected))) == protected
        assert abs(protected) * 100 < boundary_cents

    def test_leading_zeros_are_preserved(self) -> None:
        """CLAUDE.md: "Leading zeros matter." `lifnr` is stored unpadded
        and a zero-padded query returns 0 rows."""
        rows = list(rows_from_text("Vendor\n0000255249\n", delimiter=","))
        assert rows[0].cells[0] == "0000255249"

    def test_nothing_is_coerced_to_a_number(self) -> None:
        rows = list(rows_from_text("A,B\n007,1.50\n", delimiter=","))
        assert all(isinstance(c, str) for c in rows[0].cells)
        assert rows[0].cells == ("007", "1.50")

    def test_a_date_like_cell_is_not_parsed(self) -> None:
        """Three formats exist, varying per column. Parsing here would
        guess; C4 uses the verified format."""
        rows = list(rows_from_text("D\n01.02.2021\n", delimiter=","))
        assert rows[0].cells[0] == "01.02.2021"


class TestBoundedMemory:
    def test_the_iterator_does_not_accumulate(self, tmp_path: Path) -> None:
        """Pulling one row must not require reading the file. Proven by
        consuming a single row from a many-row file and checking the
        stats reflect only what was consumed."""
        body = "".join(f"{i},x\n" for i in range(1000))
        p = _write(tmp_path, "big.csv", "A,B\n" + body)
        st = ParseStats()
        it = iter_delimited(p, delimiter=",", stats=st)
        first = next(it)
        assert first.record_number == 1
        assert st.rows_read == 1, "the parser read ahead"
        it.close()

    def test_reading_a_header_does_not_read_the_data(
        self, tmp_path: Path
    ) -> None:
        """C2 must see the header of a multi-GiB file without opening it
        beyond its first record."""
        body = "".join(f"{i},x\n" for i in range(5000))
        p = _write(tmp_path, "big.csv", "A,B\n" + body)
        assert read_header(p, delimiter=",") == ("A", "B")

    def test_cancellation_stops_mid_stream(self, tmp_path: Path) -> None:
        body = "".join(f"{i},x\n" for i in range(1000))
        p = _write(tmp_path, "big.csv", "A,B\n" + body)
        seen = 0

        def cancel() -> bool:
            return seen >= 10

        for _ in iter_delimited(p, delimiter=",", cancel=cancel):
            seen += 1
        assert seen == 10

    def test_the_field_size_limit_is_raised_for_long_text(
        self, tmp_path: Path
    ) -> None:
        """KE5Z rows carry long free-text SGTXT values; csv's default
        limit of 131,072 is too small."""
        long_value = "x" * 200_000
        p = _write(tmp_path, "long.csv", f'A,B\n"{long_value}",2\n')
        rows = list(iter_delimited(p, delimiter=","))
        assert len(rows[0].cells[0]) == 200_000
        assert FIELD_SIZE_LIMIT > 131_072

    def test_the_global_field_limit_is_restored_afterwards(
        self, tmp_path: Path
    ) -> None:
        """Importing or using this module must not change another
        module's csv behaviour."""
        import csv as _csv

        before = _csv.field_size_limit()
        p = _write(tmp_path, "x.csv", "A\n1\n")
        list(iter_delimited(p, delimiter=","))
        assert _csv.field_size_limit() == before


class TestHeaderlessAndEmptySources:
    def test_a_file_with_no_header_yields_every_row(self) -> None:
        rows = list(rows_from_text("1,2\n3,4\n", delimiter=",",
                                   has_header=False))
        assert len(rows) == 2
        assert rows[0].cells == ("1", "2")

    def test_an_empty_file_has_no_header_to_read(
        self, tmp_path: Path
    ) -> None:
        p = _write(tmp_path, "empty.csv", "")
        with pytest.raises(ParseError, match="no header row"):
            read_header(p, delimiter=",")

    def test_a_header_only_file_yields_no_rows(self, tmp_path: Path) -> None:
        p = _write(tmp_path, "h.csv", "A,B\n")
        assert list(iter_delimited(p, delimiter=",")) == []
        assert count_records(p, delimiter=",") == 0

    def test_an_expected_column_count_can_be_supplied(self) -> None:
        """So a verified schema width governs, not the file's own header."""
        st = ParseStats()
        rows = list(rows_from_text(
            "A,B\n1,2\n", delimiter=",", expected_columns=3, stats=st
        ))
        assert rows[0].cells == ("1", "2", "")
        assert st.short_rows == 1


class TestStatsAreReportedNotUsedToDecideSuccess:
    def test_the_stats_dict_carries_every_counter(self) -> None:
        st = ParseStats()
        list(rows_from_text("A,B\n1,2\n1\n", delimiter=",", stats=st))
        d = st.as_dict()
        for key in ("rows_read", "clean_rows", "short_rows", "long_rows",
                    "empty_rows", "issue_sample"):
            assert key in d

    def test_there_is_no_success_flag(self) -> None:
        """A parse has findings, not a verdict. Deciding success is for
        reconciliation, which compares against an expected value."""
        assert not hasattr(ParseStats(), "ok")
        assert not hasattr(ParseStats(), "success")
        assert not hasattr(ParseStats(), "passed")
