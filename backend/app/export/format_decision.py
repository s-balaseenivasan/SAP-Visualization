"""Which format an export is delivered in, and why (Q21).

The decision is **centralised here** and taken from the row count alone,
because `docs/export/export_standards.md` requires it to be
configuration rather than a per-module choice, and because the user must
be told the format *before* the export begins.

Two numbers that are easy to confuse and must not be:

* **1,048,576** is Excel's absolute worksheet maximum, INCLUDING the
  header row. It is a property of the file format and is never used as
  the threshold.
* **1,000,000** is the threshold this application switches format at. It
  leaves ~48,575 rows of headroom so that a count which grows slightly
  between the estimate and the write cannot overflow a worksheet.

Truncation is forbidden outright, so when a count exceeds the Excel
capacity the answer is a different format, never fewer rows.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final

#: Excel's hard worksheet limit, header row included.
EXCEL_MAX_ROWS_INCLUDING_HEADER: Final = 1_048_576

#: Data rows that fit in one worksheet once the header is accounted for.
EXCEL_MAX_DATA_ROWS: Final = EXCEL_MAX_ROWS_INCLUDING_HEADER - 1

#: The format switch point. Deliberately below the hard limit.
EXPORT_THRESHOLD_ROWS: Final = 1_000_000

#: Data rows per CSV part above the threshold.
CSV_PARTITION_ROWS: Final = 1_000_000

#: Most data rows one PDF export may hold.
#:
#: A PDF is a PRINTABLE VIEW, not a data file: at A3 landscape a wide
#: report prints roughly 40 rows per page per column set, so 5,000 rows of
#: a 120-column report is already several hundred pages. Above this the
#: export is REFUSED with the reason, never cut short - truncation is
#: forbidden (`export_standards.md` §6) - and the user is pointed at Excel
#: or CSV, which carry any row count.
PDF_MAX_ROWS: Final = 5_000


class PdfTooLargeError(ValueError):
    """A PDF was requested for more rows than a printable view can hold."""

    def __init__(self, row_count: int) -> None:
        self.row_count = row_count
        super().__init__(
            f"{row_count:,} rows is more than a PDF export can hold "
            f"(limit {PDF_MAX_ROWS:,} rows). Narrow the selection or "
            "filters, or export to Excel or CSV, which carry every row."
        )


class ExportFormat(str, Enum):
    EXCEL = "xlsx"
    PARTITIONED_CSV = "csv-archive"
    PDF = "pdf"


@dataclass(frozen=True)
class FormatDecision:
    """What the user will receive, and the sentence explaining it."""

    fmt: ExportFormat
    row_count: int
    part_count: int
    threshold: int = EXPORT_THRESHOLD_ROWS
    explicit_csv: bool = False

    @property
    def is_partitioned(self) -> bool:
        return self.part_count > 1

    @property
    def notice(self) -> str:
        """The pre-export notice Q21 requires, in the prescribed shape.

        `export_standards.md` §6 fixes the shape by example:
        "2,300,000 rows. This exceeds Excel's capacity, so the export
        will be delivered as 3 CSV files in a single ZIP archive."
        """
        rows = f"{self.row_count:,} row{'' if self.row_count == 1 else 's'}"
        if self.fmt is ExportFormat.PDF:
            return (
                f"{rows}. The export will be delivered as one PDF document "
                "(A3 landscape, printable view; wide reports continue on "
                "further column sets). Use Excel or CSV to reconcile figures."
            )
        if self.fmt is ExportFormat.EXCEL:
            return f"{rows}. The export will be delivered as one Excel workbook."

        files = (
            f"{self.part_count} CSV "
            f"file{'' if self.part_count == 1 else 's'} in a single ZIP archive"
        )
        if self.explicit_csv and self.row_count < self.threshold:
            return f"{rows}. The export will be delivered as {files}."
        # Two different reasons, and saying the wrong one misleads. A
        # count between the 1,000,000 threshold and Excel's 1,048,575
        # data-row capacity WOULD still open in Excel; it is this
        # application's threshold it crossed, not Excel's limit. Claiming
        # otherwise next to a single-part archive reads as a bug.
        if self.row_count > EXCEL_MAX_DATA_ROWS:
            reason = "This exceeds Excel's capacity"
        else:
            reason = (
                f"This reaches the {self.threshold:,}-row export threshold"
            )
        return f"{rows}. {reason}, so the export will be delivered as {files}."

    def to_dict(self) -> dict[str, object]:
        return {
            "format": self.fmt.value,
            "row_count": self.row_count,
            "part_count": self.part_count,
            "partitioned": self.is_partitioned,
            "threshold": self.threshold,
            "notice": self.notice,
        }


def decide(row_count: int, *, requested_format: str = "auto") -> FormatDecision:
    """Choose the delivery format for `row_count` data rows.

    Raises:
        PdfTooLargeError: if a PDF is requested for more than
            `PDF_MAX_ROWS` rows.
        ValueError: if `row_count` is negative - a caller that computed a
            negative count has a defect, and silently coercing it to 0
            would produce an empty export reported as a success.
    """
    if row_count < 0:
        raise ValueError(f"row_count cannot be negative: {row_count}")

    if requested_format == "pdf":
        # Refused, never shortened: a PDF holding the first 5,000 of
        # 80,000 rows would be a truncated export reported as a success.
        if row_count > PDF_MAX_ROWS:
            raise PdfTooLargeError(row_count)
        return FormatDecision(fmt=ExportFormat.PDF, row_count=row_count, part_count=1)

    if requested_format == "csv":
        parts = max(1, (row_count + CSV_PARTITION_ROWS - 1) // CSV_PARTITION_ROWS)
        return FormatDecision(
            fmt=ExportFormat.PARTITIONED_CSV,
            row_count=row_count,
            part_count=parts,
            explicit_csv=True,
        )

    if row_count < EXPORT_THRESHOLD_ROWS:
        return FormatDecision(
            fmt=ExportFormat.EXCEL, row_count=row_count, part_count=1
        )

    # Ceiling division: a remainder needs its own part, and a part that
    # was dropped would be a silently truncated export.
    parts = (row_count + CSV_PARTITION_ROWS - 1) // CSV_PARTITION_ROWS
    return FormatDecision(
        fmt=ExportFormat.PARTITIONED_CSV, row_count=row_count, part_count=parts
    )


def part_name(*, t_code: str, company_code: str, stamp: str, index: int, total: int) -> str:
    """`FBL1N_6400_20191231_part-001-of-003.csv`.

    Zero-padded to a fixed width so lexical order equals logical order -
    `part-10` must never sort before `part-2` in a file listing.
    """
    if index < 1 or index > total:
        raise ValueError(f"part index {index} outside 1..{total}")
    width = max(3, len(str(total)))
    return (
        f"{t_code}_{company_code}_{stamp}"
        f"_part-{index:0{width}d}-of-{total:0{width}d}.csv"
    )
