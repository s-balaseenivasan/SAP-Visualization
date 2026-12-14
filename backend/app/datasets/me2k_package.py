"""ME2K's processed package, the 1885 source columns it omits, and the tables they go to.

Owner 2026-12-09: *"then start me2k import"*; after the source cross-check
(`docs/reports/me2k-1885-source-column-crosscheck-2026-12-09.md`) *"Keep all
populated columns"*; then the rulings on the name proposal
(`docs/reports/me2k-1885-name-proposal-2026-12-09.csv`):

    21 already approved - Accept      132 SAP standard names - Accept
    3 renamed fields - Accept with collision check
    80 customer-specific - Hold       4 uncertain - Hold
    3 zero-value - Provenance only

The peer verification session had BLOCKED ME2K over exactly those omitted
EKPO/EKKO/EKKN columns; the owner's decision above resolves the block.

TWO TABLES, ONE DATASET VERSION
-------------------------------
* `materials_management.me2k`: ME2K's report rows (purchase order items WITH an
  account assignment), both companies. 122 layout columns from the package under
  the names approved 2026-12-07, plus, for 1885 only, 51 EKPO/EKKO/EKKN columns the
  1885 extract carried and the package dropped (6400's extract has none).
* `materials_management.me2k_unassigned_item`: 1885's purchase order items WITHOUT
  an account assignment (ME2K excludes them by design; the extractor delivered them
  from EKKO/EKPO). 25 package columns plus 105 source columns.

One import of ME2K_1885 writes both tables under one dataset version, so publishing
that version publishes both. ME2K_6400 writes `me2k` only.

COLLISION RENAMES (measured, owner: "accept with collision check")
------------------------------------------------------------------
The layout's "Created on", "Net Value" and "Non-deductible" columns are the
ACCOUNT ASSIGNMENT fields EKKN-AEDAT, EKKN-NETWR and EKKN-NAVNW (equal in 3,705 of
3,705 rows each) and keep their approved names. The ITEM's own EKPO-AEDAT, -NETWR
and -NAVNW differ from them, so they are `item_changed_on_date`,
`item_net_order_value_amount` and `item_non_deductible_amount`, in both tables.
EKPO-TXZ01 is `item_table_short_text`: the package's `item_short_text` had its TABs
replaced by spaces; this column keeps the text exactly as delivered.

HELD AND PROVENANCE-ONLY FIELDS ARE NOT DROPPED
-----------------------------------------------
The 84 fields on hold and the 3 zero-value fields have no approved English name, so
they are not table columns (Q17). Their populated values are kept, verbatim, in
`unnamed_source_fields_json`, keyed by SAP table-field: provenance, never offered
as a business column. A later ruling can promote them without re-reading the source.

ACCOUNT-ASSIGNMENT VALUE vs ITEM VALUE (revision 0068, owner 2026-12-09)
------------------------------------------------------------------------
The layout's "Net Order Value" is EKKN-NETWR, the ACCOUNT ASSIGNMENT's net value:
0.00 in every 1885 row and in 619,262 of 6400's rows, as SAP exported it. 0068
renamed it `account_assignment_net_value_amount` and added two DERIVED columns,
`counted_item_net_value_amount` / `counted_item_net_value_basis` (see the
revision for the rule): the item's value, on ONE row per item so a split item is
never counted twice; SAP's EKPO-NETWR for 1885, quantity x net price / price unit
for 6400, NULL with a stated reason where it cannot be calculated. They are not in
`COLUMNS` (the importer does not read them from a file); `DERIVED_COLUMNS` lists
them and the importer computes them with `DERIVE_COUNTED_ITEM_NET_VALUE_SQL`.

TWO PACKAGE FAULTS, RECORDED NOT REPAIRED
-----------------------------------------
* Two 1885 rows (POs 41329504 and 41276629, item 20): a TAB in the source merged
  the cost centre into the vendor cell; the package stores "...Pvt Ltd 18851040" as
  the vendor and leaves the cost centre empty. `account_assignment_cost_center_code`
  (EKKN-KOSTL) holds 18851040 for both.
* Control characters in item texts were replaced by the package in 10,284 rows
  (`data_quality_notes` CTRL_CHAR_CLEANED). For 1885 the raw text is kept in
  `item_table_short_text`; for 6400 the original file holds it.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

SCHEMA: Final = "materials_management"
TABLE: Final = "me2k"
UNASSIGNED_TABLE: Final = "me2k_unassigned_item"
MAPPING_VERSION: Final = "me2k-package-plus-source-v1"

ASSIGNED_FILE: Final = "ME2K/data/me2k_account_assignment.csv"
ASSIGNED_SHA256: Final = "6f9c8deb0c33102f9b655f0d79d18b816cd4cf718f20cea3f67b929ea269c567"
ASSIGNED_FILE_ROWS: Final = 630_326
UNASSIGNED_FILE: Final = "ME2K/data/me2k_unassigned_po_item.csv"
UNASSIGNED_SHA256: Final = "3ebf335f21233a85a75a4a838693c7d5470ccb7ed506cdf694af51a98bac8a72"
UNASSIGNED_FILE_ROWS: Final = 5_014

#: The 1885 ORIGINAL extracts, keyed by the file name the package records in
#: `source_file_name`; the package row with `source_row_number` n is the source's
#: n-th data row (verified 8,719 of 8,719 by the cross-check, and re-checked by the
#: importer on document and item number for every row).
SOURCE_FILES: Final[dict[str, tuple[str, str]]] = {
    "ME2K_1885_Jul2009-Mar2021.csv": (
        "ME2K_1885/Jul2009-Mar2021/ME2K_1885_Jul2009-Mar2021.csv",
        "4d5815b0af9533dc5e075812d3a51a7502033deab5c814867933ad537fe53a23"),
    "ME2K_1885_Apr2021-Mar2024.csv": (
        "ME2K_1885/ME2K_1885_Apr2021-Mar2024.csv",
        "dbb5b66cf1254ba81d33aa3d90d8e637197122298a53943585642f117008e93d"),
    "ME2K_1885_Jul2009-Mar2021_items_without_account_assignment.csv": (
        "ME2K_1885/Jul2009-Mar2021/ME2K_1885_Jul2009-Mar2021_items_without_account_assignment.csv",
        "5ebf4adbebe374b03b6703e15c7ee22260cb5529c6dcfacf0a54145197ff1ee2"),
    "ME2K_1885_Apr2021-Mar2024_items_without_account_assignment.csv": (
        "ME2K_1885/ME2K_1885_Apr2021-Mar2024_items_without_account_assignment.csv",
        "a44b22da0a8f39e58bd9c49143e8f91583d0528e06aa429c67769404b1114fd2"),
}

#: (table column, type, origin, SAP field or "-", heading, populated 6400, populated 1885).
#: origin: a package column name; "source:TABLE-FIELD" for a column read from the 1885
#: original extract; "source:held" for the provenance JSON. Evidence columns carry "-".
#: ⚠ The same literals are in revision 0067; a test asserts they are identical.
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
    ('account_assignment_net_value_amount', 'numeric(23,2)', 'net_order_value', 'NETWR', 'Net Order Value', 626621, 3705),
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


#: 1-based position of each 1885-only column in the delivered 1885 extract (733 columns),
#: from `docs/reports/me2k-1885-source-columns-2026-12-09.tsv`.
SOURCE_POSITION: Final[dict[str, int]] = {
    'EKPO-AEDAT': 127,
    'EKPO-TXZ01': 128,
    'EKPO-IDNLF': 137,
    'EKPO-NETWR': 148,
    'EKPO-BRTWR': 149,
    'EKPO-PRSDR': 156,
    'EKPO-UEBTO': 162,
    'EKPO-ELIKZ': 169,
    'EKPO-EREKZ': 170,
    'EKPO-KZVBR': 173,
    'EKPO-WEPOS': 176,
    'EKPO-REPOS': 178,
    'EKPO-WEBRE': 179,
    'EKPO-NAVNW': 193,
    'EKPO-PRDAT': 195,
    'EKPO-EFFWR': 197,
    'EKPO-XOBLR': 198,
    'EKPO-ADRNR': 200,
    'EKPO-STAFO': 203,
    'EKPO-MEPRF': 225,
    'EKPO-STAPO': 237,
    'EKPO-DRUHR': 252,
    'EKPO-EBONF': 263,
    'EKPO-KZWI6': 281,
    'EKPO-J_1BMATUSE': 292,
    'EKPO-J_1BMATORG': 293,
    'EKPO-J_1BINDUST': 295,
    'EKPO-BONBA': 300,
    'EKPO-AFNAM': 316,
    'EKPO-TZONRC': 317,
    'EKPO-IPRKZ': 318,
    'EKPO-CCOMP': 323,
    'EKKO-ERNAM': 544,
    'EKKO-PINCR': 545,
    'EKKO-LPONR': 546,
    'EKKO-LIFNR': 547,
    'EKKO-SPRAS': 548,
    'EKKO-ZTERM': 549,
    'EKKO-ZBD1T': 550,
    'EKKO-WKURS': 558,
    'EKKO-IHREZ': 569,
    'EKKO-VERKF': 570,
    'EKKO-TELF1': 571,
    'EKKO-RESWK': 576,
    'EKKO-KNUMV': 580,
    'EKKO-KALSM': 581,
    'EKKO-LIFRE': 582,
    'EKKO-LANDS': 593,
    'EKKO-STCEG_L': 595,
    'EKKO-PROCSTAT': 601,
    'EKKN-KOSTL': 679,
}


#: Source fields with no approved name (owner: hold / provenance only). Kept verbatim
#: in `unnamed_source_fields_json`, never as columns.
HELD_FIELDS: Final[tuple[str, ...]] = (
    'EKPO-J_1BNBM',
    'EKPO-ZZNORMT',
    'EKPO-ZZMAIL',
    'EKKN-AA_FINAL_QTY_F',
    'EKKN-MENGE_F',
)
UNASSIGNED_HELD_FIELDS: Final[tuple[str, ...]] = (
    'EKPO-GNETWR',
    'EKPO-DRUNR',
    'EKPO-CQU_SAR',
    'EKPO-ZZESTADO',
    'EKPO-ZZVERSION',
    'EKPO-ZZIND_PLANO1',
    'EKPO-ZZPLANO1',
    'EKPO-ZZVERPLANO1',
    'EKPO-ZZIND_PLANO2',
    'EKPO-ZZPLANO2',
    'EKPO-ZZVERPLANO2',
    'EKPO-ZZIND_ESPEC1',
    'EKPO-ZZESPECIFICA1',
    'EKPO-ZZVERSESP1',
    'EKPO-ZZIND_ESPEC2',
    'EKPO-ZZESPECIFICA2',
    'EKPO-ZZVERSESP2',
    'EKPO-ZZIND_ESPEC3',
    'EKPO-ZZESPECIFICA3',
    'EKPO-ZZVERSESP3',
    'EKPO-ZZIND_ESPEC4',
    'EKPO-ZZESPECIFICA4',
    'EKPO-ZZVERSESP4',
    'EKPO-ZZIND_ESPEC5',
    'EKPO-ZZESPECIFICA5',
    'EKPO-ZZVERSESP5',
    'EKPO-ZZIND_ESPEC6',
    'EKPO-ZZESPECIFICA6',
    'EKPO-ZZVERSESP6',
    'EKPO-ZZIND_ESPEC7',
    'EKPO-ZZESPECIFICA7',
    'EKPO-ZZVERSESP7',
    'EKPO-ZZIND_ESPEC8',
    'EKPO-ZZESPECIFICA8',
    'EKPO-ZZVERSESP8',
    'EKPO-ZZIND_ESPEC9',
    'EKPO-ZZESPECIFICA9',
    'EKPO-ZZVERSESP9',
    'EKPO-ZZIND_ESPEC10',
    'EKPO-ZZESPECIFICA10',
    'EKPO-ZZVERSESP10',
    'EKPO-ESTADO',
    'EKPO-VERSION',
    'EKPO-IND_PLANO1',
    'EKPO-PLANO1',
    'EKPO-VERPLANO1',
    'EKPO-IND_PLANO2',
    'EKPO-PLANO2',
    'EKPO-VERPLANO2',
    'EKPO-IND_ESPECIFICA1',
    'EKPO-ESPECIFICA1',
    'EKPO-VERSESP1',
    'EKPO-IND_ESPECIFICA2',
    'EKPO-ESPECIFICA2',
    'EKPO-VERSESP2',
    'EKPO-IND_ESPECIFICA3',
    'EKPO-ESPECIFICA3',
    'EKPO-VERSESP3',
    'EKPO-IND_ESPECIFICA4',
    'EKPO-ESPECIFICA4',
    'EKPO-VERSESP4',
    'EKPO-IND_ESPECIFICA5',
    'EKPO-ESPECIFICA5',
    'EKPO-VERSESP5',
    'EKPO-IND_ESPECIFICA6',
    'EKPO-ESPECIFICA6',
    'EKPO-VERSESP6',
    'EKPO-IND_ESPECIFICA7',
    'EKPO-ESPECIFICA7',
    'EKPO-VERSESP7',
    'EKPO-IND_ESPECIFICA8',
    'EKPO-ESPECIFICA8',
    'EKPO-VERSESP8',
    'EKPO-IND_ESPECIFICA9',
    'EKPO-ESPECIFICA9',
    'EKPO-VERSESP9',
    'EKPO-IND_ESPECIFICA10',
    'EKPO-ESPECIFICA10',
    'EKPO-VERSESP10',
    'EKPO-ZZNORMT',
    'EKPO-AERO_EQUI',
    'EKPO-ZZDISTANCIA',
)

#: Package columns deliberately not stored, with the reason.
NOT_STORED: Final[dict[str, str]] = {
    "id": "a per-file row counter; source_file_name + source_row_number identify the row",
    "created_at": "the package build timestamp, not SAP data",
    "company_code": "fills the spine company_code",
}
#: Package columns that must be empty in every row: purchase_order_history_icon is
#: ICON_PO_HIST, ALV markup, empty in all 630,326 rows; stored, and checked empty.
MUST_BE_EMPTY: Final = ("po_history_status_icon",)
COMPANY_COLUMN: Final = "company_code"


#: Revision 0068's derived columns on `me2k`: computed in the database, never read
#: from a file.
DERIVED_COLUMNS: Final[tuple[str, ...]] = (
    "counted_item_net_value_amount",
    "counted_item_net_value_basis",
    # Revision 0069: "Vendor/supplying plant" split by the cell's own shape.
    "vendor_code_and_name",
    "supplying_plant_code_and_name",
)
COUNTED_AMOUNT_COLUMN: Final = "counted_item_net_value_amount"
COUNTED_BASIS_COLUMN: Final = "counted_item_net_value_basis"
#: Bases that carry a value; every other basis has a NULL value (a CHECK enforces it).
COUNTED_VALUE_BASES: Final = ("SAP_ITEM_NET_VALUE", "CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT")

#: ⚠ Equal to revision 0068's DERIVE_SQL (test-pinned). /*VERSION*/ is replaced by a
#: bound `AND dataset_version_id = %s` when the importer runs it for one load.
DERIVE_COUNTED_ITEM_NET_VALUE_SQL: Final = """
UPDATE materials_management.me2k t
SET counted_item_net_value_amount = d.amount,
    counted_item_net_value_basis = d.basis
FROM (
    SELECT fact_id,
        CASE
            WHEN rn > 1 THEN NULL
            WHEN item_net_order_value_amount IS NOT NULL THEN item_net_order_value_amount
            WHEN price_unit IS NULL OR price_unit = 0 THEN NULL
            WHEN order_price_unit IS DISTINCT FROM order_unit_of_measure THEN NULL
            WHEN order_quantity IS NULL OR net_price_amount IS NULL THEN NULL
            ELSE round(order_quantity * net_price_amount / price_unit, 2)
        END AS amount,
        CASE
            WHEN rn > 1 THEN 'COUNTED_ON_ANOTHER_ROW_OF_ITEM'
            WHEN item_net_order_value_amount IS NOT NULL THEN 'SAP_ITEM_NET_VALUE'
            WHEN price_unit IS NULL OR price_unit = 0 THEN 'NOT_CALCULATED_NO_PRICE_UNIT'
            WHEN order_price_unit IS DISTINCT FROM order_unit_of_measure
                THEN 'NOT_CALCULATED_PRICE_UNIT_DIFFERS'
            WHEN order_quantity IS NULL OR net_price_amount IS NULL
                THEN 'NOT_CALCULATED_MISSING_INPUT'
            ELSE 'CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT'
        END AS basis
    FROM (
        SELECT e.*, row_number() OVER (
            PARTITION BY dataset_version_id, purchasing_document_number,
                         purchasing_document_item
            ORDER BY account_assignment_sequence_number NULLS LAST,
                     source_record_number, fact_id
        ) AS rn
        FROM materials_management.me2k e
        WHERE true /*VERSION*/
    ) ranked
) d
WHERE t.fact_id = d.fact_id
"""

#: ⚠ Equal to revision 0069's DERIVE_SQL (test-pinned).
DERIVE_PARTY_SQL: Final = """
UPDATE materials_management.me2k
SET vendor_code_and_name = CASE
        WHEN vendor_or_supplying_plant IS NULL OR vendor_or_supplying_plant = '' THEN NULL
        WHEN vendor_or_supplying_plant ~ '^[0-9]{4} ' THEN NULL
        ELSE vendor_or_supplying_plant
    END,
    supplying_plant_code_and_name = CASE
        WHEN vendor_or_supplying_plant ~ '^[0-9]{4} ' THEN vendor_or_supplying_plant
        ELSE NULL
    END
WHERE true /*VERSION*/
"""

#: Every derivation the importer runs on a new load, in revision order.
DERIVE_SQLS: Final[tuple[str, ...]] = (DERIVE_COUNTED_ITEM_NET_VALUE_SQL, DERIVE_PARTY_SQL)


def _of(columns: tuple[tuple[str, str, str, str, str, int, int], ...]) -> dict[str, str]:
    return {c[0]: c[1] for c in columns}


TYPE_OF: Final = _of(COLUMNS)
UNASSIGNED_TYPE_OF: Final = _of(UNASSIGNED_COLUMNS)
BUSINESS_COLUMNS: Final[tuple[str, ...]] = tuple(c[0] for c in COLUMNS if c[3] != "-")
UNASSIGNED_BUSINESS_COLUMNS: Final[tuple[str, ...]] = tuple(
    c[0] for c in UNASSIGNED_COLUMNS if c[3] != "-"
)


@dataclass(frozen=True)
class Me2kDataset:
    """One ME2K dataset and its reconciliation targets.

    The targets were measured 2026-12-09 from the ORIGINAL SAP extracts, never from
    the package: 6400 from `ME2K_6400/ME2K_6400_2009-07-01_2024-03-31.csv` (its
    net order value equals SAP's own workbook totals, `purchasing_sources.ME2K_6400`),
    1885 from the four `ME2K_1885` extracts. RMB is counted as CNY (Q19).
    """

    dataset_id: str
    company_code: str
    assigned_rows: int
    #: sum(account_assignment_net_value_amount) per currency: the layout's "Net Order
    #: Value", which is EKKN-NETWR (renamed by 0068).
    net_order_value: Mapping[str, Decimal]
    value_still_to_deliver: Mapping[str, Decimal]
    value_still_to_invoice: Mapping[str, Decimal]
    order_quantity: Decimal
    rmb_rows: int
    unassigned_rows: int = 0
    #: sum(item_net_order_value_amount) per currency over the unassigned items.
    unassigned_item_net_value: Mapping[str, Decimal] = field(default_factory=dict)
    unassigned_order_quantity: Decimal = Decimal("0")
    #: sum(counted_item_net_value_amount) per currency, and the rows per basis
    #: (revision 0068). Computed INDEPENDENTLY from the original extracts, not from
    #: the table.
    counted_item_net_value: Mapping[str, Decimal] = field(default_factory=dict)
    counted_basis_rows: Mapping[str, int] = field(default_factory=dict)
    #: Rows whose "Vendor/supplying plant" cell is a vendor / a supplying plant
    #: (revision 0069), counted from the ORIGINAL extract.
    vendor_rows: int = 0
    supplying_plant_rows: int = 0
    t_code: str = "ME2K"
    source_system: str = "SAP-ECC"
    #: The amount `net_order_value` totals are measured on, and its currency.
    reconciled_amount_column: str = "account_assignment_net_value_amount"
    currency_column: str = "document_currency_code"


def _d(**totals: str) -> dict[str, Decimal]:
    return {k: Decimal(v) for k, v in totals.items()}


_ZERO6400: Final[dict[str, str]] = {"JPY": "0", "CHF": "0.00", "LKR": "0.00", "SGD": "0.00", "DKK": "0.00"}

ME2K_DATASETS: Final[tuple[Me2kDataset, ...]] = (
    Me2kDataset(
        dataset_id="ME2K_6400",
        company_code="6400",
        assigned_rows=626_621,
        net_order_value=_d(EUR="1066340.20", INR="10630800935.46", USD="9459739.98",
                           CNY="0.00", GBP="0.00", **_ZERO6400),
        value_still_to_deliver=_d(EUR="3509135.25", INR="5020247470.57", USD="756171.24",
                                  CNY="2198628.05", GBP="2261.00", **_ZERO6400),
        value_still_to_invoice=_d(EUR="3993212.45", INR="5018802563.98", USD="858835.56",
                                  CNY="2217627.21", GBP="2261.00", **_ZERO6400),
        order_quantity=Decimal("889582273.050"),
        rmb_rows=342,
        counted_item_net_value=_d(
            CHF="61200.00", CNY="75087063.95", DKK="152799.89", EUR="195727412.66",
            GBP="10850.27", INR="200052506005.92", JPY="27118687.00", LKR="1220000.00",
            SGD="143037.20", USD="163377008.30"),
        counted_basis_rows={
            "CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT": 614_966,
            "NOT_CALCULATED_NO_PRICE_UNIT": 10_744,
            "NOT_CALCULATED_PRICE_UNIT_DIFFERS": 672,
            "COUNTED_ON_ANOTHER_ROW_OF_ITEM": 239,
        },
        vendor_rows=615_875,
        supplying_plant_rows=10_746,
    ),
    Me2kDataset(
        dataset_id="ME2K_1885",
        company_code="1885",
        assigned_rows=3_705,
        net_order_value=_d(LKR="0.00", USD="0.00", INR="0.00", EUR="0.00"),
        value_still_to_deliver=_d(LKR="11281095.77", USD="24090.16", INR="0.00", EUR="0.00"),
        value_still_to_invoice=_d(LKR="13931870.36", USD="24690.16", INR="23134.00", EUR="0.00"),
        order_quantity=Decimal("13053397.102"),
        rmb_rows=0,
        unassigned_rows=5_014,
        unassigned_item_net_value=_d(EUR="2896637.13", INR="14556754.84", USD="87773.11",
                                     LKR="45534507.53"),
        unassigned_order_quantity=Decimal("153967.010"),
        counted_item_net_value=_d(EUR="25393.21", INR="4669291.75", LKR="1006650778.66",
                                  USD="1366369.83"),
        counted_basis_rows={"SAP_ITEM_NET_VALUE": 3_705},
        vendor_rows=3_705,
        supplying_plant_rows=0,
    ),
)


def by_id(dataset_id: str) -> Me2kDataset:
    for d in ME2K_DATASETS:
        if d.dataset_id == dataset_id:
            return d
    raise KeyError(f"{dataset_id!r} is not an ME2K dataset")
