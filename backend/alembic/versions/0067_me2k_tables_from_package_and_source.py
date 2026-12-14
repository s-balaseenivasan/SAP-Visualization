"""Create materials_management.me2k and me2k_unassigned_item from the ME2K package plus 1885's source columns.

Revision ID: 0067
Revises: 0066

Owner 2026-12-09: *"then start me2k import"*, then *"Keep all populated columns"*, then
the rulings on `docs/reports/me2k-1885-name-proposal-2026-12-09.csv` (approved and SAP
standard names accepted; three collision renames accepted after a collision check;
80 customer-specific and 4 uncertain fields on hold; 3 zero-value fields provenance
only). Plan D1: one typed table per T-Code, named after the T-Code, in its module
schema.

* `me2k`: ME2K's report rows (items WITH an account assignment), both companies. The
  package's 122 layout columns under the names approved for ME2K on 2026-12-07, plus
  the 51 accepted EKPO/EKKO/EKKN columns that only the 1885 extract carries.
* `me2k_unassigned_item`: company 1885's items WITHOUT an account assignment, which
  the report excludes by design and the extractor delivered from EKKO/EKPO. 25
  package columns plus 105 accepted source columns.

Held and provenance-only fields are kept verbatim in `unnamed_source_fields_json`,
keyed by SAP table-field (provenance; Q17 allows SAP names there and nowhere else).

Types: the package's, with monetary columns widened to numeric(23,2) (lossless);
source columns typed from a full-population profile (dates DD.MM.YYYY in every
populated cell, 0 stray whitespace, codes kept as text so no leading zero can be
lost).

`purchasing.me2k` (empty, created by 0060 before the package existed) is left in
place: ME2K's read side still names `purchasing.document_item` until it is rewired,
and dropping an unused table is a separate decision.

Both tables keep everything that protects ME2N: RLS ENABLED and FORCED, the
published-only SELECT policy, the INSERT policy, the fence trigger, the grants and a
t_code CHECK.

Reversibility: REVERSIBLE while empty. The downgrade drops both tables and REFUSES if
either holds a row.

Large-table impact: NONE. Both tables are new.
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0067"
down_revision = "0066"
branch_labels = None
depends_on = None

SCHEMA: Final = "materials_management"
TABLES: Final = ("me2k", "me2k_unassigned_item")

#: ⚠ The same literals are in app/datasets/me2k_package.py; a test asserts equality.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int, int], ...]] = (
    ('purchase_order_date', 'date', 'document_date', 'BEDAT', 'Document Date', 626621, 3705),
    ('purchasing_document_number', 'varchar(10)', 'purchasing_document_number', 'EBELN', 'Purchasing Document', 626621, 3705),
    ('vendor_or_supplying_plant', 'varchar(64)', 'vendor_or_supplying_plant', 'SUPERFIELD', 'Vendor/supplying plant', 626621, 3705),
    ('cost_center', 'varchar(10)', 'cost_center_code', 'KOSTL', 'Cost Center', 276875, 980),
    ('item_short_text', 'varchar(64)', 'item_short_text', 'TXZ01', 'Short Text', 626593, 3705),
    ('material_group_code', 'varchar(10)', 'material_group_code', 'MATKL', 'Material Group', 626603, 3705),
    ('deletion_indicator_item', 'varchar(2)', 'deletion_indicator', 'LOEKZ', 'Deletion Indicator (LOEKZ)', 65171, 267),
    ('plant_code', 'varchar(4)', 'plant_code', 'WERKS', 'Plant', 626621, 3705),
    ('order_quantity', 'numeric(15,3)', 'order_quantity', 'MENGE', 'Order Quantity', 626621, 3705),
    ('order_unit_of_measure', 'varchar(4)', 'order_unit_of_measure_code', 'MEINS', 'Order Unit', 626621, 3705),
    ('net_price_amount', 'numeric(23,2)', 'net_unit_price', 'NETPR', 'Net price', 626621, 3705),
    ('document_currency_code', 'varchar(3)', 'currency_code', 'WAERS', 'Currency', 626621, 3705),
    ('quantity_still_to_deliver', 'numeric(15,3)', 'still_to_deliver_quantity', 'MGLIEF', 'Still to be delivered (qty)', 626621, 3705),
    ('quantity_still_to_invoice', 'numeric(15,3)', 'still_to_invoice_quantity', 'MGINV', 'Still to be invoiced (qty)', 626621, 3705),
    ('value_still_to_deliver', 'numeric(23,2)', 'still_to_deliver_value', 'WTLIEF', 'Still to be delivered (value)', 626621, 3705),
    ('value_still_to_invoice', 'numeric(23,2)', 'still_to_invoice_value', 'WTINV', 'Still to be invoiced (val.)', 626621, 3705),
    ('purchasing_document_item', 'integer', 'purchasing_document_item_number', 'EBELP', 'Item (EBELP)', 626621, 3705),
    ('material_code', 'varchar(18)', 'material_number', 'EMATN', 'Material', 19061, 0),
    ('account_assignment_quantity', 'numeric(15,3)', 'account_assignment_quantity', 'KNTMG', 'Acc. assgt quantity', 626621, 3705),
    ('net_order_value_amount', 'numeric(23,2)', 'net_order_value', 'NETWR', 'Net Order Value', 626621, 3705),
    ('open_value_amount', 'numeric(23,2)', 'open_target_value', 'KTWTO', 'Open value', 626621, 3705),
    ('total_open_value_amount', 'numeric(23,2)', 'total_open_value', 'OFZWT', 'Total open value', 626621, 3705),
    ('wbs_element_internal_id', 'varchar(24)', 'wbs_element_external_id', 'PS_PSP_PNR', 'WBS Element', 319224, 2065),
    ('order_number', 'varchar(12)', 'internal_order_number', 'AUFNR', 'Order', 25541, 658),
    ('profit_center', 'varchar(10)', 'profit_center_code', 'PRCTR', 'Profit Center', 611299, 3705),
    ('gl_account_code', 'varchar(10)', 'general_ledger_account_number', 'SAKTO', 'G/L Account', 626445, 3705),
    ('vendor_name', 'varchar(64)', 'vendor_display_name', 'VENDOR_NAME', 'Name of Vendor', 626621, 3705),
    ('purchasing_group_code', 'varchar(4)', 'purchasing_group_code', 'EKGRP', 'Purchasing Group', 626621, 3705),
    ('purchasing_organization_code', 'varchar(4)', 'purchasing_organization_code', 'EKORG', 'Purch. Organization', 626621, 3705),
    ('goods_recipient', 'varchar(24)', 'goods_recipient_name', 'WEMPF', 'Goods recipient', 1588, 0),
    ('lease_out', 'varchar(20)', 'lease_out_number', 'SMIVE', 'Lease-Out', 0, 0),
    ('order_price_unit', 'varchar(4)', 'order_price_unit_code', 'BPRME', 'Order Price Unit', 626621, 3705),
    ('wbs_element_code', 'varchar(24)', 'wbs_element_internal_id', 'PSP_PNR', 'WBS element', 319224, 2065),
    ('asset_number', 'varchar(12)', 'asset_main_number', 'ANLN1', 'Asset', 58403, 94),
    ('asset_subnumber', 'varchar(4)', 'asset_subnumber', 'ANLN2', 'Subnumber', 58403, 94),
    ('account_assignment_category', 'varchar(2)', 'account_assignment_category_code', 'KNTTP', 'Acct Assignment Cat.', 626621, 3705),
    ('activity_type', 'varchar(8)', 'activity_type_code', 'LSTAR', 'Activity Type', 0, 0),
    ('budget_period', 'varchar(10)', 'budget_period_code', 'BUDGET_PD', 'Budget Period', 0, 0),
    ('building', 'varchar(12)', 'building_number', 'SGENR', 'Building', 0, 0),
    ('business_area_code', 'varchar(4)', 'business_area_code', 'GSBER', 'Business Area', 69887, 2357),
    ('business_entity', 'varchar(12)', 'business_entity_number', 'SWENR', 'Business Entity', 0, 0),
    ('business_process', 'varchar(12)', 'business_process_code', 'PRZNR', 'Business Process', 0, 0),
    ('change_id', 'varchar(2)', 'service_change_indicator', 'SRV_UPDKZ', 'Change ID', 0, 0),
    ('collective_number', 'varchar(12)', 'collective_number', 'SUBMI', 'Collective Number', 197793, 14),
    ('commitment_item', 'varchar(16)', 'commitment_item_code', 'FIPOS', 'Commitment Item', 0, 0),
    ('configurable_item_number', 'varchar(10)', 'configurable_item_number', 'EXLIN', 'Configurable Item Number', 0, 0),
    ('contract_number', 'varchar(16)', 'contract_number', 'RECNNR', 'Contract Number', 0, 0),
    ('control_indicator', 'varchar(2)', 'control_indicator', 'BSAKZ', 'Control indicator', 10746, 0),
    ('controlling_area_code', 'varchar(4)', 'controlling_area_code', 'KOKRS', 'Controlling Area', 621951, 3705),
    ('correction_items', 'varchar(10)', 'correction_items_indicator', 'SBERI', 'Correction items', 0, 0),
    ('correction_object', 'varchar(16)', 'correction_object_number', 'TCNO', 'Correction Object', 0, 0),
    ('counter_routing', 'integer', 'internal_counter_number', 'APLZL', 'Counter (APLZL)', 626621, 0),
    ('counter_routing_order', 'integer', 'order_routing_counter_number', 'APLZL_ORD', 'Counter (APLZL_ORD)', 626621, 0),
    ('created_on_date', 'date', 'record_changed_date', 'AEDAT', 'Created on', 494688, 3495),
    ('deletion_indicator_account_assignment', 'varchar(2)', 'header_deletion_indicator', 'LOEKZ_K', 'Deletion Indicator (LOEKZ_K)', 0, 0),
    ('distribution_percentage', 'numeric(5,2)', 'distribution_percentage', 'VPROZ', 'Distribution (%)', 626621, 3705),
    ('document_item', 'integer', 'earmarked_funds_item_number', 'KBLPOS', 'Document item', 626621, 0),
    ('earmarked_funds', 'varchar(12)', 'earmarked_funds_document_number', 'KBLNR', 'Earmarked Funds', 0, 0),
    ('external_hierarchy_category', 'varchar(4)', 'external_hierarchy_category', 'EHTYP', 'Ext.Hierarchy Category', 0, 0),
    ('external_sort_number', 'integer', 'external_sort_number', 'EXSNR', 'External Sort Number', 626621, 0),
    ('functional_area', 'varchar(16)', 'functional_area_code', 'FKBER', 'Functional Area', 0, 0),
    ('fund', 'varchar(12)', 'fund_code', 'GEBER', 'Fund', 0, 0),
    ('funds_center', 'varchar(16)', 'funds_center_code', 'FISTL', 'Funds Center', 0, 0),
    ('grant_number', 'varchar(20)', 'grant_number', 'GRANT_NBR', 'Grant', 0, 0),
    ('incomplete_indicator', 'varchar(2)', 'incomplete_document_indicator', 'MEMORY', 'Incomplete', 4683, 0),
    ('issuing_storage_location', 'varchar(4)', 'issuing_storage_location_code', 'RESLO', 'Issuing Storage Loc.', 73, 0),
    ('sales_document_item', 'integer', 'sales_document_item_number', 'VBELP', 'Item (VBELP)', 626621, 0),
    ('item_category_purchasing', 'varchar(2)', 'item_category_internal_code', 'PSTYP', 'Item Category (PSTYP)', 626621, 3705),
    ('item_category_external', 'varchar(2)', 'item_category_external_code', 'EPSTP', 'Item Category (EPSTP)', 18105, 0),
    ('land', 'varchar(12)', 'land_parcel_number', 'SGRNR', 'Land', 0, 0),
    ('management_contract', 'varchar(16)', 'management_contract_number', 'SVWNR', 'Management Contract', 0, 0),
    ('network_number', 'varchar(12)', 'network_number', 'NPLNR', 'Network', 0, 0),
    ('number_of_positions', 'integer', 'number_of_positions', 'AZPOS', 'No. of Positions', 626621, 3705),
    ('non_deductible_amount', 'numeric(23,2)', 'non_deductible_tax_amount', 'NAVNW', 'Non-deductible', 626621, 3705),
    ('notified_quantity', 'numeric(15,3)', 'notified_quantity', 'LAMNG', 'Notified Quantity', 626621, 3705),
    ('open_target_quantity', 'numeric(15,3)', 'open_target_quantity', 'OFZMG', 'Open Target Quantity', 626621, 3705),
    ('operation_activity', 'varchar(8)', 'operation_activity_number', 'VORNR', 'Operation/Activity', 0, 0),
    ('outline_agreement_number', 'varchar(10)', 'principal_agreement_number', 'KONNR', 'Outline Agreement', 7, 0),
    ('package_number', 'integer', 'service_package_number', 'PACKNO', 'Package number', 626621, 0),
    ('partner', 'varchar(12)', 'partner_account_number', 'VPTNR', 'Partner', 0, 0),
    ('purchase_order_history_icon', 'varchar(20)', 'po_history_status_icon', 'ICON_PO_HIST', 'PO history/release documentation', 0, 0),
    ('price_unit', 'integer', 'price_unit_quantity', 'PEINH', 'Price Unit', 626621, 3705),
    ('principal_agreement_item', 'integer', 'principal_agreement_item_number', 'KTPNR', 'Principal Agmt Item', 626621, 0),
    ('profitability_segment_number', 'integer', 'profitability_segment_number', 'PAOBJNR', 'Profitab. Segmt No.', 626621, 0),
    ('purchasing_document_category', 'varchar(2)', 'purchasing_document_category_code', 'BSTYP', 'Purch. Doc. Category', 626621, 3705),
    ('purchasing_document_type', 'varchar(4)', 'purchasing_document_type_code', 'BSART', 'Purchasing Doc. Type', 626621, 3705),
    ('purchasing_info_record', 'varchar(10)', 'purchasing_info_record_number', 'INFNR', 'Purchasing Info Rec.', 7368, 0),
    ('quantity_released_to_date', 'numeric(15,3)', 'released_quantity', 'KTMGR', 'Qty Released to Date', 626621, 3705),
    ('quantity_in_stockkeeping_unit', 'numeric(15,3)', 'stockkeeping_unit_quantity', 'LAGMG', 'Quantity in SKU', 626621, 0),
    ('quotation_deadline_date', 'date', 'quotation_deadline_date', 'AGDAT', 'Quotation Deadline', 0, 0),
    ('real_estate_key', 'varchar(12)', 'real_estate_internal_key', 'IMKEY', 'Real Estate Key', 0, 0),
    ('recovery_indicator', 'varchar(4)', 'recovery_indicator', 'RECID', 'Recovery Indicator', 0, 0),
    ('reference_date', 'date', 'settlement_reference_date', 'DABRZ', 'Reference Date', 0, 0),
    ('release_group', 'varchar(4)', 'release_group_code', 'FRGGR', 'Release group', 44, 0),
    ('release_indicator', 'varchar(2)', 'release_indicator', 'FRGKE', 'Release indicator', 44, 0),
    ('release_status', 'varchar(8)', 'release_status_code', 'FRGZU', 'Release status', 34, 0),
    ('release_strategy', 'varchar(4)', 'release_strategy_code', 'FRGSX', 'Release Strategy', 44, 0),
    ('released_value_amount', 'numeric(23,2)', 'released_value', 'KTWTR', 'Released value', 626621, 3705),
    ('rental_unit', 'varchar(12)', 'rental_unit_number', 'SMENR', 'Rental Unit', 0, 0),
    ('requirement_tracking_number', 'varchar(16)', 'requirement_tracking_number', 'BEDNR', 'Req. Tracking Number', 45, 0),
    ('requirement_priority', 'integer', 'requirement_priority_code', 'PRIO_REQ', 'Reqmt Priority', 626621, 0),
    ('requirement_segment', 'varchar(16)', 'requirement_segment_code', 'SGT_RCAT', 'Requirement Segment', 0, 0),
    ('requirement_urgency', 'integer', 'requirement_urgency_code', 'PRIO_URG', 'Requirement Urgency', 626621, 0),
    ('rfq_status', 'varchar(4)', 'rfq_status_code', 'STATU', 'RFQ status', 0, 0),
    ('routing_number', 'integer', 'routing_operations_number', 'AUFPL', 'Routing number for operations (AUFPL)', 626621, 0),
    ('routing_number_order', 'integer', 'order_routing_operations_number', 'AUFPL_ORD', 'Routing number for operations (AUFPL_ORD)', 626621, 0),
    ('schedule_line_number', 'integer', 'delivery_schedule_line_number', 'VETEN', 'Schedule Line Number', 626621, 0),
    ('sales_document_number', 'varchar(10)', 'sales_document_number', 'VBELN', 'SD Document', 12192, 0),
    ('account_assignment_sequence_number', 'integer', 'account_assignment_sequence_number', 'ZEKKN', 'Seq. No. of Account Assgt', 626621, 3705),
    ('service_charge_key', 'varchar(8)', 'service_charge_key', 'SNKSL', 'Service Charge Key', 0, 0),
    ('settlement_unit', 'varchar(8)', 'settlement_unit_code', 'SEMPSL', 'Settlement Unit', 0, 0),
    ('smart_number', 'varchar(40)', 'smart_item_number', 'LONGNUM', 'Smart Number', 0, 0),
    ('stock_segment', 'varchar(16)', 'stock_segment_code', 'SGT_SCAT', 'Stock Segment', 0, 0),
    ('stockkeeping_unit', 'varchar(4)', 'stockkeeping_unit_code', 'LMEIN', 'Stockkeeping unit', 19061, 0),
    ('storage_location_code', 'varchar(4)', 'storage_location_code', 'LGORT', 'Storage Location', 8208, 0),
    ('target_quantity', 'numeric(15,3)', 'target_quantity', 'KTMNG', 'Target Quantity', 626621, 3705),
    ('target_value_header_amount', 'numeric(23,2)', 'header_target_value', 'KTWRT', 'Target Val. (Header)', 626621, 3705),
    ('tax_code', 'varchar(2)', 'tax_code', 'MWSKZ', 'Tax code', 563917, 1242),
    ('tax_jurisdiction_code', 'varchar(16)', 'tax_jurisdiction_code', 'TXJCD', 'Tax Jurisdiction', 112672, 0),
    ('unloading_point', 'varchar(32)', 'unloading_point_text', 'ABLAD', 'Unloading Point', 0, 0),
    ('validity_period_start_date', 'date', 'validity_period_start_date', 'KDATB', 'Validity Per. Start', 0, 0),
    ('validity_period_end_date', 'date', 'validity_period_end_date', 'KDATE', 'Validity Period End', 0, 0),
    ('item_changed_on_date', 'date', 'source:EKPO-AEDAT', 'EKPO-AEDAT', 'On', 0, 3705),
    ('item_table_short_text', 'varchar(40)', 'source:EKPO-TXZ01', 'EKPO-TXZ01', 'Short Text', 0, 3703),
    ('vendor_material_number', 'varchar(35)', 'source:EKPO-IDNLF', 'EKPO-IDNLF', '', 0, 1),
    ('item_net_order_value_amount', 'numeric(23,2)', 'source:EKPO-NETWR', 'EKPO-NETWR', 'Net Value', 0, 3705),
    ('gross_order_value', 'numeric(23,2)', 'source:EKPO-BRTWR', 'EKPO-BRTWR', '', 0, 3705),
    ('print_price_indicator', 'varchar(1)', 'source:EKPO-PRSDR', 'EKPO-PRSDR', '', 0, 3705),
    ('overdelivery_tolerance_percent', 'numeric(5,1)', 'source:EKPO-UEBTO', 'EKPO-UEBTO', 'Overdeliv. Tol.', 0, 3705),
    ('delivery_completed_indicator', 'varchar(1)', 'source:EKPO-ELIKZ', 'EKPO-ELIKZ', 'Deliv. Compl.', 0, 2984),
    ('final_invoice_indicator', 'varchar(1)', 'source:EKPO-EREKZ', 'EKPO-EREKZ', '', 0, 1),
    ('consumption_posting_indicator', 'varchar(1)', 'source:EKPO-KZVBR', 'EKPO-KZVBR', 'Consumption', 0, 3705),
    ('goods_receipt_indicator', 'varchar(1)', 'source:EKPO-WEPOS', 'EKPO-WEPOS', 'Confirm status', 0, 3705),
    ('invoice_receipt_indicator', 'varchar(1)', 'source:EKPO-REPOS', 'EKPO-REPOS', 'Invoice Receipt', 0, 3705),
    ('gr_based_invoice_verification_indicator', 'varchar(1)', 'source:EKPO-WEBRE', 'EKPO-WEBRE', 'GR-Based Inv. Verif.', 0, 3705),
    ('item_non_deductible_amount', 'numeric(23,2)', 'source:EKPO-NAVNW', 'EKPO-NAVNW', 'Non-deductible', 0, 3705),
    ('price_determination_date', 'date', 'source:EKPO-PRDAT', 'EKPO-PRDAT', 'Valid to', 0, 3705),
    ('effective_value', 'numeric(23,2)', 'source:EKPO-EFFWR', 'EKPO-EFFWR', '', 0, 3705),
    ('affects_commitments_indicator', 'varchar(1)', 'source:EKPO-XOBLR', 'EKPO-XOBLR', '', 0, 3415),
    ('manual_delivery_address_number', 'varchar(10)', 'source:EKPO-ADRNR', 'EKPO-ADRNR', 'Address', 0, 2513),
    ('statistics_update_group', 'varchar(6)', 'source:EKPO-STAFO', 'EKPO-STAFO', 'Update group', 0, 3705),
    ('pricing_date_control', 'varchar(1)', 'source:EKPO-MEPRF', 'EKPO-MEPRF', 'Pricing Date Control', 0, 3705),
    ('statistical_item_indicator', 'varchar(1)', 'source:EKPO-STAPO', 'EKPO-STAPO', '', 0, 180),
    ('last_transmission_time', 'time', 'source:EKPO-DRUHR', 'EKPO-DRUHR', '', 0, 3705),
    ('subsequent_settlement_relevant_indicator', 'varchar(1)', 'source:EKPO-EBONF', 'EKPO-EBONF', 'No Subsequent Sett.', 0, 3705),
    ('pricing_subtotal_6', 'numeric(23,2)', 'source:EKPO-KZWI6', 'EKPO-KZWI6', 'Subtotal 6', 0, 3705),
    ('material_usage_code', 'varchar(1)', 'source:EKPO-J_1BMATUSE', 'EKPO-J_1BMATUSE', '', 0, 2267),
    ('material_origin_code', 'varchar(1)', 'source:EKPO-J_1BMATORG', 'EKPO-J_1BMATORG', '', 0, 2267),
    ('material_cfop_category_code', 'varchar(2)', 'source:EKPO-J_1BINDUST', 'EKPO-J_1BINDUST', '', 0, 2267),
    ('rebate_basis_1', 'numeric(23,2)', 'source:EKPO-BONBA', 'EKPO-BONBA', '', 0, 3705),
    ('requisitioner_name', 'varchar(12)', 'source:EKPO-AFNAM', 'EKPO-AFNAM', 'Requisnr.', 0, 3704),
    ('delivery_time_zone', 'varchar(6)', 'source:EKPO-TZONRC', 'EKPO-TZONRC', '', 0, 3705),
    ('shelf_life_period_indicator', 'varchar(1)', 'source:EKPO-IPRKZ', 'EKPO-IPRKZ', 'Period Ind. for SLED', 0, 3705),
    ('stock_transfer_posting_logic', 'varchar(1)', 'source:EKPO-CCOMP', 'EKPO-CCOMP', '', 0, 4),
    ('created_by_username', 'varchar(12)', 'source:EKKO-ERNAM', 'EKKO-ERNAM', 'Created by', 0, 3705),
    ('item_number_interval', 'varchar(5)', 'source:EKKO-PINCR', 'EKKO-PINCR', '', 0, 3705),
    ('last_item_number', 'varchar(5)', 'source:EKKO-LPONR', 'EKKO-LPONR', '', 0, 3705),
    ('vendor_code', 'varchar(10)', 'source:EKKO-LIFNR', 'EKKO-LIFNR', 'Vendor', 0, 3705),
    ('language_code', 'varchar(2)', 'source:EKKO-SPRAS', 'EKKO-SPRAS', 'Language Key', 0, 3705),
    ('payment_terms_code', 'varchar(4)', 'source:EKKO-ZTERM', 'EKKO-ZTERM', 'PayT', 0, 3701),
    ('cash_discount_days_1', 'numeric(5,0)', 'source:EKKO-ZBD1T', 'EKKO-ZBD1T', 'Day1', 0, 3705),
    ('exchange_rate', 'numeric(11,5)', 'source:EKKO-WKURS', 'EKKO-WKURS', 'Exch. Rate', 0, 3705),
    ('vendor_reference', 'varchar(12)', 'source:EKKO-IHREZ', 'EKKO-IHREZ', 'Your Reference', 0, 3705),
    ('vendor_salesperson', 'varchar(30)', 'source:EKKO-VERKF', 'EKKO-VERKF', '', 0, 23),
    ('vendor_telephone', 'varchar(16)', 'source:EKKO-TELF1', 'EKKO-TELF1', 'Telephone', 0, 14),
    ('supplying_plant_code', 'varchar(4)', 'source:EKKO-RESWK', 'EKKO-RESWK', 'SPlt', 0, 4),
    ('pricing_condition_record_number', 'varchar(10)', 'source:EKKO-KNUMV', 'EKKO-KNUMV', 'Doc. condition', 0, 3705),
    ('costing_sheet', 'varchar(6)', 'source:EKKO-KALSM', 'EKKO-KALSM', 'CostSh', 0, 3705),
    ('invoicing_party_code', 'varchar(10)', 'source:EKKO-LIFRE', 'EKKO-LIFRE', '', 0, 3700),
    ('tax_return_country_code', 'varchar(3)', 'source:EKKO-LANDS', 'EKKO-LANDS', '', 0, 3705),
    ('vat_registration_country_code', 'varchar(3)', 'source:EKKO-STCEG_L', 'EKKO-STCEG_L', 'Tax dest. cntry', 0, 3705),
    ('processing_status_code', 'varchar(2)', 'source:EKKO-PROCSTAT', 'EKKO-PROCSTAT', '', 0, 3705),
    ('account_assignment_cost_center_code', 'varchar(10)', 'source:EKKN-KOSTL', 'EKKN-KOSTL', 'Cost Ctr', 0, 982),
    ('source_file_name', 'varchar(128)', 'source_file_name', '-', '', -1, -1),
    ('source_row_number', 'integer', 'source_row_number', '-', '', -1, -1),
    ('period_scope', 'varchar(32)', 'period_scope', '-', '', -1, -1),
    ('source_document_currency_code', 'varchar(3)', 'source_currency_code', '-', '', -1, -1),
    ('data_quality_notes', 'varchar(128)', 'data_quality_notes', '-', '', -1, -1),
    ('unnamed_source_fields_json', 'text', 'source:held', '-', '', -1, -1),
)
UNASSIGNED_COLUMNS: Final[tuple[tuple[str, str, str, str, str, int, int], ...]] = (
    ('purchasing_document_number', 'varchar(10)', 'purchasing_document_number', 'EKPO-EBELN', '', 0, 5014),
    ('purchasing_document_item', 'integer', 'purchasing_document_item_number', 'EKPO-EBELP', '', 0, 5014),
    ('purchase_order_date', 'date', 'document_date', 'EKKO-BEDAT', '', 0, 5014),
    ('vendor_code', 'varchar(10)', 'vendor_account_number', 'EKKO-LIFNR', '', 0, 5014),
    ('purchasing_document_type', 'varchar(4)', 'purchasing_document_type_code', 'EKKO-BSART', '', 0, 5014),
    ('purchasing_organization_code', 'varchar(4)', 'purchasing_organization_code', 'EKKO-EKORG', '', 0, 5014),
    ('purchasing_group_code', 'varchar(4)', 'purchasing_group_code', 'EKKO-EKGRP', '', 0, 5014),
    ('document_currency_code', 'varchar(3)', 'currency_code', 'EKKO-WAERS', '', 0, 5014),
    ('item_changed_on_date', 'date', 'record_changed_date', 'EKPO-AEDAT', '', 0, 5014),
    ('item_short_text', 'varchar(64)', 'item_short_text', 'EKPO-TXZ01', '', 0, 5014),
    ('material_code', 'varchar(18)', 'material_number', 'EKPO-EMATN', '', 0, 5014),
    ('material_group_code', 'varchar(10)', 'material_group_code', 'EKPO-MATKL', '', 0, 5014),
    ('plant_code', 'varchar(4)', 'plant_code', 'EKPO-WERKS', '', 0, 5014),
    ('storage_location_code', 'varchar(4)', 'storage_location_code', 'EKPO-LGORT', '', 0, 5014),
    ('order_quantity', 'numeric(15,3)', 'order_quantity', 'EKPO-MENGE', '', 0, 5014),
    ('order_unit_of_measure', 'varchar(4)', 'order_unit_of_measure_code', 'EKPO-MEINS', '', 0, 5014),
    ('order_price_unit', 'varchar(4)', 'order_price_unit_code', 'EKPO-BPRME', '', 0, 5014),
    ('net_price_amount', 'numeric(23,2)', 'net_unit_price', 'EKPO-NETPR', '', 0, 5014),
    ('price_unit', 'integer', 'price_unit_quantity', 'EKPO-PEINH', '', 0, 5014),
    ('item_net_order_value_amount', 'numeric(23,2)', 'net_order_value', 'EKPO-NETWR', '', 0, 5014),
    ('deletion_indicator_item', 'varchar(2)', 'deletion_indicator', 'EKPO-LOEKZ', '', 0, 5014),
    ('item_category_purchasing', 'varchar(2)', 'item_category_internal_code', 'EKPO-PSTYP', '', 0, 5014),
    ('account_assignment_category', 'varchar(2)', 'account_assignment_category_code', 'EKPO-KNTTP', '', 0, 5014),
    ('tax_code', 'varchar(2)', 'tax_code', 'EKPO-MWSKZ', '', 0, 5014),
    ('rfq_status', 'varchar(4)', 'rfq_status_code', 'EKPO-STATU', '', 0, 5014),
    ('item_table_short_text', 'varchar(40)', 'source:EKPO-TXZ01', 'EKPO-TXZ01', 'Short Text', 0, 5014),
    ('purchasing_info_record', 'varchar(10)', 'source:EKPO-INFNR', 'EKPO-INFNR', 'Info Rec.', 0, 3160),
    ('vendor_material_number', 'varchar(35)', 'source:EKPO-IDNLF', 'EKPO-IDNLF', '', 0, 21),
    ('target_quantity', 'numeric(15,3)', 'source:EKPO-KTMNG', 'EKPO-KTMNG', 'Quantity', 0, 5014),
    ('order_price_unit_numerator', 'numeric(7,0)', 'source:EKPO-BPUMZ', 'EKPO-BPUMZ', 'Quantity Conversion', 0, 5014),
    ('order_price_unit_denominator', 'numeric(7,0)', 'source:EKPO-BPUMN', 'EKPO-BPUMN', 'Quantity Conversion', 0, 5014),
    ('base_unit_numerator', 'numeric(7,0)', 'source:EKPO-UMREZ', 'EKPO-UMREZ', '', 0, 5014),
    ('base_unit_denominator', 'numeric(7,0)', 'source:EKPO-UMREN', 'EKPO-UMREN', '', 0, 5014),
    ('gross_order_value', 'numeric(23,2)', 'source:EKPO-BRTWR', 'EKPO-BRTWR', '', 0, 5014),
    ('goods_receipt_processing_days', 'numeric(5,0)', 'source:EKPO-WEBAZ', 'EKPO-WEBAZ', 'GRT', 0, 5014),
    ('stock_type_code', 'varchar(1)', 'source:EKPO-INSMK', 'EKPO-INSMK', 'S', 0, 510),
    ('update_info_record_indicator', 'varchar(1)', 'source:EKPO-SPINF', 'EKPO-SPINF', '', 0, 2007),
    ('print_price_indicator', 'varchar(1)', 'source:EKPO-PRSDR', 'EKPO-PRSDR', '', 0, 4221),
    ('reminder_count', 'numeric(5,0)', 'source:EKPO-MAHNZ', 'EKPO-MAHNZ', '', 0, 5014),
    ('first_reminder_days', 'numeric(5,0)', 'source:EKPO-MAHN1', 'EKPO-MAHN1', '', 0, 5014),
    ('second_reminder_days', 'numeric(5,0)', 'source:EKPO-MAHN2', 'EKPO-MAHN2', '', 0, 5014),
    ('third_reminder_days', 'numeric(5,0)', 'source:EKPO-MAHN3', 'EKPO-MAHN3', '', 0, 5014),
    ('overdelivery_tolerance_percent', 'numeric(5,1)', 'source:EKPO-UEBTO', 'EKPO-UEBTO', 'Overdeliv. Tol.', 0, 5014),
    ('underdelivery_tolerance_percent', 'numeric(5,1)', 'source:EKPO-UNTTO', 'EKPO-UNTTO', 'Underdel. Tol.', 0, 5014),
    ('delivery_completed_indicator', 'varchar(1)', 'source:EKPO-ELIKZ', 'EKPO-ELIKZ', 'Deliv. Compl.', 0, 3481),
    ('final_invoice_indicator', 'varchar(1)', 'source:EKPO-EREKZ', 'EKPO-EREKZ', '', 0, 89),
    ('goods_receipt_indicator', 'varchar(1)', 'source:EKPO-WEPOS', 'EKPO-WEPOS', 'Confirm status', 0, 5014),
    ('invoice_receipt_indicator', 'varchar(1)', 'source:EKPO-REPOS', 'EKPO-REPOS', 'Invoice Receipt', 0, 4221),
    ('gr_based_invoice_verification_indicator', 'varchar(1)', 'source:EKPO-WEBRE', 'EKPO-WEBRE', 'GR-Based Inv. Verif.', 0, 4221),
    ('agreed_cumulative_quantity', 'numeric(15,3)', 'source:EKPO-ABFTZ', 'EKPO-ABFTZ', '', 0, 5014),
    ('firm_zone_days', 'numeric(5,0)', 'source:EKPO-ETFZ1', 'EKPO-ETFZ1', '', 0, 5014),
    ('trade_off_zone_days', 'numeric(5,0)', 'source:EKPO-ETFZ2', 'EKPO-ETFZ2', '', 0, 5014),
    ('stockkeeping_unit', 'varchar(3)', 'source:EKPO-LMEIN', 'EKPO-LMEIN', 'SKU', 0, 5013),
    ('target_value', 'numeric(23,2)', 'source:EKPO-ZWERT', 'EKPO-ZWERT', 'Target Value', 0, 5014),
    ('non_deductible_amount', 'numeric(23,2)', 'source:EKPO-NAVNW', 'EKPO-NAVNW', 'Non-deductible', 0, 5014),
    ('standard_release_order_quantity', 'numeric(15,3)', 'source:EKPO-ABMNG', 'EKPO-ABMNG', '', 0, 5014),
    ('price_determination_date', 'date', 'source:EKPO-PRDAT', 'EKPO-PRDAT', 'Valid to', 0, 5014),
    ('purchasing_document_category', 'varchar(1)', 'source:EKPO-BSTYP', 'EKPO-BSTYP', 'Cat', 0, 5014),
    ('effective_value', 'numeric(23,2)', 'source:EKPO-EFFWR', 'EKPO-EFFWR', '', 0, 5014),
    ('statistics_update_group', 'varchar(6)', 'source:EKPO-STAFO', 'EKPO-STAFO', 'Update group', 0, 5014),
    ('planned_delivery_days', 'numeric(5,0)', 'source:EKPO-PLIFZ', 'EKPO-PLIFZ', 'PlanDelTim', 0, 5014),
    ('net_weight', 'numeric(15,3)', 'source:EKPO-NTGEW', 'EKPO-NTGEW', 'Net weight', 0, 5014),
    ('weight_unit', 'varchar(3)', 'source:EKPO-GEWEI', 'EKPO-GEWEI', 'Weight unit', 0, 5014),
    ('profit_center', 'varchar(10)', 'source:EKPO-KO_PRCTR', 'EKPO-KO_PRCTR', '', 0, 1),
    ('pricing_date_control', 'varchar(1)', 'source:EKPO-MEPRF', 'EKPO-MEPRF', 'Pricing Date Control', 0, 4221),
    ('gross_weight', 'numeric(15,3)', 'source:EKPO-BRGEW', 'EKPO-BRGEW', 'Gross weight', 0, 5014),
    ('volume', 'numeric(15,3)', 'source:EKPO-VOLUM', 'EKPO-VOLUM', 'Volume', 0, 2218),
    ('volume_unit', 'varchar(3)', 'source:EKPO-VOLEH', 'EKPO-VOLEH', 'Volume unit', 0, 2218),
    ('incoterms_code', 'varchar(3)', 'source:EKPO-INCO1', 'EKPO-INCO1', 'Incoterms', 0, 2342),
    ('incoterms_location', 'varchar(28)', 'source:EKPO-INCO2', 'EKPO-INCO2', 'Incoterms (Part 2)', 0, 2342),
    ('statistical_item_indicator', 'varchar(1)', 'source:EKPO-STAPO', 'EKPO-STAPO', '', 0, 1344),
    ('delivery_address_number', 'varchar(10)', 'source:EKPO-ADRN2', 'EKPO-ADRN2', '', 0, 4827),
    ('last_transmission_time', 'time', 'source:EKPO-DRUHR', 'EKPO-DRUHR', '', 0, 5014),
    ('subsequent_settlement_relevant_indicator', 'varchar(1)', 'source:EKPO-EBONF', 'EKPO-EBONF', 'No Subsequent Sett.', 0, 4221),
    ('minimum_remaining_shelf_life_days', 'numeric(6,0)', 'source:EKPO-MHDRZ', 'EKPO-MHDRZ', 'Min. Rem. Shelf Life', 0, 5014),
    ('quota_arrangement_usage', 'varchar(1)', 'source:EKPO-USEQU', 'EKPO-USEQU', '', 0, 655),
    ('purchase_requisition_number', 'varchar(10)', 'source:EKPO-BANFN', 'EKPO-BANFN', 'PurchReqNo', 0, 105),
    ('purchase_requisition_item', 'varchar(5)', 'source:EKPO-BNFPO', 'EKPO-BNFPO', 'PRItm', 0, 105),
    ('material_type_code', 'varchar(4)', 'source:EKPO-MTART', 'EKPO-MTART', '', 0, 5013),
    ('pricing_subtotal_1', 'numeric(23,2)', 'source:EKPO-KZWI1', 'EKPO-KZWI1', 'Subtotal 1', 0, 5014),
    ('pricing_subtotal_2', 'numeric(23,2)', 'source:EKPO-KZWI2', 'EKPO-KZWI2', 'Subtotal 2', 0, 5014),
    ('pricing_subtotal_3', 'numeric(23,2)', 'source:EKPO-KZWI3', 'EKPO-KZWI3', 'Subtotal 3', 0, 5014),
    ('pricing_subtotal_4', 'numeric(23,2)', 'source:EKPO-KZWI4', 'EKPO-KZWI4', 'Subtotal 4', 0, 5014),
    ('pricing_subtotal_5', 'numeric(23,2)', 'source:EKPO-KZWI5', 'EKPO-KZWI5', 'Subtotal 5', 0, 5014),
    ('pricing_subtotal_6', 'numeric(23,2)', 'source:EKPO-KZWI6', 'EKPO-KZWI6', 'Subtotal 6', 0, 5014),
    ('maximum_cumulative_material_go_ahead_quantity', 'numeric(15,3)', 'source:EKPO-MFZHI', 'EKPO-MFZHI', '', 0, 5014),
    ('maximum_cumulative_production_go_ahead_quantity', 'numeric(15,3)', 'source:EKPO-FFZHI', 'EKPO-FFZHI', '', 0, 5014),
    ('returns_delivery_type', 'varchar(4)', 'source:EKPO-LFRET', 'EKPO-LFRET', '', 0, 4912),
    ('rebate_basis_1', 'numeric(23,2)', 'source:EKPO-BONBA', 'EKPO-BONBA', '', 0, 5014),
    ('rounding_profile', 'varchar(4)', 'source:EKPO-RDPRF', 'EKPO-RDPRF', 'Rounding Profile', 0, 267),
    ('requisitioner_name', 'varchar(12)', 'source:EKPO-AFNAM', 'EKPO-AFNAM', 'Requisnr.', 0, 104),
    ('delivery_time_zone', 'varchar(6)', 'source:EKPO-TZONRC', 'EKPO-TZONRC', '', 0, 5014),
    ('shelf_life_period_indicator', 'varchar(1)', 'source:EKPO-IPRKZ', 'EKPO-IPRKZ', 'Period Ind. for SLED', 0, 5014),
    ('mrp_area', 'varchar(10)', 'source:EKPO-BERID', 'EKPO-BERID', 'MRP Area', 0, 5013),
    ('stock_transfer_posting_logic', 'varchar(1)', 'source:EKPO-CCOMP', 'EKPO-CCOMP', '', 0, 4913),
    ('issuing_storage_location', 'varchar(4)', 'source:EKPO-RESLO', 'EKPO-RESLO', 'IStLoc', 0, 4862),
    ('serial_number_count', 'integer', 'source:EKPO-ANZSN', 'EKPO-ANZSN', 'No.serial no.', 0, 5014),
    ('retention_percent', 'numeric(7,2)', 'source:EKPO-RETPC', 'EKPO-RETPC', '', 0, 5014),
    ('down_payment_percent', 'numeric(7,2)', 'source:EKPO-DPPCT', 'EKPO-DPPCT', '', 0, 5014),
    ('down_payment_amount', 'numeric(23,2)', 'source:EKPO-DPAMT', 'EKPO-DPAMT', '', 0, 5014),
    ('delivery_date_and_quantity_fixed_indicator', 'varchar(1)', 'source:EKPO-FIXMG', 'EKPO-FIXMG', 'Fix qty/date', 0, 567),
    ('incoterms_location_1', 'varchar(70)', 'source:EKPO-INCO2_L', 'EKPO-INCO2_L', 'Incoterms Location 1', 0, 55),
    ('order_priority_code', 'varchar(3)', 'source:EKPO-ADPRI', 'EKPO-ADPRI', 'Order priority', 0, 1),
    ('control_indicator', 'varchar(1)', 'source:EKKO-BSAKZ', 'EKKO-BSAKZ', 'Ctl', 0, 793),
    ('created_by_username', 'varchar(12)', 'source:EKKO-ERNAM', 'EKKO-ERNAM', 'Created by', 0, 5014),
    ('item_number_interval', 'varchar(5)', 'source:EKKO-PINCR', 'EKKO-PINCR', '', 0, 5014),
    ('last_item_number', 'varchar(5)', 'source:EKKO-LPONR', 'EKKO-LPONR', '', 0, 5014),
    ('language_code', 'varchar(2)', 'source:EKKO-SPRAS', 'EKKO-SPRAS', 'Language Key', 0, 5014),
    ('payment_terms_code', 'varchar(4)', 'source:EKKO-ZTERM', 'EKKO-ZTERM', 'PayT', 0, 5014),
    ('cash_discount_days_1', 'numeric(5,0)', 'source:EKKO-ZBD1T', 'EKKO-ZBD1T', 'Day1', 0, 5014),
    ('cash_discount_days_2', 'numeric(5,0)', 'source:EKKO-ZBD2T', 'EKKO-ZBD2T', 'Day2', 0, 5014),
    ('net_payment_days', 'numeric(5,0)', 'source:EKKO-ZBD3T', 'EKKO-ZBD3T', 'Net', 0, 5014),
    ('cash_discount_percent_1', 'numeric(7,3)', 'source:EKKO-ZBD1P', 'EKKO-ZBD1P', 'Disc.1', 0, 5014),
    ('cash_discount_percent_2', 'numeric(7,3)', 'source:EKKO-ZBD2P', 'EKKO-ZBD2P', 'Disc.2', 0, 5014),
    ('exchange_rate', 'numeric(11,5)', 'source:EKKO-WKURS', 'EKKO-WKURS', 'Exch. Rate', 0, 5014),
    ('vendor_salesperson', 'varchar(30)', 'source:EKKO-VERKF', 'EKKO-VERKF', '', 0, 32),
    ('vendor_telephone', 'varchar(16)', 'source:EKKO-TELF1', 'EKKO-TELF1', 'Telephone', 0, 32),
    ('supplying_plant_code', 'varchar(4)', 'source:EKKO-RESWK', 'EKKO-RESWK', 'SPlt', 0, 4913),
    ('target_value_header_amount', 'numeric(23,2)', 'source:EKKO-KTWRT', 'EKKO-KTWRT', 'Targ. Val.', 0, 5014),
    ('pricing_condition_record_number', 'varchar(10)', 'source:EKKO-KNUMV', 'EKKO-KNUMV', 'Doc. condition', 0, 4221),
    ('costing_sheet', 'varchar(6)', 'source:EKKO-KALSM', 'EKKO-KALSM', 'CostSh', 0, 4221),
    ('invoicing_party_code', 'varchar(10)', 'source:EKKO-LIFRE', 'EKKO-LIFRE', '', 0, 96),
    ('subitem_number_interval', 'varchar(5)', 'source:EKKO-UPINC', 'EKKO-UPINC', '', 0, 5014),
    ('tax_return_country_code', 'varchar(3)', 'source:EKKO-LANDS', 'EKKO-LANDS', '', 0, 5014),
    ('vat_registration_country_code', 'varchar(3)', 'source:EKKO-STCEG_L', 'EKKO-STCEG_L', 'Tax dest. cntry', 0, 5014),
    ('processing_status_code', 'varchar(2)', 'source:EKKO-PROCSTAT', 'EKKO-PROCSTAT', '', 0, 5014),
    ('total_value_at_release', 'numeric(23,2)', 'source:EKKO-RLWRT', 'EKKO-RLWRT', '', 0, 5014),
    ('otb_required_budget', 'numeric(23,2)', 'source:EKKO-OTB_VALUE', 'EKKO-OTB_VALUE', '', 0, 5014),
    ('otb_reserved_budget', 'numeric(23,2)', 'source:EKKO-OTB_RES_VALUE', 'EKKO-OTB_RES_VALUE', '', 0, 5014),
    ('otb_special_release_budget', 'numeric(23,2)', 'source:EKKO-OTB_SPEC_VALUE', 'EKKO-OTB_SPEC_VALUE', '', 0, 5014),
    ('source_file_name', 'varchar(128)', 'source_file_name', '-', '', -1, -1),
    ('source_row_number', 'integer', 'source_row_number', '-', '', -1, -1),
    ('period_scope', 'varchar(32)', 'period_scope', '-', '', -1, -1),
    ('source_document_currency_code', 'varchar(3)', 'source_currency_code', '-', '', -1, -1),
    ('data_quality_notes', 'varchar(128)', 'data_quality_notes', '-', '', -1, -1),
    ('unnamed_source_fields_json', 'text', 'source:held', '-', '', -1, -1),
)


_SPINE: Final = """
    fact_id               bigserial PRIMARY KEY,
    t_code                varchar(20)  NOT NULL CHECK (t_code = 'ME2K'),
    source_system         varchar(20)  NOT NULL,
    company_code          varchar(4)   NOT NULL,
    dataset_version_id    varchar(64)  NOT NULL,
    import_run_id         varchar(64)  NOT NULL,
    source_file_id        varchar(128) NOT NULL,
    mapping_version       varchar(64)  NOT NULL,
    source_record_number  bigint       NOT NULL CHECK (source_record_number > 0),
    created_at            timestamptz  NOT NULL DEFAULT now()
"""

EVIDENCE_COMMENT: Final[dict[str, str]] = {
    "source_file_name": "PACKAGE EVIDENCE, not SAP data: the delivered extract file this row came from.",
    "source_row_number": "PACKAGE EVIDENCE, not SAP data: the 1-based data row in that extract.",
    "period_scope": "PACKAGE EVIDENCE, not SAP data: the extraction run's period.",
    "source_document_currency_code": (
        "PACKAGE EVIDENCE, not SAP data: the currency code as delivered, where it was "
        "normalised (RMB -> CNY, Q19)."
    ),
    "data_quality_notes": "PACKAGE EVIDENCE, not SAP data: the package data-quality note for this row.",
    "unnamed_source_fields_json": (
        "PROVENANCE, not a business column: populated values of 1885 source fields that "
        "have no approved English name (owner 2026-12-09: customer-specific and uncertain "
        "fields on hold, zero-value fields provenance only), verbatim, keyed by SAP "
        "table-field. NULL when the row has none, and for 6400."
    ),
}


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _refuse_if_any_rows() -> None:
    for table in TABLES:
        op.execute(
            f"""
            DO $$
            DECLARE n bigint;
            BEGIN
                IF to_regclass('{SCHEMA}.{table}') IS NULL THEN RETURN; END IF;
                EXECUTE 'SELECT count(*) FROM {SCHEMA}.{table}' INTO n;
                IF n > 0 THEN
                    RAISE EXCEPTION 'refusing to drop {SCHEMA}.{table}: it holds % rows of '
                        'archived SAP records', n USING ERRCODE = 'restrict_violation';
                END IF;
            END $$;
            """  # noqa: S608 - TABLES and SCHEMA are fixed constants
        )


def _create(table: str, columns: tuple[tuple[str, str, str, str, str, int, int], ...],
            title: str) -> None:
    q = f"{SCHEMA}.{table}"
    body = ",\n".join(f"    {c[0]} {c[1]}" for c in columns)
    op.execute(f"CREATE TABLE {q} (\n{_SPINE},\n{body},\n"
               f"    CONSTRAINT {table}_currency_iso CHECK (document_currency_code IS NULL "
               "OR document_currency_code ~ '^[A-Z]{3}$')\n)")
    op.execute(f"ALTER TABLE {q} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {q} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {table}_insert ON {q} FOR INSERT WITH CHECK (true)")
    op.execute(
        f"CREATE POLICY {table}_published ON {q} FOR SELECT USING (dataset_version_id IN ("  # noqa: S608 - fixed constant names only
        "SELECT dataset_version.dataset_version_id FROM sap_config.dataset_version "
        "WHERE dataset_version.state = 'PUBLISHED'))"
    )
    op.execute(f"GRANT SELECT ON {q} TO sap_app, sap_reporting")
    op.execute(f"GRANT SELECT, INSERT ON {q} TO sap_worker")
    op.execute(f"GRANT SELECT, USAGE ON SEQUENCE {SCHEMA}.{table}_fact_id_seq TO sap_worker")
    op.execute(
        f"CREATE TRIGGER trg_fence_{table} BEFORE INSERT OR UPDATE ON {q} FOR EACH ROW "
        "EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')"
    )
    # The grid's keyset is (base date, fact_id) inside (t_code, company_code).
    op.execute(f"CREATE INDEX {table}_scope ON {q} "
               "(t_code, company_code, purchase_order_date, fact_id)")
    op.execute(f"CREATE INDEX {table}_document ON {q} "
               "(t_code, company_code, purchasing_document_number)")
    op.execute(f"CREATE INDEX {table}_run ON {q} (import_run_id)")
    op.execute(f"CREATE INDEX {table}_version ON {q} (dataset_version_id)")
    business = sum(1 for c in columns if c[3] != "-")
    op.execute(f"COMMENT ON TABLE {q} IS " + _literal(
        f"SAP T-Code ME2K - {title}. Built by revision 0067 from the ME2K package "
        f"(Data/ME2K) plus the 1885 extracts' own columns: {business} SAP business "
        f"columns plus {len(columns) - business} evidence columns. Read-only historical data."
    ))
    op.execute(f"COMMENT ON COLUMN {q}.company_code IS " + _literal(
        "The ME2K extract's company (6400 or 1885), from the package's company_code. "
        "The dataset scope filters on it."
    ))
    for name, _type, origin, sap, heading, p64, p18 in columns:
        if sap == "-":
            text = EVIDENCE_COMMENT[name]
        elif origin.startswith("source:"):
            text = (f"SAP field {sap}, read from the company 1885 extract (the package "
                    f"omits it). {('Heading in the archive: ' + heading + '. ') if heading else ''}"
                    f"Populated in 1885 rows: {p18:,}. NULL for 6400, whose extract has no "
                    "such column. Name: owner ruling 2026-12-09.")
        else:
            text = (f"SAP field {sap}. {heading}. Populated rows in the package: "
                    f"6400 {p64:,}, 1885 {p18:,}.")
        op.execute(f"COMMENT ON COLUMN {q}.{name} IS {_literal(text)}")


def upgrade() -> None:
    _refuse_if_any_rows()
    _create("me2k", COLUMNS, "purchase order items with an account assignment, "
            "companies 6400 and 1885 are rows")
    _create("me2k_unassigned_item", UNASSIGNED_COLUMNS,
            "company 1885 purchase order items without an account assignment, which the "
            "ME2K report excludes by design")


def downgrade() -> None:
    _refuse_if_any_rows()
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {SCHEMA}.{table}")
