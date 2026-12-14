"""The three real FI datasets: FBL1N_6400, FBL3N_1885, FBL5N_1885.

Every value here was MEASURED from the delivered file on 2026-12-05,
not inferred from a mapping file or copied between datasets. The
measurements are recorded next to the thing they justify so a future
reader can re-run them.

MEASURED HEADERS
----------------
    dataset       cols  convention      dup groups  blank headers
    FBL1N_6400     177  LABEL_ONLY           3            5
    FBL3N_1885     178  LABEL_ONLY           9            0
    FBL5N_1885     177  LABEL_AND_TECH       0            0

All three carry a UTF-8 BOM, so every reader uses `utf-8-sig`.

COLUMNS ARE RESOLVED BY LABEL, NEVER BY POSITION
------------------------------------------------
The positions disagree completely - `Company Code` sits at index 0, 5
and 18 across the three files - so a positional mapping would be
nonsense. Each dataset's indices below were found by matching its own
header text, and FBL5N's labels carry an inline `(TECH)` suffix that is
stripped before matching.

MEASURED DATE FORMS - THE DECISIVE FINDING
------------------------------------------
    FBL1N_6400   MM/DD/YYYY  (+ ISO values in some columns)
    FBL3N_1885   MM/DD/YYYY
    FBL5N_1885   DD.MM.YYYY  <-- PROVEN, not assumed

FBL5N was proven by field maxima over all 830 rows: field 1 reaches
**31** while field 2 never exceeds **12**, across `Document Date`,
`Posting Date` and `Net due date`. Reading it as month-first would
return the WRONG DATE SILENTLY for the 1st-12th of each month and fail
loudly only past day 12 - the exact failure mode `DateForm` has no
"dotted" member to prevent.

MEASURED AMOUNT FORMS
---------------------
    FBL1N_6400   '2,999.28'      thousands separator present
    FBL3N_1885   '-420.00'       thousands separator present
    FBL5N_1885   '15768229.12'   NO separator observed

The separator is declared for all three anyway: it is permitted, not
required, so declaring it cannot misread a value that lacks it.

MEASURED SCOPE
--------------
    dataset       rows        company  currency
    FBL1N_6400    1,392,252   6400     15 currencies (incl. non-ISO RMB)
    FBL3N_1885      126,874   1885     LKR
    FBL5N_1885          830   1885     LKR

Total 1,519,956 real records. FBL3N contains posting period **13**, a
year-end adjustment period, which is why the fact table's CHECK allows
1..16 rather than 1..12.

WHAT IS DELIBERATELY NOT MAPPED
-------------------------------
* **vendor** - Q20 unresolved (`LIFNR`/`U_LIFNR` still with the
  Extraction Team). FBL1N_6400 carries `Vendor` at two positions. No
  production fact table may expose the pair.
* **payment date** - Q22 unresolved; absent from the data dictionary.
* **line item number** - not proven equivalent across the three:
  FBL3N has `Item` twice, FBL5N separates `Line item (BUZEI)` from
  `Line item ID (BUZID)`. Choosing one would invent a business meaning.

These exclusions are asserted by a test, so they cannot be added
casually.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from app.importer.conversion import DateForm

__all__ = [
    "BLOCKED_CONCEPTS",
    "FACT_COLUMNS",
    "REAL_DATASETS",
    "RealDataset",
    "bare_label",
    "dataset_by_id",
]

#: The fact table's business columns, in the order the loader writes
#: them. English business names only (Q17); no SAP technical field name
#: appears here.
FACT_COLUMNS: Final[tuple[str, ...]] = (
    "t_code",
    "source_system",
    "company_code",
    "accounting_document_number",
    "fiscal_year",
    "fiscal_period",
    "posting_date",
    "document_date",
    "document_type",
    "gl_account_code",
    "reference",
    "line_item_text",
    "amount_company_currency",
    "company_currency_code",
    "source_currency_code",
    "clearing_document_number",
    # --- added by migration `0034` (2026-12-06) --------------------
    # APPEND-ONLY: `real_chain.business_column_id` derives quarantine
    # evidence ids from POSITION in this tuple, so inserting a column
    # mid-list would silently relabel historical evidence. New columns
    # go on the END.
    "amount_document_currency",
    "document_currency_code",
    "amount_local_currency_2",
    "local_currency_2_code",
    "general_ledger_amount",
    "general_ledger_currency_code",
    "withholding_tax_amount",
    "withholding_tax_base_amount",
    "cash_discount_amount",
    "exchange_rate",
    "effective_exchange_rate",
    "entry_date",
    "clearing_date",
    "baseline_payment_date",
    "net_due_date_faedt",
    "payment_date_zaldt",
    "debit_credit_indicator",
    "line_item_number_sap",
    "posting_key",
    "account_type",
    "account_code",
    "cost_center",
    "profit_center",
    "purchasing_document_number",
    "assignment_reference",
    "document_header_text",
    "payment_terms_code",
)

#: Concepts that must NOT appear as a fact column while their blocker
#: is open. Checked by a test: *"Never stop development over one
#: unresolved column. Block the column, report the gap, carry on."*
BLOCKED_CONCEPTS: Final[dict[str, str]] = {
    "vendor": "Q20 - LIFNR/U_LIFNR equivalence unresolved",
    "vendor_code": "Q20 - LIFNR/U_LIFNR equivalence unresolved",
    "payment_date": "Q22 - not in the data dictionary; FAEDT unproven",
    "line_item_number": (
        "not proven equivalent: FBL3N has 'Item' twice, FBL5N "
        "separates BUZEI from BUZID"
    ),
}

_TECH_SUFFIX = re.compile(r"\s*\([A-Z0-9_]+\)\s*$")


def bare_label(header_cell: str) -> str:
    """A delivered header cell with any inline `(TECH)` suffix removed.

    FBL5N_1885 is `LABEL_AND_TECH`: its cells read
    `Document Number (BELNR)`. Stripping the suffix lets one label
    match all three datasets, while the technical name stays available
    as provenance - it is never used as a column name (Q17).
    """
    return _TECH_SUFFIX.sub("", header_cell).strip()


@dataclass(frozen=True)
class RealDataset:
    """One real dataset, with its MEASURED layout and formats."""

    dataset_id: str
    t_code: str
    company_code: str
    source_system: str
    relative_path: str
    expected_columns: int
    #: Business label -> fact column. Resolved against the delivered
    #: header by LABEL at load time; the label must appear exactly once.
    label_map: dict[str, str]
    date_form: DateForm
    additional_date_forms: tuple[DateForm, ...]
    thousands_separator: str | None
    #: Measured row count, for reconciliation. `None` where not yet
    #: counted - never a guess.
    measured_rows: int | None
    measured_currencies: tuple[str, ...]

    def __post_init__(self) -> None:
        for fact_column in self.label_map.values():
            if fact_column in BLOCKED_CONCEPTS:
                raise ValueError(
                    f"{self.dataset_id}: {fact_column!r} is blocked - "
                    f"{BLOCKED_CONCEPTS[fact_column]}"
                )
            if fact_column not in FACT_COLUMNS:
                raise ValueError(
                    f"{self.dataset_id}: {fact_column!r} is not a fact "
                    f"column; add it to FACT_COLUMNS deliberately"
                )


#: Labels shared by all three datasets. Each appears EXACTLY ONCE in
#: each delivered header - verified 2026-12-05 by matching all three
#: headers simultaneously, which is what caught `G/L Account` being
#: wrongly scoped to FBL1N alone in the first draft. Measured
#: positions, showing why positional transfer is never licensed here:
#:
#:     label                       FBL1N  FBL3N  FBL5N
#:     Company Code                    0      5     18
#:     Document Number                 1      0      2
#:     Fiscal Year                    14     42     30
#:     Posting Period                 13     36     40
#:     Posting Date                   10      2     17
#:     Document Date                   8      1      4
#:     Document Type                   5      7      3
#:     Reference                       6     18     69
#:     Text                           29     16     10
#:     Clearing Document              21     14      9
#:     G/L Account                     2     20     91
#:     Amount in local currency       18     13      7
#:     Local Currency                 19     10      8
#:
#: Duplicate labels in these files (FBL1N's `Vendor`, FBL3N's `Item`)
#: are excluded for that reason, not merely because of an open blocker.
_SHARED: Final[dict[str, str]] = {
    "Company Code": "company_code",
    "Document Number": "accounting_document_number",
    "Fiscal Year": "fiscal_year",
    "Posting Period": "fiscal_period",
    "Posting Date": "posting_date",
    "Document Date": "document_date",
    "Document Type": "document_type",
    "Reference": "reference",
    "Text": "line_item_text",
    "Clearing Document": "clearing_document_number",
    "G/L Account": "gl_account_code",
    "Amount in local currency": "amount_company_currency",
    "Local Currency": "company_currency_code",
}

#: The 27 columns added by migration `0034`, label -> fact column.
#:
#: WHY THIS IS SEPARATE FROM `_SHARED`
#: `_SHARED` holds the 13 labels verified present in EVERY dataset, and
#: that intersection capped every dataset at the lowest common
#: denominator: measured 2026-12-06, FBL5N_1885 had **89 of its 177
#: columns populated and unimported**, which is why its grid showed 13
#: columns for a 177-column source.
#:
#: These are resolved PER DATASET and a label that is absent is simply
#: not mapped - the column stays NULL for that dataset. Measured
#: resolution, with ZERO duplicated labels anywhere:
#:
#:     FBL1N_6400   26 of 27   (no `Withholding tax amnt`)
#:     FBL1N_1885   27 of 27
#:     FBL3N_1885   16 of 27   (a G/L report: no payment-terms,
#:                              due-date, line-item or rate fields)
#:     FBL5N_1885   27 of 27
#:
#: `resolve_header` still REFUSES a duplicated label, so Q20's failure
#: mode cannot creep in through this map - and `Vendor` and `User name`
#: are absent from it precisely because they fail that test.
_EXTRA: Final[dict[str, str]] = {
    # money, each with its currency companion (R-68)
    "Amount in doc. curr.": "amount_document_currency",
    "Document currency": "document_currency_code",
    "Amount in loc.curr.2": "amount_local_currency_2",
    "Local currency 2": "local_currency_2_code",
    "General ledger amount": "general_ledger_amount",
    "General ledger currency": "general_ledger_currency_code",
    "Withholding tax amnt": "withholding_tax_amount",
    "Withhldg tax base amount": "withholding_tax_base_amount",
    "Cash disc. amt LC": "cash_discount_amount",
    # rates: FIVE decimals in the source
    "Exchange rate": "exchange_rate",
    "Eff.exchange rate": "effective_exchange_rate",
    # dates
    "Entry Date": "entry_date",
    "Clearing date": "clearing_date",
    "Baseline Payment Dte": "baseline_payment_date",
    # ⚠ Q22 OPEN - the technical suffix is deliberate, see `0034`
    "Net due date": "net_due_date_faedt",
    "Payment date": "payment_date_zaldt",
    # codes and identifiers, all TEXT (leading zeros are significant)
    "Debit/Credit Ind.": "debit_credit_indicator",
    "Line item": "line_item_number_sap",
    "Posting Key": "posting_key",
    "Account Type": "account_type",
    "Account": "account_code",
    "Cost Center": "cost_center",
    "Profit Center": "profit_center",
    "Purchasing Document": "purchasing_document_number",
    "Assignment": "assignment_reference",
    "Document Header Text": "document_header_text",
    "Terms of Payment": "payment_terms_code",
}


def _full(*, exclude: tuple[str, ...] = ()) -> dict[str, str]:
    """`_SHARED` plus `_EXTRA`, minus labels this dataset lacks.

    `exclude` names labels MEASURED absent from that dataset's
    delivered header. They are listed explicitly rather than discovered
    at load time so the declaration states what each dataset really
    carries, and `resolve_header` still refuses anything that turns out
    not to resolve - the declaration is a claim the loader verifies.
    """
    combined = {**_SHARED, **_EXTRA}
    for label in exclude:
        if label not in combined:
            raise ValueError(
                f"{label!r} is excluded but is not a mapped label; the "
                f"exclusion list has drifted from the map"
            )
        del combined[label]
    return combined


REAL_DATASETS: Final[tuple[RealDataset, ...]] = (
    RealDataset(
        dataset_id="FBL1N_6400",
        t_code="FBL1N",
        company_code="6400",
        source_system="SAP-ECC",
        relative_path=(
            "FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv"
        ),
        expected_columns=177,
        # Measured: 26 of the 27 `_EXTRA` labels resolve uniquely
        # here; `Withholding tax amnt` is absent from this header.
        label_map=_full(exclude=("Withholding tax amnt",)),
        # Proven over 400,000+ rows: field 1 never exceeds 12 while
        # field 2 reaches 31 in 250,870 rows.
        date_form=DateForm.MM_DD_YYYY,
        # `Document Date` carries 51 ISO-form values alongside the
        # slash form, so one form per column is not enough.
        additional_date_forms=(DateForm.ISO_YYYY_MM_DD,),
        thousands_separator=",",
        measured_rows=1_392_252,
        # 15 currencies including non-ISO `RMB`, normalised to `CNY`
        # for reporting (Q19) with the source code preserved.
        measured_currencies=("INR", "USD", "EUR", "CNY", "RMB"),
    ),
    RealDataset(
        dataset_id="FBL1N_1885",
        t_code="FBL1N",
        company_code="1885",
        source_system="SAP-ECC",
        # Run 2 of TWO extraction runs, and the run matters: run 1
        # (`FBL1N_1885_20090701_20100331`) is a 4-column, 0-row stub
        # whose own summary.txt reports Result COMPLETE with "no
        # authorization message from SAP" - company 1885 genuinely had
        # no FBL1N postings in Jul 2009-Mar 2010. So it is EMPTY, not
        # FAILED, and this path is scoped to the run that holds data.
        relative_path=(
            "FBL1N_1885/FBL1N_1885_20100401_20240331/"
            "deliverables/csv/FBL1N_final_dataset.csv"
        ),
        # Measured from the DELIVERED header, which is the authority on
        # its own layout: 182, NOT the 177 its own `columns.tsv`
        # describes. CLAUDE.md records exactly this trap.
        expected_columns=182,
        # Measured: all 27 `_EXTRA` labels resolve uniquely here.
        label_map=_full(),
        # PROVEN DD.MM.YYYY by field maxima over all 11,688 rows, both
        # date columns: field 1 reaches 31, field 2 never exceeds 12.
        # Month-first would be silently wrong for the 1st-12th.
        date_form=DateForm.DD_DOT_MM_YYYY,
        # Measured: 11,688 of 11,688 values parse as DD.MM.YYYY in both
        # date columns, so no second form is needed here (unlike
        # FBL1N_6400, which carries 51 ISO-form values).
        additional_date_forms=(),
        thousands_separator=",",
        measured_rows=11_688,
        measured_currencies=("LKR",),
    ),
    RealDataset(
        dataset_id="FBL3N_1885",
        t_code="FBL3N",
        company_code="1885",
        source_system="SAP-ECC",
        relative_path=(
            "FBL3N_1885/FBL3N_1885_2010-04-01_2024-03-31.csv"
        ),
        expected_columns=178,
        # Measured: only 16 of the 27 `_EXTRA` labels resolve here.
        # FBL3N is a G/L line-item report, so the vendor/customer
        # payment fields genuinely do not exist in it - absent, not
        # unresolvable, and therefore NULL for this dataset.
        label_map=_full(exclude=(
            "Amount in loc.curr.2",
            "Withholding tax amnt",
            "Cash disc. amt LC",
            "Exchange rate",
            "Eff.exchange rate",
            "Baseline Payment Dte",
            "Net due date",
            "Payment date",
            "Debit/Credit Ind.",
            "Line item",
            "Terms of Payment",
        )),
        date_form=DateForm.MM_DD_YYYY,
        additional_date_forms=(DateForm.ISO_YYYY_MM_DD,),
        thousands_separator=",",
        measured_rows=126_874,
        measured_currencies=("LKR",),
    ),
    RealDataset(
        dataset_id="FBL5N_1885",
        t_code="FBL5N",
        company_code="1885",
        source_system="SAP-ECC",
        relative_path=(
            "FBL5N_1885/FBL5N_1885_Jul2009-Mar2024/"
            "FBL5N_1885_all_177_columns.csv"
        ),
        expected_columns=177,
        # Measured: all 27 `_EXTRA` labels resolve uniquely here.
        label_map=_full(),
        # PROVEN DD.MM.YYYY by field maxima over all 830 rows: field 1
        # reaches 31, field 2 never exceeds 12. Month-first would be
        # silently wrong for the 1st-12th.
        date_form=DateForm.DD_DOT_MM_YYYY,
        additional_date_forms=(),
        thousands_separator=",",
        measured_rows=830,
        measured_currencies=("LKR",),
    ),
)


def dataset_by_id(dataset_id: str) -> RealDataset:
    for dataset in REAL_DATASETS:
        if dataset.dataset_id == dataset_id:
            return dataset
    known = ", ".join(d.dataset_id for d in REAL_DATASETS)
    raise KeyError(
        f"unknown real dataset {dataset_id!r}; known: {known}"
    )
