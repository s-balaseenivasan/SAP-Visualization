"""CJI3 (project actual cost line items) - the controlling source spec for both companies.

OWNER DECISIONS, 2026-12-08
---------------------------
* CJI3-3 ("all a prove"): CJI3 (RKPEP003) and KSB1 (RKAEP000) are both CO line-item lists over
  COEP, so CJI3 reuses KSB1's approved English names AND table
  (`controlling.cost_center_line_item`). Migration 0056 added the 8 project fields KSB1 lacks.
* Q3 ("all a prove", split into its own revision 0059 by "keep 0056, split Q3"): a CJI3 row is
  visible to the company of the PROJECT it was selected by (`selection_company_code`), so the
  chain's per-row scope check is on that column, not on the row's own `company_code`.
* CJI3-5 remedy (a) ("CJI3 option a", then "continue CJI3 rebuild and load"): the TAB-shifted
  CJI3_6400 rows are rebuilt from SAP's RAW list halves, layout by layout, and loaded through a
  pinned repair overlay (`repair_overlay`). See `scripts/cji3_raw_rebuild.py` and
  `docs/reports/cji3-tab-shift-repair-2026-12-08.md`.

WHAT IS LOADED
--------------
`Data/CJI3/` is the cleared source for `project_system.cji3`. Its 2026-12-09 repair
already incorporates the raw-list overlay and date review. Earlier overlay figures
below describe the rehearsal against the original deliverable.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Final

from app.datasets.controlling_sources import ControllingDataset

#: Rows carry the PROPOSED version; publication compares it with the APPROVED one.
PROPOSED_CJI3_MAPPING_VERSION: Final = "cji3-proposed-v1"
#: Owner approval, 2026-12-08, of CJI3-3 (reuse KSB1's approved names). Not a claim that every
#: field's business meaning is settled.
APPROVED_CJI3_MAPPING_VERSION: Final[str | None] = "cji3-owner-approved-v1"
TARGET_SCHEMA: Final = "project_system"
TARGET_TABLE: Final = "cji3"

#: Owner instruction 2026-12-08 "continue CJI3 rebuild and load". An empty or non-member
#: allow-list fails closed in the importer.
EXECUTABLE_CJI3_DATASETS: Final = frozenset({"CJI3_1885", "CJI3_6400"})

#: The package's 123-column header, in order (identical for both companies, measured).
CJI3_HEADER: Final = (
    "document_date", "cost_object_type_code", "cost_object_id", "cost_element_code",
    "amount_controlling_area_currency", "controlling_area_currency_code",
    "amount_transaction_currency", "transaction_currency_code", "controlling_document_number",
    "line_item_number", "reference_transaction_code", "source_logical_system", "fiscal_year",
    "partner_object_type_code", "partner_object_id", "version_code",
    "business_transaction_code", "sap_created_timestamp", "from_period", "to_period",
    "posting_date", "entry_date", "created_by_username", "document_header_text",
    "reversal_document_indicator", "reversed_indicator", "reference_document_type",
    "originating_document_number", "reference_company_code", "reference_fiscal_year",
    "document_type_code", "original_business_transaction_code", "value_date",
    "exchange_rate_type", "reference_org_unit", "logical_system", "entry_time",
    "reversal_reference_number", "reversal_organization", "value_type_code",
    "debit_credit_indicator", "fiscal_period", "line_item_text", "reference_posting_row",
    "purchasing_document_number", "purchasing_document_item", "purchase_order_text",
    "debit_type_code", "ledger_code", "business_area", "trading_partner_code",
    "trading_partner_business_area", "company_code", "functional_area",
    "partner_company_code", "partner_functional_area", "operating_version_posting_row",
    "partner_object_class", "cost_object_name", "cost_object_type_name", "order_number",
    "wbs_element_code", "fi_posting_item_number", "project_definition_code",
    "reposting_partner_object_id", "reposting_partner_object_name",
    "reposting_partner_object_type_code", "reposting_partner_object_type_name",
    "partner_object_name", "partner_object_type_name", "partner_cost_center",
    "partner_wbs_element_code", "partner_activity_type_code", "source_object_id",
    "source_object_type_code", "source_object_type_name", "auxiliary_account_assignment_1",
    "cost_element_short_name", "cost_element_description", "offsetting_account_code",
    "offsetting_account_type_code", "offsetting_account_short_name",
    "offsetting_account_long_name", "material_description", "object_currency_code",
    "unit_of_measure", "posted_unit_of_measure", "amount_object_currency",
    "fixed_amount_controlling_area_currency", "report_currency_code",
    "amount_report_currency", "fixed_amount_transaction_currency", "total_quantity",
    "fixed_amount_object_currency", "fixed_amount_report_currency", "posted_total_quantity",
    "variable_amount_controlling_area_currency", "variable_amount_transaction_currency",
    "plant_code", "variable_amount_object_currency", "material_code",
    "variable_amount_report_currency", "wbs_user_field_1", "personnel_number",
    "employee_full_name", "partner_order_number", "source_object_name",
    "partner_project_definition", "price_variance_controlling_area_currency",
    "fixed_price_variance_controlling_area_currency", "auxiliary_account_assignment_2",
    "source_transaction_currency_code", "document_date_quarantined",
    "document_date_quarantine_reason", "document_date_source_value", "selection_company_code",
    "source_system", "t_code", "dataset_id", "extraction_run_id", "source_unit", "source_file",
    "source_row_no",
)

#: Header cell -> table column. Identity for every SAP field: 103 of CJI3's 111 already exist
#: in KSB1's table under the identical approved name (measured), the other 8 were added by 0056.
#: The package's lineage cells follow KSB1's own mapping of the same cells.
_LINEAGE: Final[dict[str, str | None]] = {
    # The chain computes the flag from the reason and only CHECKS the package's value.
    "document_date_quarantined": None,
    # KSB1's package names the SAP system `source_system`; the table calls it
    # `extraction_system` because `source_system` is the RLS scope column ('SAP-ECC').
    "source_system": "extraction_system",
    "source_unit": "original_source_unit",            # migration 0056
    "source_file": "original_source_file",
    "source_row_no": "original_source_row_number",
}
CJI3_COLUMN_MAP: Final[dict[str, str | None]] = {h: _LINEAGE.get(h, h) for h in CJI3_HEADER}


def _months(first: tuple[int, int], last: tuple[int, int]) -> tuple[str, ...]:
    y, m = first
    out = []
    while (y, m) <= last:
        out.append(f"6400/cji3_6400_{y:04d}-{m:02d}.csv")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return tuple(out)


#: Measured 2026-12-08 over the processed package (`Data/CJI3/`), every file, by a real CSV
#: reader. Expected amounts are filled ONLY from the originals (SAP totals or the raw rebuild),
#: never from the package being loaded; until then the chain reports the gap.
CJI3_6400 = ControllingDataset(
    dataset_id="CJI3_6400", company_code="6400",
    title="CJI3 - Project actual cost line items (company 6400)",
    files=_months((2009, 7), (2024, 3)), measured_rows=8_823_036,
    t_code="CJI3", extraction_run="Jul2009-Mar2024", package="CJI3", header=CJI3_HEADER,
    target_schema=TARGET_SCHEMA, target_table=TARGET_TABLE,
    column_map=CJI3_COLUMN_MAP, scope_company_column="selection_company_code",
    proposed_mapping_version=PROPOSED_CJI3_MAPPING_VERSION,
    approved_mapping_version=APPROVED_CJI3_MAPPING_VERSION,
    # CJI3-5 remedy (a) with fallback (b), owner decision 2026-12-08. Built by
    # `scripts/cji3_raw_rebuild.py` (run 2: cp1252, raw-cell joins, spacer overflow) and
    # `scripts/cji3_build_overlay.py`: 1,462 rows, 8,160 cells. REPAIRED rows take the raw SAP
    # value; AMBIGUOUS rows have exactly the contested columns cleared (NULL + reason).
    # Evidence per row: `cji3_6400_repair_overlay_evidence.csv` beside it.
    repair_overlay="etl/_work/cji3_repair/cji3_6400_repair_overlay.csv",
    repair_overlay_sha256="81d309c4ef849d0bc02b424ed326fe425127d6bf8f815fec7e9a0a7d689725f2",
    # Measured 2026-12-08 by `scripts/cji3_expected_totals.py 6400 <overlay>` from the ORIGINAL
    # deliverable `CJI3_final_dataset.csv` with the pinned overlay applied - never from the
    # package being loaded. WKGBTR/WTGBTR are also covered by SAP's own 107,841 subtotal lines
    # (all equal). 64 rows have their object/report currency cleared as unprovable, so those
    # two columns count 8,822,972 rows, not 8,823,036.
    expected_amounts={
        "amount_controlling_area_currency": (
            "controlling_area_currency_code", {"EUR": Decimal("-644965254.34")}),
        "amount_transaction_currency": ("transaction_currency_code", {
            "CHF": Decimal("301775.60"),
            "CNY": Decimal("36987389.66"),
            "DKK": Decimal("108481.80"),
            "EUR": Decimal("139180749.55"),
            "INR": Decimal("-72859098471.41"),
            "LKR": Decimal("11678599.16"),
            "USD": Decimal("29386165.28"),
        }),
        "amount_object_currency": ("object_currency_code", {
            "EUR": Decimal("35404.27"),
            "INR": Decimal("-58929486858.25"),
            "LKR": Decimal("7023808.68"),
        }),
        "amount_report_currency": ("report_currency_code", {
            "EUR": Decimal("35404.27"),
            "INR": Decimal("-58929486858.25"),
            "LKR": Decimal("7023808.68"),
        }),
    },
)
CJI3_1885 = ControllingDataset(
    dataset_id="CJI3_1885", company_code="1885",
    title="CJI3 - Project actual cost line items (company 1885)",
    files=("1885/cji3_1885_2012-03_to_2024-03.csv",), measured_rows=13_037,
    # Measured 2026-12-08 by `scripts/cji3_expected_totals.py 1885` from the ORIGINAL SAP
    # deliverable `1_Actual_cost_line_items_1885.csv`; independently equal to the cent to the
    # extractor's own per-month sums in `Validation_Reconciliation.xlsx` (WKGBTR, WTGBTR
    # across currencies, WOGBTR). Every non-zero amount carries a currency.
    expected_amounts={
        "amount_controlling_area_currency": (
            "controlling_area_currency_code", {"EUR": Decimal("-2027024.37")}),
        "amount_transaction_currency": ("transaction_currency_code", {
            "EUR": Decimal("136486.35"),
            "INR": Decimal("-6113464.58"),
            "LKR": Decimal("-522816198.30"),
            "USD": Decimal("483201.74"),
        }),
        "amount_object_currency": (
            "object_currency_code", {"LKR": Decimal("-554506392.61")}),
        "amount_report_currency": (
            "report_currency_code", {"LKR": Decimal("-554506392.61")}),
    },
    t_code="CJI3", extraction_run="Mar2012-Mar2024", package="CJI3", header=CJI3_HEADER,
    target_schema=TARGET_SCHEMA, target_table=TARGET_TABLE,
    column_map=CJI3_COLUMN_MAP, scope_company_column="selection_company_code",
    proposed_mapping_version=PROPOSED_CJI3_MAPPING_VERSION,
    approved_mapping_version=APPROVED_CJI3_MAPPING_VERSION,
)

CJI3_DATASETS: Final = {d.dataset_id: d for d in (CJI3_6400, CJI3_1885)}
