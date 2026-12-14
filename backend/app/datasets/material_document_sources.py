"""MB51 (material document list) - the source spec for `logistics.material_document_item`.

WHAT IS LOADED, AND WHY FROM `Data/MB51/`
-----------------------------------------
MB51 arrives as two ORIGINAL layouts: 1885 is a 217-column MSEG+MKPF flat list built with SE16N
(UNSIGNED amounts, thousands commas, MM-style labels); 6400 is 177 monthly 70-column CSVs of
SAP's MB51 report (SIGNED). `Data/MB51/` unifies them into 227 columns. It is loaded instead of
the originals because it was VERIFIED against them on 2026-12-07, not on its README's word:

    package vs originals   25,416,674 rows, every mapped cell, both companies: equal (the only
                           differences are 98 leading NO-BREAK SPACEs SAP delivered, which the
                           package KEEPS - its trim is ASCII-only)
    6400 vs SAP exports    223 unchanged job exports (.txt): 25,395,902 records; 25,395,898 in
                           the extracts, every cell equal by label; 4 records MISSING (below)
    1885 signs vs SAP      the 8 negated fields equal SAP's own MB51 report in 20,773/20,773
                           keyed rows (3 rows: one TAB-split report line, amounts agree)
    attachments            57/57 payloads SHA-256-identical to the originals

Evidence: `docs/reports/mb51-processed-package-verification-2026-12-07.md`; re-runnable with
`scripts/mb51_verify_cells.py` + `scripts/mb51_verify_sap_exports.py`.

OWNER DECISIONS, 2026-12-07
---------------------------
1. The package's 227 English names are APPROVED.
2. "fix all issue and load data properly": the 4 records SAP exported but the extraction app
   never wrote (runs 416 and 775 - its Run check trusted SAP's on-screen count, 2 short in each)
   are RESTORED from SAP's unchanged `.txt` export, flagged `row_restoration_reason`. Both of
   SAP's export formats (.txt and .XLSX) hold them.

EXPECTED TOTALS ARE MEASURED FROM THE ORIGINALS, NOT FROM THE FILES BEING LOADED
--------------------------------------------------------------------------------
6400: summed over SAP's 223 unchanged job exports (Decimal) - which is why it exceeds the
package's own figure (239,334,909,638.66) by exactly the two restored goods receipts,
2 x 13,872,000.00. 1885: summed over the original 217-column extract with SAP's MB51 sign
convention applied (verified against SAP's report output).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

PROPOSED_MATERIAL_DOCUMENT_MAPPING_VERSION: Final = "mb51-proposed-v1"

#: Owner approval of the NAMING (Q17), 2026-12-07. Not a claim that every field's business
#: meaning is settled: 87 columns are empty in every row and have no measured value domain.
APPROVED_MATERIAL_DOCUMENT_MAPPING_VERSION: Final[str | None] = "mb51-owner-approved-v1"

EXECUTABLE_MATERIAL_DOCUMENT_DATASETS: Final = frozenset({"MB51_1885", "MB51_6400"})

TARGET_SCHEMA: Final = "materials_management"
TARGET_TABLE: Final = "mb51"

#: Every date column; each carries its own `<column>_quarantined` flag (migration 0052).
DATE_COLUMNS: Final = (
    "posting_date", "entry_date", "document_date", "shelf_life_expiration_date",
    "settlement_reference_date_base", "settlement_reference_date", "manufacture_date",
    "mseg_posting_date", "mseg_entry_date", "excise_duty_changed_date",
)

#: Processed header cell -> fact-table column. Literal, never derived from the package's metadata
#: at run time. Lineage columns get names that say what they hold.
COLUMN_MAP: Final[dict[str, str]] = {
    'plant_code': 'plant_code',  # WERKS
    'storage_location_code': 'storage_location_code',  # LGORT
    'special_stock_indicator': 'special_stock_indicator',  # SOBKZ
    'material_code': 'material_code',  # MATNR
    'material_description': 'material_description',  # MAKTX
    'material_document_number': 'material_document_number',  # MBLNR
    'posting_date': 'posting_date',  # BUDAT
    'entry_date': 'entry_date',  # CPUDT
    'movement_type_code': 'movement_type_code',  # BWART
    'movement_type_description': 'movement_type_description',  # BTEXT
    'quantity_in_unit_of_entry': 'quantity_in_unit_of_entry',  # ERFMG
    'unit_of_entry': 'unit_of_entry',  # ERFME
    'amount_local_currency': 'amount_local_currency',  # DMBTR
    'purchasing_document_number': 'purchasing_document_number',  # EBELN
    'reference_document_number': 'reference_document_number',  # XBLNR
    'order_number': 'order_number',  # AUFNR
    'document_header_text': 'document_header_text',  # BKTXT
    'vendor_code': 'vendor_code',  # LIFNR
    'created_by_username': 'created_by_username',  # USNAM
    'movement_reason_code': 'movement_reason_code',  # GRUND
    'entry_time': 'entry_time',  # CPUTM
    'cost_center': 'cost_center',  # KOSTL
    'wbs_element_external': 'wbs_element_external',  # PSPID
    'sales_order_number': 'sales_order_number',  # KDAUF
    'material_sales_order_number': 'material_sales_order_number',  # MAT_KDAUF
    'material_sales_order_item': 'material_sales_order_item',  # MAT_KDPOS
    'sales_order_item': 'sales_order_item',  # KDPOS
    'asset_number': 'asset_number',  # ANLN1
    'base_unit_of_measure': 'base_unit_of_measure',  # MEINS
    'batch_number': 'batch_number',  # CHARG
    'company_code': 'company_code',  # BUKRS
    'consumption_posting_indicator': 'consumption_posting_indicator',  # KZVBR
    'routing_counter': 'routing_counter',  # APLZL
    'local_currency_code': 'local_currency_code',  # WAERS
    'customer_code': 'customer_code',  # KUNNR
    'debit_credit_indicator': 'debit_credit_indicator',  # SHKZG
    'document_date': 'document_date',  # BLDAT
    'external_amount_local_currency': 'external_amount_local_currency',  # EXBWR
    'goods_receipt_issue_slip_number': 'goods_receipt_issue_slip_number',  # XABLN
    'goods_recipient': 'goods_recipient',  # WEMPF
    'purchasing_document_item': 'purchasing_document_item',  # EBELP
    'auto_created_indicator': 'auto_created_indicator',  # XAUTO
    'reservation_item_number': 'reservation_item_number',  # RSPOS
    'material_document_year': 'material_document_year',  # MJAHR
    'material_document_item': 'material_document_item',  # ZEILE
    'movement_indicator': 'movement_indicator',  # KZBEW
    'multiple_account_assignment_indicator': 'multiple_account_assignment_indicator',  # XMACC
    'plant_name': 'plant_name',  # NAME1
    'network_number': 'network_number',  # NPLNR
    'operation_activity_number': 'operation_activity_number',  # VORNR
    'order_price_unit': 'order_price_unit',  # BPRME
    'purchase_order_unit': 'purchase_order_unit',  # BSTME
    'original_line_item': 'original_line_item',  # MAA_URZEI
    'quantity_in_order_price_unit': 'quantity_in_order_price_unit',  # BPMNG
    'quantity_in_order_unit': 'quantity_in_order_unit',  # BSTMG
    'quantity': 'quantity',  # MENGE
    'receipt_indicator': 'receipt_indicator',  # KZZUG
    'receiving_plant_code': 'receiving_plant_code',  # UMWRK
    'reservation_number': 'reservation_number',  # RSNUM
    'routing_number': 'routing_number',  # AUFPL
    'sales_order_schedule_line': 'sales_order_schedule_line',  # KDEIN
    'sales_value_local_currency': 'sales_value_local_currency',  # EXVKW
    'sales_value_inc_vat_local_currency': 'sales_value_inc_vat_local_currency',  # VKWRT
    'stock_type_code': 'stock_type_code',  # INSMK
    'asset_subnumber': 'asset_subnumber',  # ANLN2
    'transaction_event_type_code': 'transaction_event_type_code',  # VGART
    'smart_number': 'smart_number',  # LONGNUM
    'valuation_type': 'valuation_type',  # BWTAR
    'document_line_identifier': 'document_line_identifier',  # LINE_ID
    'parent_line_id': 'parent_line_id',  # PARENT_ID
    'hierarchy_level': 'hierarchy_level',  # LINE_DEPTH
    'batch_status_key': 'batch_status_key',  # ZUSCH
    'batch_restricted_indicator': 'batch_restricted_indicator',  # ZUSTD
    'distribution_difference': 'distribution_difference',  # PLPLA
    'delivery_costs_local_currency': 'delivery_costs_local_currency',  # BNBTR
    'alternative_posting_amount_local_currency': 'alternative_posting_amount_local_currency',  # BUALT
    'revaluation_debit_credit_indicator': 'revaluation_debit_credit_indicator',  # SHKUM
    'revaluation_amount_local_currency': 'revaluation_amount_local_currency',  # DMBUM
    'reference_document_fiscal_year': 'reference_document_fiscal_year',  # LFBJA
    'reference_material_document_number': 'reference_material_document_number',  # LFBNR
    'reference_material_document_item': 'reference_material_document_item',  # LFPOS
    'reversed_document_year': 'reversed_document_year',  # SJAHR
    'reversed_material_document_number': 'reversed_material_document_number',  # SMBLN
    'reversed_material_document_item': 'reversed_material_document_item',  # SMBLP
    'delivery_completed_indicator': 'delivery_completed_indicator',  # ELIKZ
    'line_item_text': 'line_item_text',  # SGTXT
    'equipment_number': 'equipment_number',  # EQUNR
    'unloading_point': 'unloading_point',  # ABLAD
    'business_area': 'business_area',  # GSBER
    'controlling_area_code': 'controlling_area_code',  # KOKRS
    'trading_partner_business_area': 'trading_partner_business_area',  # PARGB
    'clearing_company_code': 'clearing_company_code',  # PARBU
    'project_number_obsolete': 'project_number_obsolete',  # PROJN
    'cost_center_statistical_posting_indicator': 'cost_center_statistical_posting_indicator',  # XSKST
    'order_statistical_posting_indicator': 'order_statistical_posting_indicator',  # XSAUF
    'project_statistical_posting_indicator': 'project_statistical_posting_indicator',  # XSPRO
    'profitability_statistical_posting_indicator': 'profitability_statistical_posting_indicator',  # XSERG
    'fiscal_year': 'fiscal_year',  # GJAHR
    'allow_posting_to_previous_period': 'allow_posting_to_previous_period',  # XRUEM
    'posted_to_previous_year_indicator': 'posted_to_previous_year_indicator',  # XRUEJ
    'accounting_document_number': 'accounting_document_number',  # BELNR
    'accounting_document_line_item': 'accounting_document_line_item',  # BUZEI
    'revaluation_document_number': 'revaluation_document_number',  # BELUM
    'revaluation_document_line_item': 'revaluation_document_line_item',  # BUZUM
    'final_issue_indicator': 'final_issue_indicator',  # KZEAR
    'print_quantity': 'print_quantity',  # PBAMG
    'statistically_relevant_indicator': 'statistically_relevant_indicator',  # KZSTR
    'receiving_material_code': 'receiving_material_code',  # UMMAT
    'receiving_storage_location_code': 'receiving_storage_location_code',  # UMLGO
    'receiving_batch_number': 'receiving_batch_number',  # UMCHA
    'receiving_batch_status_key': 'receiving_batch_status_key',  # UMZST
    'receiving_batch_restricted_indicator': 'receiving_batch_restricted_indicator',  # UMZUS
    'receiving_valuation_type': 'receiving_valuation_type',  # UMBAR
    'receiving_special_stock_indicator': 'receiving_special_stock_indicator',  # UMSOK
    'goods_receipt_non_valuated_indicator': 'goods_receipt_non_valuated_indicator',  # WEUNB
    'number_of_pallets': 'number_of_pallets',  # PALAN
    'warehouse_number': 'warehouse_number',  # LGNUM
    'storage_type': 'storage_type',  # LGTYP
    'storage_bin': 'storage_bin',  # LGPLA
    'stock_category': 'stock_category',  # BESTQ
    'warehouse_movement_type': 'warehouse_movement_type',  # BWLVS
    'transfer_requirement_number': 'transfer_requirement_number',  # TBNUM
    'transfer_requirement_item': 'transfer_requirement_item',  # TBPOS
    'warehouse_posting_indicator': 'warehouse_posting_indicator',  # XBLVS
    'interim_storage_source_indicator': 'interim_storage_source_indicator',  # VSCHN
    'interim_storage_destination_indicator': 'interim_storage_destination_indicator',  # NSCHN
    'dynamic_storage_bin_indicator': 'dynamic_storage_bin_indicator',  # DYPLA
    'posting_change_number': 'posting_change_number',  # UBNUM
    'transfer_priority': 'transfer_priority',  # TBPRI
    'transfer_order_number': 'transfer_order_number',  # TANUM
    'number_of_gr_slips': 'number_of_gr_slips',  # WEANZ
    'shipping_instructions': 'shipping_instructions',  # EVERS
    'shipping_compliance_indicator': 'shipping_compliance_indicator',  # EVERE
    'real_estate_key': 'real_estate_key',  # IMKEY
    'cost_object': 'cost_object',  # KSTRG
    'profitability_segment_number': 'profitability_segment_number',  # PAOBJNR
    'profit_center': 'profit_center',  # PRCTR
    'wbs_element_internal': 'wbs_element_internal',  # PS_PSP_PNR
    'order_item_number': 'order_item_number',  # AUFPS
    'partner_account_number': 'partner_account_number',  # VPTNR
    'commitment_item': 'commitment_item',  # FIPOS
    'gl_account_code': 'gl_account_code',  # SAKTO
    'reverse_gr_despite_ir_indicator': 'reverse_gr_despite_ir_indicator',  # XWSBR
    'supplying_vendor_code': 'supplying_vendor_code',  # EMLIF
    'work_type_code': 'work_type_code',  # TIP_TRAB
    'promotion_number': 'promotion_number',  # AKTNR
    'account_assignment_sequence_number': 'account_assignment_sequence_number',  # ZEKKN
    'shelf_life_expiration_date': 'shelf_life_expiration_date',  # VFDAT
    'batch_internal_object_number': 'batch_internal_object_number',  # CUOBJ_CH
    'partner_profit_center': 'partner_profit_center',  # PPRCTR
    'reservation_record_type': 'reservation_record_type',  # RSART
    'fund_code': 'fund_code',  # GEBER
    'funds_center': 'funds_center',  # FISTL
    'stock_material_code': 'stock_material_code',  # MATBF
    'receiving_stock_material_code': 'receiving_stock_material_code',  # UMMAB
    'posting_string_quantities': 'posting_string_quantities',  # BUSTM
    'posting_string_values': 'posting_string_values',  # BUSTW
    'quantity_updating_indicator': 'quantity_updating_indicator',  # MENGU
    'value_updating_indicator': 'value_updating_indicator',  # WERTU
    'total_valuated_stock': 'total_valuated_stock',  # LBKUM
    'total_valuated_stock_value_local_currency': 'total_valuated_stock_value_local_currency',  # SALK3
    'price_control_indicator': 'price_control_indicator',  # VPRSV
    'functional_area': 'functional_area',  # FKBER
    'settlement_reference_date_base': 'settlement_reference_date_base',  # DABRBZ
    'sales_value_excl_vat_local_currency': 'sales_value_excl_vat_local_currency',  # VKWRA
    'settlement_reference_date': 'settlement_reference_date',  # DABRZ
    'automatic_po_created_indicator': 'automatic_po_created_indicator',  # XBEAU
    'delivery_note_quantity': 'delivery_note_quantity',  # LSMNG
    'delivery_note_unit_of_measure': 'delivery_note_unit_of_measure',  # LSMEH
    'special_stock_valuation_indicator': 'special_stock_valuation_indicator',  # KZBWS
    'inspection_lot_status': 'inspection_lot_status',  # QINSPST
    'original_material_document_item': 'original_material_document_item',  # URZEI
    'alternative_tax_base_amount_local_currency': 'alternative_tax_base_amount_local_currency',  # J_1BEXBASE
    'tax_code': 'tax_code',  # MWSKZ
    'tax_jurisdiction_code': 'tax_jurisdiction_code',  # TXJCD
    'manufacturer_part_material_code': 'manufacturer_part_material_code',  # EMATN
    'goods_issue_revaluation_indicator': 'goods_issue_revaluation_indicator',  # J_1AGIRUPD
    'sales_tax_code': 'sales_tax_code',  # VKMWS
    'manufacture_date': 'manufacture_date',  # HSDAT
    'material_staging_indicator': 'material_staging_indicator',  # BERKZ
    'material_wbs_element_internal': 'material_wbs_element_internal',  # MAT_PSPNR
    'open_value_calculation_indicator': 'open_value_calculation_indicator',  # XWOFF
    'accounting_indicator': 'accounting_indicator',  # BEMOT
    'business_process_code': 'business_process_code',  # PRZNR
    'supplying_vendor_number': 'supplying_vendor_number',  # LLIEF
    'activity_type_code': 'activity_type_code',  # LSTAR
    'vendor_stock_valuation_indicator': 'vendor_stock_valuation_indicator',  # XOBEW
    'grant_number': 'grant_number',  # GRANT_NBR
    'stock_type_modification': 'stock_type_modification',  # ZUSTD_T156M
    'gts_stock_type': 'gts_stock_type',  # SPE_GTS_STOCK_TY
    'earmarked_funds_document_number': 'earmarked_funds_document_number',  # KBLNR
    'earmarked_funds_document_item': 'earmarked_funds_document_item',  # KBLPOS
    'mseg_transaction_event_type_code': 'mseg_transaction_event_type_code',  # VGART_MKPF
    'mseg_posting_date': 'mseg_posting_date',  # BUDAT_MKPF
    'mseg_entry_date': 'mseg_entry_date',  # CPUDT_MKPF
    'mseg_entry_time': 'mseg_entry_time',  # CPUTM_MKPF
    'mseg_created_by_username': 'mseg_created_by_username',  # USNAM_MKPF
    'mseg_reference_document_number': 'mseg_reference_document_number',  # XBLNR_MKPF
    'posting_transaction_code': 'posting_transaction_code',  # TCODE2_MKPF
    'delivery_number': 'delivery_number',  # VBELN_IM
    'delivery_item_number': 'delivery_item_number',  # VBELP_IM
    'stock_segment': 'stock_segment',  # SGT_SCAT
    'receiving_stock_segment': 'receiving_stock_segment',  # SGT_UMSCAT
    'requirement_segment': 'requirement_segment',  # SGT_RCAT
    'excise_duty_status_code': 'excise_duty_status_code',  # /BEV2/ED_KZ_VER
    'excise_duty_changed_by_user': 'excise_duty_changed_by_user',  # /BEV2/ED_USER
    'excise_duty_changed_date': 'excise_duty_changed_date',  # /BEV2/ED_AEDAT
    'excise_duty_changed_time': 'excise_duty_changed_time',  # /BEV2/ED_AETIM
    'subcontracting_stock_owner': 'subcontracting_stock_owner',  # DISUB_OWNER
    'completion_mark_indicator': 'completion_mark_indicator',  # COMPL_MARK
    'adjust_crq_suppression_indicator': 'adjust_crq_suppression_indicator',  # FZGLS_MARK
    'adjust_item_indicator': 'adjust_item_indicator',  # ETANP_MARK
    'dialog_box_indicator': 'dialog_box_indicator',  # POPUP_MARK
    'non_deductible_input_tax_local_currency': 'non_deductible_input_tax_local_currency',  # OINAVNW
    'oil_condition_code': 'oil_condition_code',  # OICONDCOD
    'condition_key_secondary': 'condition_key_secondary',  # CONDI
    'document_date_dq_flag': 'document_date_quarantine_reason',  # -
    'document_date_raw': 'document_date_source_value',  # -
    'sign_normalization_dq_flag': 'sign_normalization_reason',  # -
    'source_system': 'extraction_system',  # -
    't_code': 't_code',  # -
    'dataset_id': 'dataset_id',  # -
    'extraction_run_id': 'extraction_run_id',  # -
    'source_run_number': 'extraction_job_number',  # -
    'source_run_period': 'extraction_job_period',  # -
    'source_file': 'original_source_file',  # -
    'source_row_no': 'original_source_row_number',  # -
}

#: Columns the package derived, which are NOT SAP fields.
DERIVED_COLUMNS: Final = frozenset({
    "document_date_quarantine_reason", "document_date_source_value",
    "sign_normalization_reason", "extraction_system", "t_code", "dataset_id",
    "extraction_run_id", "extraction_job_number", "extraction_job_period",
    "original_source_file", "original_source_row_number", "row_restoration_reason",
})

EXPECTED_HEADER: Final = tuple(COLUMN_MAP)

#: Package column -> 1-based position in the 6400 template layout (= SAP's MB51 list headings).
#: Used ONLY to build a restored record from SAP's export; positions were verified against the
#: 6400 header labels (68/68) and the export's labels (equal as a multiset in all 223 runs).
TEMPLATE_POSITION_6400: Final[dict[str, int]] = {
    'plant_code': 1,  # Plant
    'storage_location_code': 2,  # Storage Location
    'special_stock_indicator': 3,  # Special Stock
    'material_code': 4,  # Material
    'material_description': 5,  # Material Description
    'material_document_number': 6,  # Material Document
    'posting_date': 7,  # Posting Date
    'entry_date': 8,  # Entry Date
    'movement_type_code': 9,  # Movement Type
    'movement_type_description': 10,  # Movement Type Text
    'quantity_in_unit_of_entry': 11,  # Qty in Un. of Entry
    'unit_of_entry': 12,  # Unit of Entry
    'amount_local_currency': 13,  # Amount in LC
    'purchasing_document_number': 14,  # Purchase Order
    'reference_document_number': 15,  # Reference
    'order_number': 16,  # Order
    'document_header_text': 17,  # Document Header Text
    'vendor_code': 18,  # Vendor
    'created_by_username': 19,  # User name
    'movement_reason_code': 20,  # Reason for Movement
    'entry_time': 21,  # Time of Entry
    'cost_center': 22,  # Cost Center
    'wbs_element_external': 23,  # WBS Element
    'sales_order_number': 24,  # Sales Order
    'material_sales_order_number': 25,  # Sales Order
    'material_sales_order_item': 26,  # Sales order item
    'sales_order_item': 27,  # Sales Order Item
    'asset_number': 28,  # Asset
    'base_unit_of_measure': 29,  # Base Unit of Measure
    'batch_number': 30,  # Batch
    'company_code': 31,  # Company Code
    'consumption_posting_indicator': 32,  # Consumption
    'routing_counter': 33,  # Counter
    'local_currency_code': 34,  # Currency
    'customer_code': 35,  # Customer
    'debit_credit_indicator': 36,  # Debit/Credit Ind.
    'document_date': 37,  # Document Date
    'external_amount_local_currency': 38,  # Ext. Amount in Local Currency
    'goods_receipt_issue_slip_number': 39,  # Goods Receipt/Issue Slip
    'goods_recipient': 40,  # Goods recipient
    'purchasing_document_item': 41,  # Item
    'auto_created_indicator': 42,  # Item automatically created
    'reservation_item_number': 43,  # Item No.Stock Transfer Reserv.
    'material_document_year': 44,  # Material Doc. Year
    'material_document_item': 45,  # Material Doc.Item
    'movement_indicator': 46,  # Movement indicator
    'multiple_account_assignment_indicator': 47,  # Multiple Account Assignment
    'plant_name': 48,  # Name 1
    'network_number': 49,  # Network
    'operation_activity_number': 50,  # Operation/Activity
    'order_price_unit': 51,  # Order Price Unit
    'purchase_order_unit': 52,  # Order Unit
    'original_line_item': 53,  # Original Line Item
    'quantity_in_order_price_unit': 54,  # Qty in OPUn
    'quantity_in_order_unit': 55,  # Qty in order unit
    'quantity': 56,  # Quantity
    'receipt_indicator': 57,  # Receipt Indicator
    'receiving_plant_code': 58,  # Receiving Plant
    'reservation_number': 59,  # Reservation
    'routing_number': 60,  # Routing number for operations
    'sales_order_schedule_line': 61,  # Sales Order Schedule
    'sales_value_local_currency': 62,  # Sales Value
    'sales_value_inc_vat_local_currency': 63,  # Sales Value inc. VAT
    'stock_type_code': 64,  # Stock Type
    'asset_subnumber': 65,  # Subnumber
    'transaction_event_type_code': 66,  # Trans./Event Type
    'smart_number': 67,  # Smart Number
    'valuation_type': 68,  # Valuation Type
}

#: The 68 SAP list headings of the 6400 template, in template order (`Sales Order` occurs twice:
#: header KDAUF first, material MAT_KDAUF second - the order SAP's export also uses).
TEMPLATE_LABELS_6400: Final[tuple[str, ...]] = (
    'Plant',
    'Storage Location',
    'Special Stock',
    'Material',
    'Material Description',
    'Material Document',
    'Posting Date',
    'Entry Date',
    'Movement Type',
    'Movement Type Text',
    'Qty in Un. of Entry',
    'Unit of Entry',
    'Amount in LC',
    'Purchase Order',
    'Reference',
    'Order',
    'Document Header Text',
    'Vendor',
    'User name',
    'Reason for Movement',
    'Time of Entry',
    'Cost Center',
    'WBS Element',
    'Sales Order',
    'Sales Order',
    'Sales order item',
    'Sales Order Item',
    'Asset',
    'Base Unit of Measure',
    'Batch',
    'Company Code',
    'Consumption',
    'Counter',
    'Currency',
    'Customer',
    'Debit/Credit Ind.',
    'Document Date',
    'Ext. Amount in Local Currency',
    'Goods Receipt/Issue Slip',
    'Goods recipient',
    'Item',
    'Item automatically created',
    'Item No.Stock Transfer Reserv.',
    'Material Doc. Year',
    'Material Doc.Item',
    'Movement indicator',
    'Multiple Account Assignment',
    'Name 1',
    'Network',
    'Operation/Activity',
    'Order Price Unit',
    'Order Unit',
    'Original Line Item',
    'Qty in OPUn',
    'Qty in order unit',
    'Quantity',
    'Receipt Indicator',
    'Receiving Plant',
    'Reservation',
    'Routing number for operations',
    'Sales Order Schedule',
    'Sales Value',
    'Sales Value inc. VAT',
    'Stock Type',
    'Subnumber',
    'Trans./Event Type',
    'Smart Number',
    'Valuation Type',
)

#: The value written to `row_restoration_reason` on a record restored from SAP's export.
RESTORED_FROM_SAP_EXPORT: Final = "RESTORED_FROM_SAP_EXPORT"


@dataclass(frozen=True)
class RestoredRecord:
    """One record SAP exported that the package does not carry."""

    job: str  # e.g. "job416_MB51.txt", under 4_SAP_original_exports/
    #: 1-based data line in that file (header excluded), counted as a RAW PHYSICAL line - the
    #: file split on CRLF. NOT a csv.reader record number: these exports hold lines with an
    #: odd number of double quotes (job416: 131, job775: 585), so a CSV reader absorbs
    #: following lines and the same record sits up to 936 numbers earlier. The importer's
    #: key check (`key != rec.key` -> refuse) is what makes a line reference safe: if the
    #: file were ever re-exported, the number could point at another row silently.
    data_line: int
    key: tuple[str, str, str]  # (MBLNR, MJAHR, ZEILE) - must match the line, or the load refuses
    run_period: str  # the run's selection period, as the package writes it


@dataclass(frozen=True)
class MaterialDocumentDataset:
    """One company's MB51 extract and everything measured about it."""

    dataset_id: str
    company_code: str
    title: str
    #: Paths relative to `Data/MB51/data`, in LOAD ORDER (part of the checkpoint).
    files: tuple[str, ...]
    measured_rows: int
    expected_amounts: dict[str, tuple[str, dict[str, Decimal]]] = field(default_factory=dict)
    #: Loaded after the last file, in this order; root is `original_exports_dir`.
    restored: tuple[RestoredRecord, ...] = ()
    original_exports_dir: str = ""
    t_code: str = "MB51"
    source_system: str = "SAP-ECC"
    module: str = "MM"
    extraction_run: str = "MB51"
    target_schema: str = TARGET_SCHEMA
    target_table: str = TARGET_TABLE


def _months(first: tuple[int, int], last: tuple[int, int]) -> tuple[str, ...]:
    y, m = first
    out = []
    while (y, m) <= last:
        out.append(f"6400/mb51_6400_{y:04d}-{m:02d}.csv")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return tuple(out)


MB51_1885: Final = MaterialDocumentDataset(
    dataset_id="MB51_1885",
    company_code="1885",
    title="Material Document List (MB51) - company 1885",
    files=("1885/mb51_1885_2012-01_to_2024-03.csv",),
    measured_rows=20_776,
    expected_amounts={
        "amount_local_currency": ("local_currency_code", {"LKR": Decimal("1333819452.37")}),
    },
)

MB51_6400: Final = MaterialDocumentDataset(
    dataset_id="MB51_6400",
    company_code="6400",
    title="Material Document List (MB51) - company 6400",
    files=_months((2009, 7), (2024, 3)),
    measured_rows=25_395_902,
    expected_amounts={
        "amount_local_currency": ("local_currency_code", {"INR": Decimal("239362653638.66")}),
    },
    restored=(
        RestoredRecord("job416_MB51.txt", 148, ("5002557046", "2013", "1"),
                       "01.06.2013-30.06.2013"),
        RestoredRecord("job416_MB51.txt", 252, ("5002555408", "2013", "1"),
                       "01.06.2013-30.06.2013"),
        RestoredRecord("job775_MB51.txt", 34833, ("4916928904", "2016", "6"),
                       "17.12.2016-24.12.2016"),
        RestoredRecord("job775_MB51.txt", 34834, ("4916928904", "2016", "5"),
                       "17.12.2016-24.12.2016"),
    ),
    original_exports_dir="MB51_6400/MB51_6400_Jul2009-Mar2024/4_SAP_original_exports",
)

MATERIAL_DOCUMENT_DATASETS: Final = {d.dataset_id: d for d in (MB51_1885, MB51_6400)}
