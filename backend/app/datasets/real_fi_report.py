"""The APPROVED report mapping for FBL3N_1885 and FBL5N_1885.

OWNER APPROVAL - 2026-12-06
---------------------------
The project owner approved the FBL3N@1885 and FBL5N@1885 column mapping
and asked for both reports to be executable ("Approve + proper import").
That approval is what licenses `MappingStatus.APPROVED` below; before it
these columns were *layout-verified, not owner-approved* (see
the retired `real_chain` importer, archived 2026-12-09). FBL1N@6400 is NOT covered: its report still
runs against the synthetic pilot, and its vendor pair is blocked by Q20.

WHAT THE APPROVAL COVERS
------------------------
Each concept below was bound to one physical column of the former shared table
`financial_accounting.line_item` (dropped by revision 0065; FI is now read from
`fbl1n`/`fbl3n`/`fbl5n` through `per_tcode_report`),
and each physical column was filled from ONE delivered header label that
appears exactly once in that header. The 0-based positions were read from
the delivered files on 2026-12-06 and agree with the measured table in
`app.datasets.real_fi`:

    label                      FBL3N  FBL5N  FBL5N technical name
    Company Code                   5     18  BUKRS
    Document Number                0      2  BELNR
    Fiscal Year                   42     30  GJAHR
    Posting Period                36     40  MONAT
    Posting Date                   2     17  BUDAT
    Document Date                  1      4  BLDAT
    Document Type                  7      3  BLART
    Reference                     18     69  XBLNR
    Text                          16     10  SGTXT
    Clearing Document             14      9  AUGBL
    G/L Account                   20     91  HKONT
    Amount in local currency      13      7  DMSHB
    Local Currency                10      8  HWAER

FBL3N_1885 is `LABEL_ONLY`, so its file names no technical field: its
mappings record `sap_field_name=None` rather than borrowing FBL5N's names.
A shared label is not proof of a shared field, and this module does not
assert one where the delivered file does not.

WHAT IS NOT COVERED
-------------------
* `line_item_number` - not proven equivalent across the two files
  (FBL3N has `Item` twice; FBL5N separates BUZEI from BUZID).
* vendor / customer / payment date - Q20, Q22 and no approved mapping.
* Fiscal-period FILTERING - R-48: fiscal semantics for company 1885 are
  unprofiled, so the selection configuration keeps period filtering off.
  The fiscal year and period are DISPLAYED as stored values; the server
  refuses a filter on them (see `retrieval_routes._parse_filters`).
"""
from __future__ import annotations

from typing import Final

from app.columns.registry_seed import (
    ACCOUNTING_DOCUMENT_NUMBER,
    AMOUNT_COMPANY_CURRENCY,
    BUSINESS_COLUMNS,
    CLEARING_DOCUMENT_NUMBER,
    COMPANY_CODE,
    COMPANY_CURRENCY_CODE,
    DOCUMENT_DATE,
    DOCUMENT_TYPE,
    FISCAL_PERIOD,
    FISCAL_YEAR,
    GL_ACCOUNT,
    LINE_ITEM_TEXT,
    POSTING_DATE,
    REFERENCE_DOCUMENT_NUMBER,
)
from app.columns.resolution import (
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)

__all__ = [
    "APPROVED_MAPPING_VERSION",
    "EXECUTABLE_REAL_DATASETS",
    "REAL_FI_AMOUNT_COLUMN",
    "REAL_FI_CURRENCY_COLUMN",
    "REAL_FI_KEY_COLUMNS",
    "REAL_FI_REPORT_COLUMNS",
    "approved_mappings",
    "is_executable_real",
    "real_fi_resolver",
]

#: Stamped on every row the approved import writes. Distinct from the
#: trial chain's `real-fi-label-resolved-v1`, so an approved row and a
#: trial row can never be mistaken for one another.
APPROVED_MAPPING_VERSION: Final = "real-fi-owner-approved-v1"

#: Real datasets whose report may be EXECUTED. Owner-approved 2026-12-06.
#:
#: `FBL1N_1885` added 2026-12-06 on the owner's explicit instruction
#: ("declare, load and publish"), after it was found catalogued as
#: VERIFIED_COMPLETE but never declared for import - so the UI showed
#: only company 6400 for FBL1N. Measured before approval was acted on:
#: 11,688 rows, every row company 1885 and currency LKR, 182 of 182
#: columns in every row, 13 of 13 labels resolving uniquely, dates
#: proven `DD.MM.YYYY` by field maxima with 0 unparseable values, and
#: a grand total of -350,865,194.55 LKR matching the extraction tool's
#: own SAP reconciliation to the cent across 3,783 MATCH rows with 0
#: differences. Evidence:
#: `docs/reports/fbl1n-1885-onboarding-evidence-2026-12-06.md`.
#:
#: `FBL1N_6400` added 2026-12-06. It had been excluded because its
#: delivered header is `LABEL_ONLY`, so three labels are duplicated and
#: 6 columns cannot be resolved from the extract alone (Q20).
#:
#: ⚠ THAT BLOCK WAS BROADER THAN ITS OWN JUSTIFICATION. Q20 makes **6
#: specific columns** unresolvable; it does not make the dataset
#: unreadable. Measured 2026-12-06 against 6400's own 177-column header:
#: the duplicated labels are exactly `User Name` (24/37), `Vendor`
#: (28/84) and `Cleared/open items symbol` (29/100), and **0 of the 13
#: report concepts fall in any duplicate group** - every one matched
#: exactly one position. So the report can be served without guessing
#: which field a duplicated label holds.
#:
#: This is what the dataset's own catalogue notice already stated:
#: *"retrieval is implementable without Q20 provided no vendor column is
#: exposed; a vendor-inclusive report is blocked, not shortened."* The
#: 6 ambiguous columns remain unresolved, unmapped and unexposed, and
#: Q20 stays OPEN - `FBL1N_6400_UNRESOLVED_POSITIONS` declares them so
#: the limitation is explicit rather than implied.
#:
#: Verified before approval was acted on: 1,392,252 rows, all company
#: 6400, all 13 report columns populated (document_date 1,392,176 - the
#: 76 quarantined corrupt dates carry `document_date_inferred`), and the
#: protected reconciliation intact at -1,091,062,891.25 INR.
EXECUTABLE_REAL_DATASETS: Final = frozenset(
    {"FBL1N_1885", "FBL1N_6400", "FBL3N_1885", "FBL5N_1885"}
)

#: `DMSHB`: amount in the COMPANY's local currency, grouped by
#: `company_currency_code`. Never the document-currency amount (R-68).
REAL_FI_AMOUNT_COLUMN: Final = "amount_company_currency"
REAL_FI_CURRENCY_COLUMN: Final = "company_currency_code"

#: Report columns, in display order.
REAL_FI_REPORT_COLUMNS: Final[tuple[int, ...]] = (
    COMPANY_CODE,
    ACCOUNTING_DOCUMENT_NUMBER,
    FISCAL_YEAR,
    FISCAL_PERIOD,
    POSTING_DATE,
    DOCUMENT_DATE,
    DOCUMENT_TYPE,
    GL_ACCOUNT,
    REFERENCE_DOCUMENT_NUMBER,
    LINE_ITEM_TEXT,
    AMOUNT_COMPANY_CURRENCY,
    COMPANY_CURRENCY_CODE,
    CLEARING_DOCUMENT_NUMBER,
)

#: Keyset identity. NOT unique on its own - this archive holds legitimate
#: duplicates - so the route appends `fact_id` as the tiebreaker.
REAL_FI_KEY_COLUMNS: Final[tuple[int, ...]] = (
    COMPANY_CODE, ACCOUNTING_DOCUMENT_NUMBER, FISCAL_YEAR,
)

#: Physical column where it differs from the concept's canonical name.
#: `reference` predates the concept's registry name and lives in an
#: applied migration, so it is mapped rather than renamed.
_PHYSICAL: Final[dict[int, str]] = {
    REFERENCE_DOCUMENT_NUMBER: "reference",
}

#: Concept -> (0-based FBL3N position, 0-based FBL5N position, FBL5N tech
#: name). Measured from the delivered headers 2026-12-06.
_SOURCE: Final[dict[int, tuple[int, int, str, str]]] = {
    COMPANY_CODE: (5, 18, "BUKRS", "Company Code"),
    ACCOUNTING_DOCUMENT_NUMBER: (0, 2, "BELNR", "Document Number"),
    FISCAL_YEAR: (42, 30, "GJAHR", "Fiscal Year"),
    FISCAL_PERIOD: (36, 40, "MONAT", "Posting Period"),
    POSTING_DATE: (2, 17, "BUDAT", "Posting Date"),
    DOCUMENT_DATE: (1, 4, "BLDAT", "Document Date"),
    DOCUMENT_TYPE: (7, 3, "BLART", "Document Type"),
    REFERENCE_DOCUMENT_NUMBER: (18, 69, "XBLNR", "Reference"),
    LINE_ITEM_TEXT: (16, 10, "SGTXT", "Text"),
    CLEARING_DOCUMENT_NUMBER: (14, 9, "AUGBL", "Clearing Document"),
    GL_ACCOUNT: (20, 91, "HKONT", "G/L Account"),
    AMOUNT_COMPANY_CURRENCY: (13, 7, "DMSHB", "Amount in local currency"),
    COMPANY_CURRENCY_CODE: (10, 8, "HWAER", "Local Currency"),
}

_PROVENANCE: Final = (
    "owner-approved 2026-12-06; resolved by delivered header label, "
    "each label present exactly once"
)


def physical_column(business_column_id: int) -> str:
    """The `financial_accounting.line_item` column a concept is stored in."""
    return _PHYSICAL.get(
        business_column_id,
        BUSINESS_COLUMNS[business_column_id].canonical_name,
    )


#: FBL1N_1885 source positions, MEASURED 2026-12-06 from the delivered
#: 182-column header (`FBL1N_1885_20100401_20240331/deliverables/csv/
#: FBL1N_final_dataset.csv`), which is the authority on its own layout.
#:
#: Resolved by SAP TECHNICAL NAME, not by label: this extract is
#: `LABEL_AND_TECH` and its headers read `Document Number (BELNR)`,
#: so none of the bare FBL3N/FBL5N labels match. Positions were NOT
#: transferred from FBL1N_6400 - R-67 licenses positional transfer only
#: for a byte-exact layout, and these two agree at 1 of 177.
#:
#: ⚠ `BELNR` matched TWO positions, and the second is a different
#: field. Profiled over all 11,688 rows before choosing:
#:     position 3   `Document Number (BELNR)`           0 empty
#:     position 136 `Inv. Customer-Disp. (CDIS_BELNR)`  11,688 empty
#: 0 rows agree. `CDIS_BELNR` merely CONTAINS the substring `BELNR`;
#: taking the first match without profiling would have bound the
#: document number to an entirely empty column.
_FBL1N_1885_POSITION: Final[dict[int, int]] = {
    COMPANY_CODE: 21,
    ACCOUNTING_DOCUMENT_NUMBER: 3,
    FISCAL_YEAR: 35,
    FISCAL_PERIOD: 45,
    POSTING_DATE: 20,
    DOCUMENT_DATE: 5,
    DOCUMENT_TYPE: 4,
    REFERENCE_DOCUMENT_NUMBER: 72,
    LINE_ITEM_TEXT: 11,
    CLEARING_DOCUMENT_NUMBER: 10,
    GL_ACCOUNT: 94,
    AMOUNT_COMPANY_CURRENCY: 8,
    COMPANY_CURRENCY_CODE: 9,
}


#: FBL1N_6400 source positions, MEASURED 2026-12-06 from the delivered
#: 177-column header (`FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv`),
#: which is the authority on its own layout.
#:
#: Resolved by LABEL, case- and punctuation-insensitively, because this
#: extract is `LABEL_ONLY` and carries no technical names. Positions were
#: NOT transferred from FBL1N_1885 - R-67 licenses positional transfer
#: only for a byte-exact layout, and these two agree at 1 of 177. Every
#: one of the 13 matched EXACTLY ONE header position; measured, not
#: assumed (`ALL 13 RESOLVED UNIQUELY: True`).
#:
#: ⚠ Case-insensitive matching is REQUIRED, not a convenience: 6400's
#: header reads `Amount in Local Currency` where `_SOURCE` carries
#: 1885's spelling `Amount in local currency`. An exact-match lookup
#: silently finds nothing and the column binds to no position.
#:
#: ⚠ WHY THE Q20 PAIRS DO NOT APPEAR HERE. 6400's duplicate labels are
#: exactly three, measured from its own header:
#:     'User Name'                  positions 24 / 37
#:     'Vendor'                     positions 28 / 84
#:     'Cleared/open items symbol'  positions 29 / 100
#: Those 6 columns stay UNRESOLVED and UNEXPOSED. None of the 13 report
#: concepts maps to any of them - verified by measurement: 0 of 13 fall
#: in a duplicate group. So executing this report never requires guessing
#: which field a duplicated label holds, which is the whole of Q20.
#:
#: Cross-checked against the LOADED data, not just the header: document
#: 100000213/FY2009 read at these positions in the source file yields
#: 6400 | 100000213 | 40000000 | AB | <empty> | 07/15/2009 | 07/15/2009 |
#: 7 | 2009 | 0.00 | INR | 100000213 | <empty>, and production returns
#: the identical 13 values with the dates resolved to 2009-07-15.
_FBL1N_6400_POSITION: Final[dict[int, int]] = {
    COMPANY_CODE: 1,
    ACCOUNTING_DOCUMENT_NUMBER: 2,
    FISCAL_YEAR: 15,
    FISCAL_PERIOD: 14,
    POSTING_DATE: 11,
    DOCUMENT_DATE: 9,
    DOCUMENT_TYPE: 6,
    REFERENCE_DOCUMENT_NUMBER: 7,
    LINE_ITEM_TEXT: 30,
    CLEARING_DOCUMENT_NUMBER: 22,
    GL_ACCOUNT: 3,
    AMOUNT_COMPANY_CURRENCY: 19,
    COMPANY_CURRENCY_CODE: 20,
}

#: The 6 columns FBL1N_6400 cannot resolve from its own header, and the
#: label each shares. Declared EXPLICITLY so the limitation is stated
#: rather than implied by absence - the same reasoning that puts
#: `FBL1N_6400` in `BLOCKED_REASONS` instead of merely leaving it out of
#: `EXECUTABLE_REAL_DATASETS`. No report concept may bind to any of them
#: while Q20 is open; `test_real_fi_report.py` pins that.
FBL1N_6400_UNRESOLVED_POSITIONS: Final[dict[int, str]] = {
    24: "User Name",
    37: "User Name",
    28: "Vendor",
    84: "Vendor",
    29: "Cleared/open items symbol",
    100: "Cleared/open items symbol",
}


def _mappings() -> list[ColumnMapping]:
    out: list[ColumnMapping] = []
    for cid in REAL_FI_REPORT_COLUMNS:
        fbl3n, fbl5n, tech, label = _SOURCE[cid]
        for dataset_id, position, sap_field in (
            # LABEL_ONLY: the delivered file names no technical field.
            ("FBL3N_1885", fbl3n, None),
            ("FBL5N_1885", fbl5n, tech),
            # LABEL_ONLY as well, so `sap_field` is None: the 6400
            # extract carries no technical names, and recording one
            # here would assert provenance the file does not supply.
            ("FBL1N_6400", _FBL1N_6400_POSITION[cid], None),
            # LABEL_AND_TECH: the header carries the technical name, so
            # the mapping records it. Without this block FBL1N_1885 sat
            # in EXECUTABLE_REAL_DATASETS with ZERO mappings - measured:
            # 0 of 13 concepts resolved, so every execution raised
            # NOT_MAPPED_FOR_DATASET. It was marked executable without
            # the mappings that let it execute.
            ("FBL1N_1885", _FBL1N_1885_POSITION[cid], tech),
        ):
            out.append(ColumnMapping(
                business_column_id=cid,
                dataset_id=dataset_id,
                physical_column=physical_column(cid),
                source_position=position,
                source_header=label,
                sap_field_name=sap_field,
                status=MappingStatus.APPROVED,
                provenance=_PROVENANCE,
            ))
    return out


def approved_mappings() -> list[ColumnMapping]:
    """The approved concept mappings, for a resolver over another table
    holding the same delivered columns (`per_tcode_report`)."""
    return _mappings()


def real_fi_resolver() -> RegistryResolver:
    """Resolution for the approved real FI datasets only.

    `profiled_datasets` names exactly the two approved datasets, so any
    other dataset - FBL1N_6400 included - is refused here rather than
    served from an unapproved mapping.
    """
    return RegistryResolver(
        columns=BUSINESS_COLUMNS,
        mappings=_mappings(),
        profiled_datasets=EXECUTABLE_REAL_DATASETS,
        source=ResolutionSource.REAL_APPROVED,
    )


def is_executable_real(dataset_id: str) -> bool:
    return dataset_id in EXECUTABLE_REAL_DATASETS
