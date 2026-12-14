"""Global Business Column Registry - the seed concept layer (A4).

This module is the **single naming authority** for the whole application
(owner instruction 2026-12-05 section 8): backend, API contract, frontend,
filters, reports and exports all resolve names from here. There is no
second field dictionary.

What this module is
-------------------
The **concept** layer: stable `business_column_id` values and their
approved English names. A concept is dataset-independent - `fiscal_year`
is one concept whether a source calls it `GJAHR` or `RYEAR`.

What this module is NOT
-----------------------
It is **not** a source mapping. Binding a concept to a physical column of a
real dataset requires approved, layout-verified evidence, and none has been
authorised yet. `SYNTHETIC_MAPPINGS` below binds concepts to the synthetic
development fixtures only; `ResolutionSource.SYNTHETIC_FIXTURE` records
that on every resolution.

Why stable integer ids
----------------------
Q26, approved: `tcode_selection_config` references **ids**, never copies of
names, so renaming a concept cannot orphan a selection configuration. The
approved registry schema uses UUID primary keys
(`docs/architecture/global-business-column-registry.md` section 5); these
integers are the in-process seed identity for the same purpose, and the
mapping between them is recorded when the registry tables are created.

Naming provenance
-----------------
Every name here either (a) is owner-prescribed under Q17, (b) appears in
the batch-1 proposal table, or (c) is recorded below with its evidence.
All pass `validate_canonical_name`, `validate_name_against_sap_field` and
`validate_semantic_explicitness`; `test_registry_seed.py` executes those
validators over every row, so an unvetted name cannot be added silently.
"""
from __future__ import annotations

from typing import Final

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)

# --- Concept ids -------------------------------------------------------
# Stable. Never reuse an id; never renumber. A gap means a concept was
# withdrawn, which is information worth keeping.

COMPANY_CODE: Final = 1001
POSTING_DATE: Final = 1002
DOCUMENT_DATE: Final = 1003
FISCAL_YEAR: Final = 1004
FISCAL_PERIOD: Final = 1005
#: FI accounting document (`BELNR`). NOT the same concept as the EC-PCA
#: document below: measured, KE5Z's own column map labels `DOCNR`
#: 'Document Number' too, and a single `document_number` would imply the
#: two are joinable when they are different document universes and number
#: ranges (column-matching-engine-plan.md 2.1).
ACCOUNTING_DOCUMENT_NUMBER: Final = 1006
LINE_ITEM_NUMBER: Final = 1007
DOCUMENT_TYPE: Final = 1008
AMOUNT_COMPANY_CURRENCY: Final = 1009
COMPANY_CURRENCY_CODE: Final = 1010
AMOUNT_TRANSACTION_CURRENCY: Final = 1011
TRANSACTION_CURRENCY_CODE: Final = 1012
GL_ACCOUNT: Final = 1013
CLEARING_STATUS: Final = 1014
CLEARING_DOCUMENT_NUMBER: Final = 1015
CLEARING_DATE: Final = 1016
ASSIGNMENT_REFERENCE: Final = 1017
LINE_ITEM_TEXT: Final = 1018
#: EC-PCA document (`DOCNR`), e.g. KE5Z. Distinct from the FI document.
PROFIT_CENTER_DOCUMENT_NUMBER: Final = 1021
#: `BEDAT`. Q27: the NAME is owner-approved; the ME2N_6400 SOURCE mapping
#: is now POSITION_VERIFIED (83/83) at position 30, but the business
#: semantics stay PENDING - see EXPECTED_SAP_FIELDS note.
PURCHASE_ORDER_DATE: Final = 1019
# Withheld pending the Extraction Team (Q20): vendor identity. The concept
# `vendor_code` is owner-approved, but no FBL1N source mapping may bind to
# it while LIFNR/U_LIFNR are unresolved, so FBL1N exposes no vendor column.
VENDOR_CODE: Final = 1020
#: `XBLNR`, the reference document number an FI document carries - an
#: external invoice or delivery reference. NOT `ZUONR` (assignment, 1017):
#: they are different SAP fields with different contents, so the two must
#: never share a concept. Name from `docs/database/data_dictionary.md`.
REFERENCE_DOCUMENT_NUMBER: Final = 1022

#: Concepts that exist but must not be served for FBL1N_6400. Kept as data
#: rather than as an `if` in a handler, so every consumer refuses alike.
BLOCKED_FOR_FBL1N_6400: Final = frozenset({VENDOR_CODE})


BUSINESS_COLUMNS: Final[dict[int, BusinessColumn]] = {
    c.business_column_id: c
    for c in (
        BusinessColumn(
            COMPANY_CODE, "company_code", "Company Code", "text",
            is_identifier=True,
        ),
        BusinessColumn(POSTING_DATE, "posting_date", "Posting Date", "date"),
        BusinessColumn(DOCUMENT_DATE, "document_date", "Document Date", "date"),
        BusinessColumn(FISCAL_YEAR, "fiscal_year", "Fiscal Year", "integer"),
        BusinessColumn(FISCAL_PERIOD, "fiscal_period", "Fiscal Period", "integer"),
        BusinessColumn(
            ACCOUNTING_DOCUMENT_NUMBER, "accounting_document_number",
            "Accounting Document", "text", is_identifier=True,
        ),
        BusinessColumn(
            PROFIT_CENTER_DOCUMENT_NUMBER, "profit_center_document_number",
            "Profit Center Document", "text", is_identifier=True,
        ),
        BusinessColumn(
            LINE_ITEM_NUMBER, "line_item_number", "Line Item", "integer",
            is_identifier=True,
        ),
        BusinessColumn(DOCUMENT_TYPE, "document_type", "Document Type", "text"),
        BusinessColumn(
            AMOUNT_COMPANY_CURRENCY, "amount_company_currency",
            "Amount in Company Currency", "numeric(23,2)",
            currency_basis_column="company_currency_code",
        ),
        BusinessColumn(
            COMPANY_CURRENCY_CODE, "company_currency_code",
            "Company Currency", "text",
        ),
        BusinessColumn(
            AMOUNT_TRANSACTION_CURRENCY, "amount_transaction_currency",
            "Amount in Transaction Currency", "numeric(23,2)",
            currency_basis_column="transaction_currency_code",
        ),
        BusinessColumn(
            TRANSACTION_CURRENCY_CODE, "transaction_currency_code",
            "Transaction Currency", "text",
        ),
        BusinessColumn(GL_ACCOUNT, "gl_account_code", "G/L Account", "text"),
        BusinessColumn(CLEARING_STATUS, "clearing_status", "Clearing Status", "text"),
        BusinessColumn(
            CLEARING_DOCUMENT_NUMBER, "clearing_document_number",
            "Clearing Document", "text", is_identifier=True,
        ),
        BusinessColumn(CLEARING_DATE, "clearing_date", "Clearing Date", "date"),
        BusinessColumn(
            ASSIGNMENT_REFERENCE, "assignment_reference", "Assignment", "text",
        ),
        BusinessColumn(LINE_ITEM_TEXT, "line_item_text", "Text", "text"),
        BusinessColumn(
            REFERENCE_DOCUMENT_NUMBER, "reference_document_number",
            "Reference", "text",
        ),
        BusinessColumn(
            PURCHASE_ORDER_DATE, "purchase_order_date",
            "Purchase Order Date", "date",
        ),
        BusinessColumn(
            VENDOR_CODE, "vendor_code", "Vendor", "text", is_identifier=True,
        ),
    )
}

#: Semantic domain per concept, for `validate_semantic_explicitness`.
#: Kept beside the concepts so a new row cannot skip validation.
SEMANTIC_DOMAIN: Final[dict[int, str]] = {
    COMPANY_CODE: "identifier",
    POSTING_DATE: "business_date",
    DOCUMENT_DATE: "business_date",
    CLEARING_DATE: "business_date",
    PURCHASE_ORDER_DATE: "business_date",
    FISCAL_YEAR: "integer_code",
    FISCAL_PERIOD: "integer_code",
    ACCOUNTING_DOCUMENT_NUMBER: "identifier",
    PROFIT_CENTER_DOCUMENT_NUMBER: "identifier",
    LINE_ITEM_NUMBER: "identifier",
    CLEARING_DOCUMENT_NUMBER: "identifier",
    VENDOR_CODE: "identifier",
    DOCUMENT_TYPE: "code",
    CLEARING_STATUS: "code",
    GL_ACCOUNT: "identifier",
    ASSIGNMENT_REFERENCE: "text",
    REFERENCE_DOCUMENT_NUMBER: "text",
    LINE_ITEM_TEXT: "text",
    AMOUNT_COMPANY_CURRENCY: "amount",
    AMOUNT_TRANSACTION_CURRENCY: "amount",
    COMPANY_CURRENCY_CODE: "currency_code",
    TRANSACTION_CURRENCY_CODE: "currency_code",
}

#: SAP source fields each concept is *expected* to derive from, for
#: `validate_name_against_sap_field` and for provenance display. This is
#: evidence about naming, NOT an approved source mapping - see the module
#: docstring.
EXPECTED_SAP_FIELDS: Final[dict[int, tuple[str, ...]]] = {
    COMPANY_CODE: ("BUKRS", "RBUKRS"),
    POSTING_DATE: ("BUDAT",),
    DOCUMENT_DATE: ("BLDAT",),
    FISCAL_YEAR: ("GJAHR", "RYEAR"),
    FISCAL_PERIOD: ("MONAT", "POPER", "PERIO"),
    ACCOUNTING_DOCUMENT_NUMBER: ("BELNR",),
    PROFIT_CENTER_DOCUMENT_NUMBER: ("DOCNR",),
    LINE_ITEM_NUMBER: ("BUZEI",),
    DOCUMENT_TYPE: ("BLART",),
    AMOUNT_COMPANY_CURRENCY: ("DMSHB",),
    COMPANY_CURRENCY_CODE: ("HWAER",),
    AMOUNT_TRANSACTION_CURRENCY: ("WRSHB",),
    TRANSACTION_CURRENCY_CODE: ("WAERS",),
    GL_ACCOUNT: ("HKONT",),
    CLEARING_STATUS: ("SYM_AUGP",),
    CLEARING_DOCUMENT_NUMBER: ("AUGBL",),
    CLEARING_DATE: ("AUGDT",),
    ASSIGNMENT_REFERENCE: ("ZUONR",),
    REFERENCE_DOCUMENT_NUMBER: ("XBLNR",),
    LINE_ITEM_TEXT: ("SGTXT",),
    # Q27 - naming APPROVED (`purchase_order_date`); SOURCE MAPPING and
    # BUSINESS SEMANTICS still PENDING. Measured 2026-12-05 on the
    # delivered ME2N_6400 CSV (83 columns, LABEL_ONLY):
    #   * `Columns.xlsx` is POSITION_VERIFIED, 83/83 agreeing, so
    #     positional resolution IS licensed here (unlike FBL1N_6400).
    #   * The label 'Document Date' appears TWICE: position 9 -> BLDAT,
    #     position 30 -> BEDAT. ME2N has 14 duplicate-label groups.
    #   * Over all 1,198,981 rows BLDAT and BEDAT are populated in every
    #     row and EQUAL in every row - 0 differences.
    # Complete value equality does NOT prove semantic equivalence (the
    # same rule that keeps LIFNR/U_LIFNR pending). In SAP these are
    # distinct fields; they coincide here. So `purchase_order_date` must
    # NOT be bound to a real ME2N column, nor merged with
    # `document_date`, until the semantics are confirmed.
    PURCHASE_ORDER_DATE: ("BEDAT",),
    VENDOR_CODE: ("LIFNR",),
}


# --- Synthetic development mappings -----------------------------------
# Concept -> physical column, for the SYNTHETIC fixture tables only.
#
# These are NOT approved real source mappings. Real mappings need
# layout-verified evidence and owner approval; none is authorised yet
# (owner instruction section 13). The physical names here are the English
# business names themselves, because the synthetic development tables are
# created with English column names - which is the A4 requirement that a
# business fact table must not carry SAP technical names.
#
# `vendor_code` is deliberately ABSENT for FBL1N_6400: Q20 leaves
# LIFNR/U_LIFNR unresolved, so the pilot exposes no vendor column.

#: The synthetic FBL1N@6400 development table.
SYNTHETIC_FBL1N_TABLE: Final = "fbl1n_line_item_synthetic"

#: Concepts the synthetic FBL1N slice carries, in report display order.
FBL1N_SYNTHETIC_COLUMNS: Final[tuple[int, ...]] = (
    COMPANY_CODE,
    ACCOUNTING_DOCUMENT_NUMBER,
    LINE_ITEM_NUMBER,
    FISCAL_YEAR,
    FISCAL_PERIOD,
    POSTING_DATE,
    DOCUMENT_DATE,
    DOCUMENT_TYPE,
    GL_ACCOUNT,
    ASSIGNMENT_REFERENCE,
    LINE_ITEM_TEXT,
    AMOUNT_COMPANY_CURRENCY,
    COMPANY_CURRENCY_CODE,
    AMOUNT_TRANSACTION_CURRENCY,
    TRANSACTION_CURRENCY_CODE,
    CLEARING_STATUS,
    CLEARING_DOCUMENT_NUMBER,
    CLEARING_DATE,
)

#: Identity of one synthetic FBL1N line item, for keyset pagination.
FBL1N_KEY_COLUMNS: Final[tuple[int, ...]] = (
    COMPANY_CODE, ACCOUNTING_DOCUMENT_NUMBER, FISCAL_YEAR, LINE_ITEM_NUMBER,
)


def _synthetic_mapping(cid: int, dataset_id: str, position: int) -> ColumnMapping:
    col = BUSINESS_COLUMNS[cid]
    return ColumnMapping(
        business_column_id=cid,
        dataset_id=dataset_id,
        physical_column=col.canonical_name,
        source_position=position,
        source_header=col.display_label,
        sap_field_name=(EXPECTED_SAP_FIELDS.get(cid) or (None,))[0],
        status=MappingStatus.APPROVED,
        provenance="synthetic_development_fixture",
    )


SYNTHETIC_DATASET_ID: Final = "FBL1N_6400_SYNTHETIC"

SYNTHETIC_MAPPINGS: Final[list[ColumnMapping]] = [
    _synthetic_mapping(cid, SYNTHETIC_DATASET_ID, i)
    for i, cid in enumerate(FBL1N_SYNTHETIC_COLUMNS, start=1)
]


def synthetic_resolver() -> RegistryResolver:
    """The resolver used for all development and test resolution.

    Returns a resolver whose `source` is `SYNTHETIC_FIXTURE`, so any output
    built through it is self-identifying as synthetic. There is deliberately
    no `real_resolver()` yet: constructing one requires approved mappings.
    """
    return RegistryResolver(
        columns=BUSINESS_COLUMNS,
        mappings=SYNTHETIC_MAPPINGS,
        profiled_datasets=frozenset({SYNTHETIC_DATASET_ID}),
        source=ResolutionSource.SYNTHETIC_FIXTURE,
    )
