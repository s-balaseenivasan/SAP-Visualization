"""KSB1 (cost centre actual line items) - the controlling source spec, every value measured.

WHAT IS LOADED, AND WHY FROM `Data/KSB1/`
-----------------------------------------
KSB1 arrives as four ORIGINAL layouts (1885: 132 and 130 columns, comma, label-only; 6400: 139
columns, semicolon, label-and-tech, in two different column orders). `Data/KSB1/` is a processed
package that unifies them into one 149-column layout. It is loaded instead of the originals
because it was VERIFIED CELL-EXACT against them on 2026-12-07 - not on the package's word:

    rows                 47,084,405 original = 47,084,405 processed (179 -> 178 files)
    cells compared       6,544,430,638, every row, every column
    differences          13 cells in 3 rows - the declared, COEP-sourced repair (doc 139658872)
    vs SAP workbooks     rows equal in all 177 months (6400) and both runs (1885);
                         WKGBTR equal TO THE CENT in all 177 months

Evidence: `docs/reports/ksb1-processed-package-verification-2026-12-07.md`; re-runnable with
`scripts/ksb1_verify_cells.py` + `scripts/ksb1_verify_aggregate.py`. ⚠ Who produced the package
is NOT established; its README was wrong in three places (1885 fiscal variant, cross-currency
subtotals, a DDL with no RLS). Its SQL scripts are never run - this module and
the per-T-Code importer are the only load path (the old `controlling_import.py` was archived 2026-12-09).

OWNER DECISIONS, 2026-12-07
---------------------------
1. The package's English names are APPROVED, except CO `REFBN` (the ORIGINATING FI/MM document)
   is stored as `originating_document_number`: the registry's `reference_document_number`
   (concept 1022) is FI `XBLNR`, an external reference - a different meaning under one name.
2. The 3 tab-overflow rows load REPAIRED, keeping `row_repair_reason`; SAP `COEP` holds
   `MEINB='ST'` and `MBGBTR=1.000` for all three, so the repair is sourced, not inferred.
3. Load into `historical_data` on C:.

EXPECTED TOTALS ARE MEASURED FROM THE ORIGINAL EXTRACTS, NOT FROM THE FILES BEING LOADED
--------------------------------------------------------------------------------------
A figure derived from the file about to be loaded would compare that file against itself. These
come from `scripts/ksb1_verify_cells.py` reading `Data/KSB1_1885` and `Data/KSB1_6400` directly
(Decimal, never float), and `WKGBTR` additionally equals SAP's own `KSB1_6400_Validation.xlsx`
month by month. The controlling-area currency is EUR by SAP table `TKA01` (area 1000).
Keyed by the Q19 REPORTING code: `RMB` 38,044,915.70 + `CNY` -7,462,964.30 = `CNY` 30,581,951.40.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

#: Rows carry the PROPOSED version; publication compares it with the APPROVED one. Separate
#: values so that importing can never, by itself, satisfy the approval gate.
PROPOSED_CONTROLLING_MAPPING_VERSION: Final = "ksb1-proposed-v1"

#: Owner approval, 2026-12-07, of the NAMING (Q17) with the `REFBN` rename. ⚠ NOT a claim
#: that every field's business meaning is settled: columns empty in every row have an
#: unmeasured value domain, and `line_item_number` is the line of a CO document (BUZEI in
#: COEP), which sits beside `controlling_document_number`, never `accounting_document_number`.
APPROVED_CONTROLLING_MAPPING_VERSION: Final[str | None] = "ksb1-owner-approved-v1"

#: Owner approval of the column mapping, 2026-12-07 (see module docstring). An empty or
#: non-member allow-list fails closed in the importer.
EXECUTABLE_CONTROLLING_DATASETS: Final = frozenset({"KSB1_1885", "KSB1_6400"})

TARGET_SCHEMA: Final = "controlling"
TARGET_TABLE: Final = "ksb1"

#: Processed header cell -> fact-table column. Literal, never derived from the package's
#: metadata at run time: a mapping file that changes under us must not change what is loaded.
#: The 139 business columns keep the approved names; the package's derived and provenance
#: columns get names that say what they hold.
COLUMN_MAP: Final[dict[str, str]] = {
    'fiscal_year': 'fiscal_year',  # GJAHR
    'from_period': 'from_period',  # PERAB
    'posting_date': 'posting_date',  # BUDAT
    'company_code': 'company_code',  # BUKRS
    'cost_center': 'cost_center',  # KOSTL
    'cost_element_code': 'cost_element_code',  # KSTAR
    'cost_element_description': 'cost_element_description',  # CEL_LTXT
    'cost_element_short_name': 'cost_element_short_name',  # CEL_KTXT
    'amount_transaction_currency': 'amount_transaction_currency',  # WTGBTR
    'transaction_currency_code': 'transaction_currency_code',  # TWAER
    'document_date': 'document_date',  # BLDAT
    'line_item_text': 'line_item_text',  # SGTXT
    'partner_object_name': 'partner_object_name',  # POB_TXT
    'partner_object_id': 'partner_object_id',  # POBID
    'cost_object_id': 'cost_object_id',  # OBJID
    'cost_object_name': 'cost_object_name',  # OBJ_TXT
    'amount_object_currency': 'amount_object_currency',  # WOGBTR
    'object_currency_code': 'object_currency_code',  # OWAER
    'line_item_number': 'line_item_number',  # BUZEI
    'controlling_document_number': 'controlling_document_number',  # BELNR
    'to_period': 'to_period',  # PERBI
    'operating_version_posting_row': 'operating_version_posting_row',  # BW_REFBZ
    'partner_functional_area': 'partner_functional_area',  # PFKBER
    'partner_object_type_code': 'partner_object_type_code',  # POBART
    'cost_object_type_code': 'cost_object_type_code',  # OBART
    'cost_object_type_name': 'cost_object_type_name',  # OBJART_TXT
    'partner_object_class': 'partner_object_class',  # PSCOPE
    'partner_object_type_name': 'partner_object_type_name',  # POBART_TXT
    'entry_date': 'entry_date',  # CPUDT
    'value_date': 'value_date',  # WSDAT
    'sap_created_timestamp': 'sap_created_timestamp',  # TIMESTMP
    'entry_time': 'entry_time',  # CPUTM
    'debit_credit_indicator': 'debit_credit_indicator',  # BEKNZ
    'ledger_code': 'ledger_code',  # LEDNR
    'plant_code': 'plant_code',  # WERKS
    'controlling_area_currency_code': 'controlling_area_currency_code',  # KWAER
    'business_transaction_code': 'business_transaction_code',  # VRGNG
    'amount_report_currency': 'amount_report_currency',  # WRGBTR
    'reference_transaction_code': 'reference_transaction_code',  # AWTYP
    'report_currency_code': 'report_currency_code',  # RWAER
    'partner_order_number': 'partner_order_number',  # PRTAU
    'document_header_text': 'document_header_text',  # BLTXT
    'fiscal_period': 'fiscal_period',  # PERIO
    'material_code': 'material_code',  # MATNR
    'partner_company_code': 'partner_company_code',  # PBUKRS
    'material_description': 'material_description',  # MAT_TXT
    'exchange_rate_type': 'exchange_rate_type',  # KURST
    'offsetting_account_code': 'offsetting_account_code',  # GKONT
    'value_type_code': 'value_type_code',  # WRTTP
    'offsetting_account_long_name': 'offsetting_account_long_name',  # GKONT_LTXT
    'reference_document_type': 'reference_document_type',  # REFBT
    'created_by_username': 'created_by_username',  # USNAM
    'fixed_amount_controlling_area_currency': 'fixed_amount_controlling_area_currency',  # WKFBTR
    'purchasing_document_number': 'purchasing_document_number',  # EBELN
    'fixed_amount_report_currency': 'fixed_amount_report_currency',  # WRFBTR
    'reference_document_number': 'originating_document_number',  # REFBN
    'amount_controlling_area_currency': 'amount_controlling_area_currency',  # WKGBTR
    'functional_area': 'functional_area',  # FKBER
    'fixed_amount_object_currency': 'fixed_amount_object_currency',  # WOFBTR
    'fixed_amount_transaction_currency': 'fixed_amount_transaction_currency',  # WTFBTR
    'variable_amount_controlling_area_currency': 'variable_amount_controlling_area_currency',  # WKVBTR
    'variable_amount_report_currency': 'variable_amount_report_currency',  # WRVBTR
    'variable_amount_object_currency': 'variable_amount_object_currency',  # WOVBTR
    'variable_amount_transaction_currency': 'variable_amount_transaction_currency',  # WTVBTR
    'version_code': 'version_code',  # VERSN
    'reversal_document_indicator': 'reversal_document_indicator',  # STFLG
    'reference_company_code': 'reference_company_code',  # REFBK
    'reversed_indicator': 'reversed_indicator',  # STOKZ
    'reference_fiscal_year': 'reference_fiscal_year',  # REFGJ
    'document_type_code': 'document_type_code',  # BLART
    'original_business_transaction_code': 'original_business_transaction_code',  # ORGVG
    'reference_org_unit': 'reference_org_unit',  # AWORG
    'reference_posting_row': 'reference_posting_row',  # REFBZ
    'debit_type_code': 'debit_type_code',  # BELTP
    'fi_posting_item_number': 'fi_posting_item_number',  # REFBZ_FI
    'reversal_reference_number': 'reversal_reference_number',  # AWREF_REV
    'offsetting_account_type_code': 'offsetting_account_type_code',  # GKOAR
    'reversal_organization': 'reversal_organization',  # AWORG_REV
    'offsetting_account_short_name': 'offsetting_account_short_name',  # GKONT_KTXT
    'purchasing_document_item': 'purchasing_document_item',  # EBELP
    'purchase_order_text': 'purchase_order_text',  # EBTXT
    'posted_unit_of_measure': 'posted_unit_of_measure',  # MEINB
    'posted_total_quantity': 'posted_total_quantity',  # MBGBTR
    'logical_system': 'logical_system',  # LOGSYSTEM
    'source_logical_system': 'source_logical_system',  # AWSYS
    'business_area': 'business_area',  # GSBER
    'trading_partner_business_area': 'trading_partner_business_area',  # PARGB
    'source_object_id': 'source_object_id',  # UOBID
    'source_object_name': 'source_object_name',  # UOB_TXT
    'source_object_type_code': 'source_object_type_code',  # UOBART
    'source_object_type_name': 'source_object_type_name',  # UOBART_TXT
    'personnel_number': 'personnel_number',  # PERNR
    'partner_cost_center': 'partner_cost_center',  # PRTKO
    'trading_partner_code': 'trading_partner_code',  # VBUND
    'total_quantity': 'total_quantity',  # MEGBTR
    'unit_of_measure': 'unit_of_measure',  # MEINH
    'reposting_partner_object_id': 'reposting_partner_object_id',  # POBID_UMB
    'reposting_partner_object_name': 'reposting_partner_object_name',  # POB_UMB_TXT
    'reposting_partner_object_type_code': 'reposting_partner_object_type_code',  # POBART_UMB
    'reposting_partner_object_type_name': 'reposting_partner_object_type_name',  # POBART_TXT_UMB
    'activity_type_code': 'activity_type_code',  # LSTAR
    'auxiliary_account_assignment_1': 'auxiliary_account_assignment_1',  # OBJNR_N1
    'price_variance_controlling_area_currency': 'price_variance_controlling_area_currency',  # PAGBTR
    'fixed_price_variance_controlling_area_currency': 'fixed_price_variance_controlling_area_currency',  # PAFBTR
    'controlling_area_code': 'controlling_area_code',  # KOKRS
    'fixed_quantity': 'fixed_quantity',  # MEFBTR
    'posted_fixed_quantity': 'posted_fixed_quantity',  # MBFBTR
    'object_number': 'object_number',  # OBJNR
    'origin_group_subnumber': 'origin_group_subnumber',  # HRKFT
    'partner_object_key': 'partner_object_key',  # PAROB
    'partner_object_key_1': 'partner_object_key_1',  # PAROB1
    'source_object_key': 'source_object_key',  # USPOB
    'quantity_consumption_indicator': 'quantity_consumption_indicator',  # MVFLG
    'controlling_line_reference_number': 'controlling_line_reference_number',  # ZLENR
    'purchase_order_category': 'purchase_order_category',  # RBEST
    'account_assignment_sequence_number': 'account_assignment_sequence_number',  # ZEKKN
    'completion_indicator': 'completion_indicator',  # ERLKZ
    'amount_class': 'amount_class',  # BTRKL
    'auxiliary_account_assignment_2': 'auxiliary_account_assignment_2',  # OBJNR_N2
    'auxiliary_account_assignment_3': 'auxiliary_account_assignment_3',  # OBJNR_N3
    'profitability_segment_number': 'profitability_segment_number',  # PAOBJNR
    'object_class': 'object_class',  # SCOPE
    'object_logical_system': 'object_logical_system',  # LOGSYSO
    'partner_cost_element_code': 'partner_cost_element_code',  # PKSTAR
    'partner_logical_system': 'partner_logical_system',  # LOGSYSP
    'settlement_reference_date': 'settlement_reference_date',  # DABRZ
    'valuation_strategy': 'valuation_strategy',  # BWSTRAT
    'origin_object_number': 'origin_object_number',  # OBJNR_HK
    'notification_number': 'notification_number',  # QMNUM
    'fund_code': 'fund_code',  # GEBER
    'partner_fund_code': 'partner_fund_code',  # PGEBER
    'grant_number': 'grant_number',  # GRANT_NBR
    'partner_grant_number': 'partner_grant_number',  # PGRANT_NBR
    'segment_code': 'segment_code',  # SEGMENT
    'partner_segment_code': 'partner_segment_code',  # PSEGMENT
    'budget_period': 'budget_period',  # BUDGET_PD
    'partner_budget_period': 'partner_budget_period',  # PBUDGET_PD
    'production_month_code': 'production_month_code',  # PRODPER
    'work_type_code': 'work_type_code',  # TIP_TRAB
    'source_transaction_currency_code': 'source_transaction_currency_code',  # -
    'document_date_dq_flag': 'document_date_quarantine_reason',  # -
    'document_date_raw': 'document_date_source_value',  # -
    'row_repair_dq_flag': 'row_repair_reason',  # -
    'source_system': 'extraction_system',  # -
    't_code': 't_code',  # -
    'dataset_id': 'dataset_id',  # -
    'extraction_run_id': 'extraction_run_id',  # -
    'source_file': 'original_source_file',  # -
    'source_row_no': 'original_source_row_number',  # -
}

#: Columns the package derived, which are NOT SAP fields. Stored, never presented as source data.
DERIVED_COLUMNS: Final = frozenset({
    "source_transaction_currency_code", "document_date_quarantine_reason",
    "document_date_source_value", "row_repair_reason", "extraction_system", "t_code",
    "dataset_id", "extraction_run_id", "original_source_file", "original_source_row_number",
})

#: Expected header of every processed file, in order. The delivered header is the authority on
#: its own layout; a file whose header differs is refused, never re-mapped by position.
EXPECTED_HEADER: Final = tuple(COLUMN_MAP)


@dataclass(frozen=True)
class ControllingDataset:
    """One company's KSB1 extract and everything measured about it."""

    dataset_id: str
    company_code: str
    title: str
    #: Paths relative to `Data/KSB1/data`, in LOAD ORDER. The order is part of the checkpoint:
    #: a resume counts logical records across files in exactly this sequence.
    files: tuple[str, ...]
    measured_rows: int
    #: amount column -> (currency column, {reporting code: total}).
    expected_amounts: dict[str, tuple[str, dict[str, Decimal]]] = field(default_factory=dict)
    t_code: str = "KSB1"
    source_system: str = "SAP-ECC"
    module: str = "CO"
    extraction_run: str = "KSB1"
    target_schema: str = TARGET_SCHEMA
    target_table: str = TARGET_TABLE
    # ---- Fields below default to KSB1's values, so KSB1 loads exactly as before. CJI3 sets them.
    #: Directory under `Data/` holding the processed package (`<package>/data/...`).
    package: str = "KSB1"
    #: Delivered header, in order; a file whose header differs is refused (R-67).
    header: tuple[str, ...] = EXPECTED_HEADER
    #: Header cell -> table column. `None` = checked by the chain, never stored (the chain
    #: computes that value itself, e.g. a quarantine flag).
    column_map: Mapping[str, str | None] = field(default_factory=lambda: COLUMN_MAP)
    #: The column whose value must equal `company_code` on every row. KSB1: the row's own
    #: company. CJI3: the PROJECT's company (`selection_company_code`), because a 6400 project
    #: list legitimately carries T834 and 1885 line items (owner decision Q3, migration 0059).
    scope_company_column: str = "company_code"
    proposed_mapping_version: str = PROPOSED_CONTROLLING_MAPPING_VERSION
    approved_mapping_version: str | None = APPROVED_CONTROLLING_MAPPING_VERSION
    #: Optional repair overlay (CJI3 TAB shift, holds item CJI3-5): a CSV under the repository,
    #: pinned by sha256 so the load cannot silently pick up a different repair.
    repair_overlay: str | None = None
    repair_overlay_sha256: str | None = None


def _months(first: tuple[int, int], last: tuple[int, int]) -> tuple[str, ...]:
    y, m = first
    out = []
    while (y, m) <= last:
        out.append(f"6400/ksb1_6400_{y:04d}-{m:02d}.csv")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return tuple(out)


KSB1_1885: Final = ControllingDataset(
    dataset_id="KSB1_1885",
    company_code="1885",
    title="Cost Centers: Actual Line Items (KSB1) - company 1885",
    files=("1885/ksb1_1885_2009-07_to_2024-03.csv",),
    measured_rows=37_535,
    expected_amounts={
        "amount_controlling_area_currency": (
            "controlling_area_currency_code", {"EUR": Decimal("1445867.59")}),
        "amount_object_currency": (
            "object_currency_code", {"LKR": Decimal("454761076.42")}),
        "amount_transaction_currency": ("transaction_currency_code", {
            "EUR": Decimal("168051.42"),
            "INR": Decimal("-6964230.46"),
            "LKR": Decimal("576188922.49"),
            "USD": Decimal("-2147983.87"),
        }),
    },
)

KSB1_6400: Final = ControllingDataset(
    dataset_id="KSB1_6400",
    company_code="6400",
    title="Cost Centers: Actual Line Items (KSB1) - company 6400",
    files=_months((2009, 7), (2024, 3)),
    measured_rows=47_046_870,
    expected_amounts={
        "amount_controlling_area_currency": (
            "controlling_area_currency_code", {"EUR": Decimal("1518983805.55")}),
        "amount_object_currency": (
            "object_currency_code", {"INR": Decimal("133747461136.80")}),
        "amount_transaction_currency": ("transaction_currency_code", {
            "AED": Decimal("3937.80"),
            "BRL": Decimal("137156.42"),
            "CHF": Decimal("8.00"),
            "CNY": Decimal("30581951.40"),
            "DKK": Decimal("80421.38"),
            "EUR": Decimal("64628724.05"),
            "GBP": Decimal("194585.72"),
            "HKD": Decimal("47.00"),
            "INR": Decimal("122059980458.80"),
            "JPY": Decimal("-175535632.00"),
            "LKR": Decimal("48478733.04"),
            "MVR": Decimal("8562.70"),
            "MXN": Decimal("0.00"),
            "SGD": Decimal("155260.20"),
            "USD": Decimal("22879215.10"),
        }),
    },
)

CONTROLLING_DATASETS: Final = {d.dataset_id: d for d in (KSB1_1885, KSB1_6400)}
