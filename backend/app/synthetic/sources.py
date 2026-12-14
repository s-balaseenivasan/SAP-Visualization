"""§3/§4: synthetic SOURCE FILES for the end-to-end demonstration.

HOW THIS DIFFERS FROM `app.synthetic.fbl1n`
-------------------------------------------
`fbl1n.py` builds `SyntheticLineItem` objects for direct insertion. That
is right for seeding a fixture and **wrong** for the owner's §3, which
is explicit:

    "Do not substitute pre-seeded database records for records produced
     by the import engine."

So this module writes real **files on disk** - CSV, TAB-separated TXT
and XLSX - which then go through the actual chain: inventory →
selection → registration → layout verification → streaming parser →
typed conversion → COPY → checkpoint → reconciliation → publication.
Nothing here touches a database.

WHY THE EXPECTED TOTALS ARE COMPUTED, NOT DECLARED
--------------------------------------------------
`SyntheticExpectation` carries the record counts and exact per-currency
totals, derived from the rows as they are written. A declared constant
would be a second source of truth that drifts, and §10 forbids copying
an expectation into a result - so the expectation is computed from the
same rows the file receives, with `Decimal` throughout.

Note what the expectation does NOT do: it never reads the database. The
reconciliation compares it against an independent `DatabaseTotals`
measurement.

THE §4 SCENARIOS, AND WHY EACH IS HERE
--------------------------------------
Every scenario is one the real archive demonstrably contains, so a
demonstration without it proves nothing about the real import:

* **Leading-zero identifiers** - `lifnr` is stored unpadded and a
  zero-padded query returns 0 rows. COPY's text format must not eat the
  zeros.
* **Multiple companies, authorized and not** - CJI3_6400 holds 5,218
  rows belonging to other companies. Authorization filters on
  `company_code`, never `plant_code`.
* **Multiple currencies incl. RMB/CNY** - FBL1N_6400 carries 15
  currencies with `RMB` **and** `CNY` for the same one. Q19 reports CNY
  and preserves the source code, with no conversion.
* **Mixed date formats in one column** - proven: `MM/DD/YYYY` plus 51
  ISO values in `Document Date`. A day-first misread is silent for days
  1-12.
* **SAP null-date sentinels** - 4,056 values with year `0001`, recorded
  as *absent*, never quarantined.
* **Invalid optional and mandatory dates** - 139 impossible years with
  a VALID month and day. Repairing one from a sibling column would
  fabricate a business fact.
* **Multiline quoted text** - a naive `splitlines()` over-counts, so a
  complete import looks short.
* **Legitimate duplicate-valued and same-key-conflicting records** -
  the upstream extraction tool keeps both tiers and deletes nothing.
* **Independent extraction runs** - the KE5Z case: one filename in
  three places across two runs, 6,328,349 rows at stake.
* **Fiscal-year change** - company 6400 is calendar through FY2016,
  FY2017 is a 9-month stub, Oct-Sep from FY2018.

Q20 and Q22 are respected: **no vendor column and no payment-date
column appear in any generated file**, because neither concept has an
approved mapping.
"""
from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Final

# Imported rather than re-declared. Two independent spellings of the
# same source system is exactly the defect this import prevents: the
# RLS policy matches on company AND source system, so a value no user
# is granted makes every imported row unreachable.
from app.synthetic.fbl1n import SYNTHETIC_SOURCE_SYSTEM

__all__ = [
    "FORBIDDEN_CONCEPTS",
    "SOURCE_HEADER",
    "SyntheticExpectation",
    "SyntheticSourceRow",
    "build_demonstration_rows",
    "build_demonstration_rows_with_volume",
    "expectation_for",
    "write_csv",
    "write_tab_txt",
    "write_xlsx",
]

#: Concepts that must NEVER appear in a generated source file. Q20's
#: vendor pair is unresolved (same field duplicated, or two distinct
#: roles?) and Q22's payment date is absent from the data dictionary.
#: Generating either would make the demonstration look like it had an
#: approved mapping for a concept that does not.
FORBIDDEN_CONCEPTS: Final[frozenset[str]] = frozenset({
    "vendor",
    "vendor_code",
    "lifnr",
    "u_lifnr",
    "payment_date",
    "net_due_date",
})

#: Header written to every generated file. English business names only
#: (Q17): no SAP technical field name is application-facing.
SOURCE_HEADER: Final[tuple[str, ...]] = (
    "Company Code",
    "Source System",
    "Accounting Document Number",
    "Line Item Number",
    "Fiscal Year",
    "Fiscal Period",
    "Posting Date",
    "Document Date",
    "Amount in Local Currency",
    "Local Currency",
    "Amount in Document Currency",
    "Document Currency",
    "Line Item Text",
    "Clearing Date",
)


@dataclass(frozen=True)
class SyntheticSourceRow:
    """One row as it will be WRITTEN - strings, not typed values.

    Deliberately all strings: a source file has no types, and the point
    of the demonstration is that the conversion layer derives them. A
    dataclass of `date` and `Decimal` here would skip the step under
    test.
    """

    company_code: str
    source_system: str
    accounting_document_number: str
    line_item_number: str
    fiscal_year: str
    fiscal_period: str
    posting_date: str
    document_date: str
    amount_local: str
    local_currency: str
    amount_document: str
    document_currency: str
    line_item_text: str
    clearing_date: str
    #: What this row exercises, for the evidence report. Not written.
    scenario: str = ""
    #: True when the row is expected to load. False for rows a
    #: row-level quarantine must reject.
    expected_loaded: bool = True

    def as_tuple(self) -> tuple[str, ...]:
        return (
            self.company_code,
            self.source_system,
            self.accounting_document_number,
            self.line_item_number,
            self.fiscal_year,
            self.fiscal_period,
            self.posting_date,
            self.document_date,
            self.amount_local,
            self.local_currency,
            self.amount_document,
            self.document_currency,
            self.line_item_text,
            self.clearing_date,
        )


@dataclass(frozen=True)
class SyntheticExpectation:
    """Expected outcome, computed from the rows actually written.

    This is the SOURCE-side expectation. It is compared against an
    independently measured `DatabaseTotals`; it never reads a database,
    so the two sides of a reconciliation cannot collapse into one.
    """

    source_records: int
    expected_loaded: int
    expected_rejected: int
    #: Authorized-company totals only, per ISO 4217 reporting code.
    totals_by_currency: Mapping[str, Decimal]
    #: Reporting code -> source code, so Q19's preservation is checkable.
    source_currency_codes: Mapping[str, frozenset[str]]
    scenarios: tuple[str, ...] = ()
    authorized_companies: frozenset[str] = frozenset()

    def total_for(self, currency: str) -> Decimal:
        return self.totals_by_currency.get(currency, Decimal("0"))

    def describe(self) -> str:
        lines = [
            f"{self.source_records} source records, "
            f"{self.expected_loaded} expected to load, "
            f"{self.expected_rejected} expected rejected",
        ]
        for code in sorted(self.totals_by_currency):
            src = ", ".join(sorted(self.source_currency_codes[code]))
            lines.append(
                f"  {code}: {self.totals_by_currency[code]} "
                f"(source codes: {src})"
            )
        return "\n".join(lines)


def _row(
    *,
    doc: str,
    scenario: str,
    company: str = "6400",
    item: str = "1",
    year: str = "2019",
    period: str = "1",
    posting: str = "03/31/2019",
    document: str = "03/30/2019",
    amount: str = "1000.00",
    local_currency: str = "INR",
    amount_doc: str | None = None,
    doc_currency: str | None = None,
    text: str = "Synthetic demonstration line",
    clearing: str = "",
    expected_loaded: bool = True,
) -> SyntheticSourceRow:
    return SyntheticSourceRow(
        company_code=company,
        # The SAME value app/synthetic/fbl1n.py uses, and the same value
        # the dev users are granted. These disagreed - "SYNTH" here,
        # "SYNTH-DEV" there - and the RLS policy requires BOTH company
        # and source system to match, so every row imported from these
        # files was unreachable by every user. It stayed invisible while
        # the API pool connected as a superuser, because RLS does not
        # apply to one: the mismatch and the bypass hid each other.
        source_system=SYNTHETIC_SOURCE_SYSTEM,
        accounting_document_number=doc,
        line_item_number=item,
        fiscal_year=year,
        fiscal_period=period,
        posting_date=posting,
        document_date=document,
        amount_local=amount,
        local_currency=local_currency,
        amount_document=amount if amount_doc is None else amount_doc,
        document_currency=(
            local_currency if doc_currency is None else doc_currency
        ),
        line_item_text=text,
        clearing_date=clearing,
        scenario=scenario,
        expected_loaded=expected_loaded,
    )


def build_demonstration_rows() -> tuple[SyntheticSourceRow, ...]:
    """The §4 scenario set. Small, exact and fully enumerated.

    Kept small on purpose: every row is individually justified above,
    and a reader must be able to check the expected total by hand. Bulk
    volume belongs in the storage benchmark, not here.
    """
    rows: list[SyntheticSourceRow] = [
        # --- Leading zeros. COPY's text format must preserve them, and
        # a zero-padded query against an unpadded store returns 0 rows.
        _row(
            doc="0000000100",
            scenario="leading_zero_identifier",
            amount="1500.00",
        ),
        _row(
            doc="0000000101",
            scenario="leading_zero_identifier",
            amount="-250.50",
        ),
        # --- Exact decimals, positive and negative. Decimal never
        # float: past 2^53 cents a float is inexact while repr() still
        # round-trips, so the naive check passes on a wrong value.
        _row(
            doc="0000000102",
            scenario="exact_decimal_large",
            amount="99999999999.99",
        ),
        _row(
            doc="0000000103",
            scenario="exact_decimal_negative",
            amount="-99999999999.99",
        ),
        # --- Multiple currencies, incl. the RMB/CNY grouping (Q19).
        # Reported as CNY, source code preserved, NO conversion.
        _row(
            doc="0000000104",
            scenario="currency_usd",
            amount="700.00",
            amount_doc="10.00",
            doc_currency="USD",
        ),
        _row(
            doc="0000000105",
            scenario="currency_rmb_reported_as_cny",
            amount="1200.00",
            amount_doc="100.00",
            doc_currency="RMB",
        ),
        _row(
            doc="0000000106",
            scenario="currency_cny_same_grouping",
            amount="1300.00",
            amount_doc="110.00",
            doc_currency="CNY",
        ),
        # --- Mixed date forms inside ONE column. Proven: FBL1N_6400's
        # Document Date carries MM/DD/YYYY and 51 ISO values.
        _row(
            doc="0000000107",
            scenario="date_iso_form_in_slash_column",
            document="2019-03-29",
            amount="400.00",
        ),
        # --- A slash date whose day exceeds 12, so a day-first misread
        # would fail loudly here but silently for the 1st-12th.
        _row(
            doc="0000000108",
            scenario="date_day_over_twelve_proves_month_first",
            document="03/25/2019",
            amount="410.00",
        ),
        # --- SAP null-date sentinel: recorded ABSENT, never quarantined.
        # 4,056 of these in the real file; counted as defects they would
        # bury the 139 that are real.
        _row(
            doc="0000000109",
            scenario="sentinel_null_date",
            clearing="0001-01-01",
            amount="420.00",
        ),
        _row(
            doc="0000000110",
            scenario="sentinel_null_date_empty",
            clearing="",
            amount="430.00",
        ),
        # --- Invalid OPTIONAL date: impossible year, valid month/day.
        # `clearing_date` is nullable, so this is a FIELD-level
        # quarantine and the record still loads - which matters, because
        # the 96 affected real records carry 2.45% of the total.
        _row(
            doc="0000000111",
            scenario="invalid_optional_date_field_quarantine",
            clearing="1010-06-17",
            amount="440.00",
        ),
        # --- Invalid MANDATORY date: `document_date` is NOT NULL, so no
        # field-level substitution is possible and the row is rejected.
        _row(
            doc="0000000112",
            scenario="invalid_mandatory_date_row_rejected",
            document="0201-02-13",
            amount="450.00",
            expected_loaded=False,
        ),
        # --- Legitimate duplicate-valued records. The extraction tool
        # keeps every member of this tier: "legitimate in SAP".
        _row(
            doc="0000000113",
            scenario="legitimate_duplicate_values",
            amount="500.00",
        ),
        _row(
            doc="0000000113",
            scenario="legitimate_duplicate_values",
            amount="500.00",
        ),
        # --- Same key, conflicting non-key values. All members kept.
        _row(
            doc="0000000114",
            scenario="same_key_other_values",
            amount="600.00",
            text="First variant",
        ),
        _row(
            doc="0000000114",
            scenario="same_key_other_values",
            amount="601.00",
            text="Second variant",
        ),
        # --- Multiline quoted text. A naive splitlines() over-counts,
        # making a complete import look short.
        _row(
            doc="0000000115",
            scenario="multiline_quoted_text",
            text="Line one\nLine two of the same field",
            amount="650.00",
        ),
        # --- Fiscal-year change. FY2017 for company 6400 is a 9-month
        # stub (Jan-Sep 2017); Oct-Sep from FY2018.
        _row(
            doc="0000000116",
            scenario="fiscal_stub_year_2017",
            year="2017",
            period="9",
            posting="09/28/2017",
            document="09/27/2017",
            amount="660.00",
        ),
        _row(
            doc="0000000117",
            scenario="fiscal_oct_sep_year_2018",
            year="2018",
            period="1",
            posting="10/02/2017",
            document="10/01/2017",
            amount="670.00",
        ),
        # --- An UNAUTHORIZED company. Must never reach a 6400 user's
        # report. Measured precedent: CJI3_6400 holds 5,218 rows of
        # other companies. Filtering is on company_code, never plant.
        _row(
            doc="0000000118",
            scenario="unauthorized_company_excluded",
            company="1885",
            amount="777.00",
            expected_loaded=True,
        ),
    ]
    return tuple(rows)


def build_demonstration_rows_with_volume(
    *, extra_rows: int = 80
) -> tuple[SyntheticSourceRow, ...]:
    """The §4 scenario set PLUS filler rows, for paging and sorting.

    The scenario rows come first and are untouched - they are the ones
    individually justified above, and the expected totals must stay
    hand-checkable. The filler exists only because server-side
    pagination and sorting cannot be demonstrated on a single page of
    rows: a `Next` button is correctly disabled when there is no next
    page, so a 21-row dataset makes the control untestable rather than
    broken.

    The filler is deliberately boring: one authorized company, one
    currency, no sentinels, no duplicates, no quarantine triggers. It
    must not add scenarios, because a reader reconciling the per-currency
    totals by hand needs the interesting rows to stay the only
    interesting rows. Its amounts and dates vary so that sorting has
    something to reorder and the totals still change under a filter.
    """
    if extra_rows < 0:
        raise ValueError("extra_rows cannot be negative")
    rows = list(build_demonstration_rows())
    for i in range(extra_rows):
        n = 200 + i
        # Spread across the fiscal year so a date sort is meaningful.
        month = (i % 12) + 1
        day = (i % 27) + 1
        rows.append(
            _row(
                doc=f"{n:010d}",
                scenario="volume_filler",
                # Varying amounts, so a sort by amount reorders and a
                # total is not a round multiple that could hide an
                # off-by-one.
                amount=f"{100 + i}.{(i % 100):02d}",
                posting=f"{month:02d}/{day:02d}/2019",
                document=f"{month:02d}/{day:02d}/2019",
                period=str(month),
                text=f"Volume filler row {i + 1}",
            )
        )
    return tuple(rows)


def expectation_for(
    rows: Sequence[SyntheticSourceRow],
    *,
    authorized_companies: Iterable[str] = ("6400",),
) -> SyntheticExpectation:
    """Compute the expected outcome FROM the rows. Never declared.

    Totals cover authorized companies only, because that is what an
    authorized user's report can ever sum. The unauthorized rows are
    still loaded (they are real archive content and must not be
    discarded) and simply fall outside the user's scope.
    """
    authorized = frozenset(authorized_companies)
    totals: dict[str, Decimal] = {}
    source_codes: dict[str, set[str]] = {}
    loaded = 0
    rejected = 0

    for row in rows:
        if row.expected_loaded:
            loaded += 1
        else:
            rejected += 1
            continue
        if row.company_code not in authorized:
            continue
        # Q19: RMB reports as CNY; the source code is preserved and no
        # monetary conversion happens.
        reporting = "CNY" if row.document_currency == "RMB" else (
            row.document_currency
        )
        totals[reporting] = totals.get(
            reporting, Decimal("0")
        ) + Decimal(row.amount_document)
        source_codes.setdefault(reporting, set()).add(
            row.document_currency
        )

    return SyntheticExpectation(
        source_records=len(rows),
        expected_loaded=loaded,
        expected_rejected=rejected,
        totals_by_currency=totals,
        source_currency_codes={
            k: frozenset(v) for k, v in source_codes.items()
        },
        scenarios=tuple(
            dict.fromkeys(r.scenario for r in rows if r.scenario)
        ),
        authorized_companies=authorized,
    )


def _assert_no_forbidden_concept(header: Sequence[str]) -> None:
    """Refuse to write a file naming an unapproved concept.

    Q20's vendor pair and Q22's payment date have no approved mapping.
    A generated file containing either would make the demonstration
    appear to cover a concept the project has explicitly blocked.
    """
    lowered = {h.strip().lower().replace(" ", "_") for h in header}
    clash = sorted(lowered & FORBIDDEN_CONCEPTS)
    if clash:
        raise ValueError(
            f"refusing to write a synthetic source naming {clash}: "
            f"Q20 (vendor identity) and Q22 (payment date / net due "
            f"date) are unresolved, so no approved mapping exists and "
            f"a file carrying them would overstate what is "
            f"demonstrated"
        )


def write_csv(
    path: Path, rows: Sequence[SyntheticSourceRow], *, bom: bool = False
) -> Path:
    """Write a comma-delimited source file.

    `bom` reproduces the measured reality that `.csv` deliverables carry
    a UTF-8 BOM while `.txt` ones do not. Unhandled, FBL1N's first
    column is named `﻿Company Code`, never matches `Company Code`,
    and the column carrying company identity silently fails to resolve.
    """
    _assert_no_forbidden_concept(SOURCE_HEADER)
    path.parent.mkdir(parents=True, exist_ok=True)
    encoding = "utf-8-sig" if bom else "utf-8"
    with path.open("w", newline="", encoding=encoding) as fh:
        writer = csv.writer(fh, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(SOURCE_HEADER)
        for row in rows:
            writer.writerow(row.as_tuple())
    return path


def write_tab_txt(
    path: Path, rows: Sequence[SyntheticSourceRow]
) -> Path:
    """Write a TAB-separated source file, as SAP's own `.txt` exports.

    Measured: `job1021_MB51.txt` begins `50 6c 61 6e 74` (`Plant`) with
    no BOM, so the `.txt` form is written without one. Newlines inside a
    field are replaced: a TAB-separated export has no quoting, so an
    embedded newline there really would break the row - the multiline
    case belongs to the CSV form, where quoting makes it legal.
    """
    _assert_no_forbidden_concept(SOURCE_HEADER)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        fh.write("\t".join(SOURCE_HEADER) + "\n")
        for row in rows:
            flat = [
                v.replace("\n", " ").replace("\t", " ")
                for v in row.as_tuple()
            ]
            fh.write("\t".join(flat) + "\n")
    return path


def write_xlsx(
    path: Path, rows: Sequence[SyntheticSourceRow]
) -> Path:
    """Write an .xlsx source file.

    Every cell is written as TEXT, deliberately. Excel would otherwise
    coerce `0000000100` to the number 100 - destroying the leading
    zeros this demonstration exists to preserve - and reinterpret
    `03/31/2019` using the reader's locale, which is how a day-first
    misread becomes silent.
    """
    _assert_no_forbidden_concept(SOURCE_HEADER)
    from openpyxl import Workbook

    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.append(list(SOURCE_HEADER))
    for row in rows:
        ws.append(list(row.as_tuple()))
    for excel_row in ws.iter_rows():
        for cell in excel_row:
            cell.number_format = "@"
    wb.save(path)
    return path
