"""ME2J_1885 and ME2J_6400 - purchasing documents per project, every value measured.

⚠ NOT EXECUTABLE. Neither dataset is in `EXECUTABLE_PURCHASING_DATASETS`; the owner's
decision is held in `docs/reports/overnight-holds-2026-12-07.md` (ME2J-3). This module exists
so that, once approved, the import is a single named command - not so that it can run now.

ONE DATA SHAPE, ONE TABLE, ONE VOCABULARY
----------------------------------------
ME2J and ME2K are the same SAP report (RM06EKPS). Measured by SAP technical name: ME2J's
122 fields and ME2K's 122 fields are IDENTICAL sets, and 121 of 122 already carried the same
proposed English name. So ME2J loads ME2K's table, `purchasing.document_item`, under ME2K's
OWNER-APPROVED names - the one difference being `VENDOR_NAME`, which the processed package
called `vendor_account_name` and ME2K's approved name is `vendor_name`.

THE ORIGINALS ARE READ, NOT THE PROCESSED PACKAGE
-------------------------------------------------
`Data/ME2J`'s 1885 file has 20 columns SHIFTED BY ONE in all 2,066 rows (vendor names in
`issuing_storage_location`, 587 tax codes lost, ...): its README assumed 1885's column order is
6400's, and SAP's 1885 list has `ZEKKN` at 82, not 63. Reading SAP's original avoids it.

  * ME2J_6400 - `ME2J_final_dataset.csv`, header cells carry the technical name
    (`Document Date (BEDAT)`), all 126 unique, so the map is keyed on the RAW header cell.
    Verified against SAP's raw list lines: 372,099 of 372,099 records equal cell for cell
    (`scripts/me2j_verify_raw_cells.py`), 10,225 of them via the extractor's TAB-in-text repair,
    each proven unique.
  * ME2J_1885 - the delivered CSV is LABEL-ONLY with duplicate labels (`Item`, `I`, ...), so a
    header-keyed map cannot bind it and a 1-BASED POSITION MAP is used. `validate_layout`
    returns INCOMPATIBLE only because the extractor appended one column (124,
    `Check: document date in period`) that `Columns.xlsx` does not list; on positions 1..123 the
    delivered headings equal `Columns.xlsx` 123/123 and the `Lines filled` counts agree
    123/123. The `.xlsx` delivery equals the `.csv` in every cell.

NO SAP AMOUNT TOTAL EXISTS - THE MONEY VERDICT IS `NOT_MEASURED`, BY DESIGN
---------------------------------------------------------------------------
SAP's ME2J lists total only OFZMG and KTMGR, and all 750 of those totals are ZERO. No control
total covers any amount, so `expected_currency_totals` is `None`. An empty dict would be
WRONG: the engine would compare every currency against zero and report AMOUNT_DIFFERENCE on a
correct load. Fidelity of the amounts rests on the cell-level evidence above.
"""
from __future__ import annotations

from typing import Any, Final

from app.datasets.purchasing_sources import ME2K_6400, PurchasingDataset
from app.importer.conversion import DateForm

COLUMN_MAP_6400: Final[dict[str, str]] = {
    'Document Date (BEDAT)': 'purchase_order_date',
    'Purchasing Document (EBELN)': 'purchasing_document_number',
    'Created on (AEDAT)': 'created_on_date',
    'Vendor/supplying plant (SUPERFIELD)': 'vendor_or_supplying_plant',
    'Asset (ANLN1)': 'asset_number',
    'Subnumber (ANLN2)': 'asset_subnumber',
    'Short Text (TXZ01)': 'item_short_text',
    'Order Quantity (MENGE)': 'order_quantity',
    'Order Unit (MEINS)': 'order_unit_of_measure',
    'Order Price Unit (BPRME)': 'order_price_unit',
    'Price Unit (PEINH)': 'price_unit',
    'Net price (NETPR)': 'net_price_amount',
    'Net Order Value (NETWR)': 'net_order_value_amount',
    'Currency (WAERS)': 'document_currency_code',
    'Total open value (OFZWT)': 'total_open_value_amount',
    'Still to be delivered (qty) (MGLIEF)': 'quantity_still_to_deliver',
    'Still to be delivered (value) (WTLIEF)': 'value_still_to_deliver',
    'Still to be invoiced (qty) (MGINV)': 'quantity_still_to_invoice',
    'Still to be invoiced (val.) (WTINV)': 'value_still_to_invoice',
    'Item (EBELP)': 'purchasing_document_item',
    'Order (AUFNR)': 'order_number',
    'WBS Element (PS_PSP_PNR)': 'wbs_element_internal_id',
    'Purch. Organization (EKORG)': 'purchasing_organization_code',
    'Purchasing Group (EKGRP)': 'purchasing_group_code',
    'Material (EMATN)': 'material_code',
    'Material Group (MATKL)': 'material_group_code',
    'PO history/release documentation (ICON_PO_HIST)': 'purchase_order_history_icon',
    'Deletion Indicator (LOEKZ)': 'deletion_indicator_item',
    'Goods recipient (WEMPF)': 'goods_recipient',
    'Unloading Point (ABLAD)': 'unloading_point',
    'Profit Center (PRCTR)': 'profit_center',
    'Land (SGRNR)': 'land',
    'Rental Unit (SMENR)': 'rental_unit',
    'Cost Center (KOSTL)': 'cost_center',
    'Lease-Out (SMIVE)': 'lease_out',
    'Purchasing Doc. Type (BSART)': 'purchasing_document_type',
    'Purch. Doc. Category (BSTYP)': 'purchasing_document_category',
    'Item Category (PSTYP)': 'item_category_purchasing',
    'Item Category (EPSTP)': 'item_category_external',
    'Acct Assignment Cat. (KNTTP)': 'account_assignment_category',
    'Req. Tracking Number (BEDNR)': 'requirement_tracking_number',
    'Plant (WERKS)': 'plant_code',
    'Storage Location (LGORT)': 'storage_location_code',
    'Quantity in SKU (LAGMG)': 'quantity_in_stockkeeping_unit',
    'Stockkeeping unit (LMEIN)': 'stockkeeping_unit',
    'Outline Agreement (KONNR)': 'outline_agreement_number',
    'Principal Agmt Item (KTPNR)': 'principal_agreement_item',
    'Target Val. (Header) (KTWRT)': 'target_value_header_amount',
    'Open value (KTWTO)': 'open_value_amount',
    'Released value (KTWTR)': 'released_value_amount',
    'Target Quantity (KTMNG)': 'target_quantity',
    'Open Target Quantity (OFZMG)': 'open_target_quantity',
    'Qty Released to Date (KTMGR)': 'quantity_released_to_date',
    'Validity Per. Start (KDATB)': 'validity_period_start_date',
    'Validity Period End (KDATE)': 'validity_period_end_date',
    'Quotation Deadline (AGDAT)': 'quotation_deadline_date',
    'RFQ status (STATU)': 'rfq_status',
    'Collective Number (SUBMI)': 'collective_number',
    'No. of Positions (AZPOS)': 'number_of_positions',
    'Control indicator (BSAKZ)': 'control_indicator',
    'Purchasing Info Rec. (INFNR)': 'purchasing_info_record',
    'Seq. No. of Account Assgt (ZEKKN)': 'account_assignment_sequence_number',
    'Package number (PACKNO)': 'package_number',
    'Release group (FRGGR)': 'release_group',
    'Release Strategy (FRGSX)': 'release_strategy',
    'Release status (FRGZU)': 'release_status',
    'Release indicator (FRGKE)': 'release_indicator',
    'Issuing Storage Loc. (RESLO)': 'issuing_storage_location',
    'Name of Vendor (VENDOR_NAME)': 'vendor_name',
    'Tax code (MWSKZ)': 'tax_code',
    'Tax Jurisdiction (TXJCD)': 'tax_jurisdiction_code',
    'Incomplete (MEMORY)': 'incomplete_indicator',
    'Notified Quantity (LAMNG)': 'notified_quantity',
    'Stock Segment (SGT_SCAT)': 'stock_segment',
    'Requirement Segment (SGT_RCAT)': 'requirement_segment',
    'Configurable Item Number (EXLIN)': 'configurable_item_number',
    'External Sort Number (EXSNR)': 'external_sort_number',
    'Ext.Hierarchy Category (EHTYP)': 'external_hierarchy_category',
    'Requirement Urgency (PRIO_URG)': 'requirement_urgency',
    'Reqmt Priority (PRIO_REQ)': 'requirement_priority',
    'Smart Number (LONGNUM)': 'smart_number',
    'Acc. assgt quantity (KNTMG)': 'account_assignment_quantity',
    'SD Document (VBELN)': 'sales_document_number',
    'Item (VBELP)': 'sales_document_item',
    'Schedule Line Number (VETEN)': 'schedule_line_number',
    'Network (NPLNR)': 'network_number',
    'Operation/Activity (VORNR)': 'operation_activity',
    'Deletion Indicator (LOEKZ_K)': 'deletion_indicator_account_assignment',
    'Distribution (%) (VPROZ)': 'distribution_percentage',
    'G/L Account (SAKTO)': 'gl_account_code',
    'Business Area (GSBER)': 'business_area_code',
    'Controlling Area (KOKRS)': 'controlling_area_code',
    'Profitab. Segmt No. (PAOBJNR)': 'profitability_segment_number',
    'Opertn task list no. (AUFPL)': 'routing_number',
    'Real Estate Key (IMKEY)': 'real_estate_key',
    'Counter (APLZL)': 'counter_routing',
    'Partner (VPTNR)': 'partner',
    'Commitment Item (FIPOS)': 'commitment_item',
    'Recovery Indicator (RECID)': 'recovery_indicator',
    'Funds Center (FISTL)': 'funds_center',
    'Fund (GEBER)': 'fund',
    'Grant (GRANT_NBR)': 'grant_number',
    'Functional Area (FKBER)': 'functional_area',
    'Reference Date (DABRZ)': 'reference_date',
    'Opertn task list no. (AUFPL_ORD)': 'routing_number_order',
    'Counter (APLZL_ORD)': 'counter_routing_order',
    'Non-deductible (NAVNW)': 'non_deductible_amount',
    'Activity Type (LSTAR)': 'activity_type',
    'Business Process (PRZNR)': 'business_process',
    'Earmarked Funds (KBLNR)': 'earmarked_funds',
    'Document item (KBLPOS)': 'document_item',
    'Business Entity (SWENR)': 'business_entity',
    'Building (SGENR)': 'building',
    'Service Charge Key (SNKSL)': 'service_charge_key',
    'Settlement Unit (SEMPSL)': 'settlement_unit',
    'Management Contract (SVWNR)': 'management_contract',
    'Contract Number (RECNNR)': 'contract_number',
    'Correction items (SBERI)': 'correction_items',
    'Correction Object (TCNO)': 'correction_object',
    'WBS element (PSP_PNR)': 'wbs_element_code',
    'Change ID (SRV_UPDKZ)': 'change_id',
    'Budget Period (BUDGET_PD)': 'budget_period',
}
POSITION_MAP_1885: Final[dict[int, str]] = {
    2: 'purchase_order_date',  # Doc. Date / BEDAT
    3: 'purchasing_document_number',  # Purch.Doc. / EBELN
    4: 'created_on_date',  # On / AEDAT
    5: 'vendor_or_supplying_plant',  # Vendor/supplying plant / SUPERFIELD
    6: 'asset_number',  # Asset / ANLN1
    7: 'asset_subnumber',  # SNo. / ANLN2
    8: 'item_short_text',  # Short Text / TXZ01
    9: 'order_quantity',  # Quantity / MENGE
    10: 'order_unit_of_measure',  # OUn / MEINS
    11: 'order_price_unit',  # OPU / BPRME
    12: 'price_unit',  # Per / PEINH
    13: 'net_price_amount',  # Net price / NETPR
    14: 'net_order_value_amount',  # Net Value / NETWR
    15: 'document_currency_code',  # Crcy / WAERS
    16: 'total_open_value_amount',  # TotOpenVal / OFZWT
    17: 'quantity_still_to_deliver',  # To be del. / MGLIEF
    18: 'value_still_to_deliver',  # To be del. / WTLIEF
    19: 'quantity_still_to_invoice',  # To be inv. / MGINV
    20: 'value_still_to_invoice',  # To be inv. / WTINV
    21: 'purchasing_document_item',  # Item / EBELP
    22: 'order_number',  # Order / AUFNR
    23: 'wbs_element_internal_id',  # WBS Element / PS_PSP_PNR
    24: 'purchasing_organization_code',  # POrg / EKORG
    25: 'purchasing_group_code',  # PGr / EKGRP
    26: 'material_code',  # Material / EMATN
    27: 'material_group_code',  # Matl Group / MATKL
    28: 'purchase_order_history_icon',  # POH / ICON_PO_HIST
    29: 'deletion_indicator_item',  # D / LOEKZ
    30: 'goods_recipient',  # Recipient / WEMPF
    31: 'unloading_point',  # Unl. Point / ABLAD
    32: 'profit_center',  # Profit Ctr / PRCTR
    33: 'land',  # Land / SGRNR
    34: 'rental_unit',  # RU / SMENR
    35: 'cost_center',  # Cost Ctr / KOSTL
    36: 'lease_out',  # Lease-Out / SMIVE
    37: 'purchasing_document_type',  # Type / BSART
    38: 'purchasing_document_category',  # Cat / BSTYP
    39: 'item_category_purchasing',  # I / PSTYP
    40: 'item_category_external',  # I / EPSTP
    41: 'account_assignment_category',  # A / KNTTP
    42: 'requirement_tracking_number',  # TrackingNo / BEDNR
    43: 'plant_code',  # Plnt / WERKS
    44: 'storage_location_code',  # SLoc / LGORT
    45: 'quantity_in_stockkeeping_unit',  # Quantity / LAGMG
    46: 'stockkeeping_unit',  # SKU / LMEIN
    47: 'outline_agreement_number',  # Agmt / KONNR
    48: 'principal_agreement_item',  # Item / KTPNR
    49: 'target_value_header_amount',  # Targ. Val. / KTWRT
    50: 'open_value_amount',  # Open value / KTWTO
    51: 'released_value_amount',  # Rel. value / KTWTR
    52: 'target_quantity',  # Quantity / KTMNG
    53: 'open_target_quantity',  # OpenTgtQty / OFZMG
    54: 'quantity_released_to_date',  # Rel. Qty / KTMGR
    55: 'validity_period_start_date',  # VP Start / KDATB
    56: 'validity_period_end_date',  # VPer.End / KDATE
    57: 'quotation_deadline_date',  # QuotDdln / AGDAT
    58: 'rfq_status',  # S / STATU
    59: 'collective_number',  # Coll. No. / SUBMI
    60: 'number_of_positions',  # Number / AZPOS
    61: 'control_indicator',  # Ctl / BSAKZ
    62: 'purchasing_info_record',  # Info Rec. / INFNR
    63: 'package_number',  # Number / PACKNO
    64: 'release_group',  # Grp / FRGGR
    65: 'release_strategy',  # Strat / FRGSX
    66: 'release_status',  # Rel.stat / FRGZU
    67: 'release_indicator',  # Rel / FRGKE
    68: 'issuing_storage_location',  # IStLoc / RESLO
    69: 'vendor_name',  # Name of Vendor / VENDOR_NAME
    70: 'tax_code',  # Tx / MWSKZ
    71: 'tax_jurisdiction_code',  # Tax Jur. / TXJCD
    72: 'incomplete_indicator',  # I / MEMORY
    73: 'notified_quantity',  # Notified / LAMNG
    74: 'stock_segment',  # Stk Seg. / SGT_SCAT
    75: 'requirement_segment',  # Req. Seg. / SGT_RCAT
    76: 'configurable_item_number',  # ConfItemNo / EXLIN
    77: 'external_sort_number',  # Sort No. / EXSNR
    78: 'external_hierarchy_category',  # Ext.H Cat. / EHTYP
    79: 'requirement_urgency',  # RU / PRIO_URG
    80: 'requirement_priority',  # ReqmtPrio. / PRIO_REQ
    81: 'smart_number',  # Smart No. / LONGNUM
    82: 'account_assignment_sequence_number',  # SAA / ZEKKN
    83: 'account_assignment_quantity',  # AA qty / KNTMG
    84: 'sales_document_number',  # SD Doc. / VBELN
    85: 'sales_document_item',  # Item / VBELP
    86: 'schedule_line_number',  # SLNo / VETEN
    87: 'network_number',  # Network / NPLNR
    88: 'operation_activity',  # OpAc / VORNR
    89: 'deletion_indicator_account_assignment',  # D / LOEKZ_K
    90: 'distribution_percentage',  # Percent / VPROZ
    91: 'gl_account_code',  # G/L Acct / SAKTO
    92: 'business_area_code',  # BusA / GSBER
    93: 'controlling_area_code',  # COAr / KOKRS
    94: 'profitability_segment_number',  # Prof. Seg. / PAOBJNR
    95: 'routing_number',  # Plan no. / AUFPL
    96: 'real_estate_key',  # RE Key / IMKEY
    97: 'counter_routing',  # Counter / APLZL
    98: 'partner',  # Partner / VPTNR
    99: 'commitment_item',  # Cmmt Item / FIPOS
    100: 'recovery_indicator',  # RI / RECID
    101: 'funds_center',  # Funds Ctr / FISTL
    102: 'fund',  # Fund / GEBER
    103: 'grant_number',  # Grant / GRANT_NBR
    104: 'functional_area',  # Func. Area / FKBER
    105: 'reference_date',  # Ref. Date / DABRZ
    106: 'routing_number_order',  # Plan no. / AUFPL_ORD
    107: 'counter_routing_order',  # Counter / APLZL_ORD
    108: 'non_deductible_amount',  # Non-deductible / NAVNW
    109: 'activity_type',  # ActTyp / LSTAR
    110: 'business_process',  # BusProcess / PRZNR
    111: 'earmarked_funds',  # Earm. Fnds / KBLNR
    112: 'document_item',  # Itm / KBLPOS
    113: 'business_entity',  # BE / SWENR
    114: 'building',  # Building / SGENR
    115: 'service_charge_key',  # SCK / SNKSL
    116: 'settlement_unit',  # SU / SEMPSL
    117: 'management_contract',  # Mgmt Cntr. / SVWNR
    118: 'contract_number',  # Contr. No. / RECNNR
    119: 'correction_items',  # CorrItms / SBERI
    120: 'correction_object',  # Corr.Obj. / TCNO
    121: 'wbs_element_code',  # WBS element / PSP_PNR
    122: 'change_id',  # Change ID / SRV_UPDKZ
    123: 'budget_period',  # BP / BUDGET_PD
}

_COMMON: Final[dict[str, Any]] = {
    "t_code": "ME2J",
    "source_system": ME2K_6400.source_system,
    "thousands_separator": ",",
    "currency_column": "document_currency_code",
    # ME2J keeps its own name for NETWR; only ME2K's column was renamed (0068).
    "amount_columns": tuple(
        "net_order_value_amount" if c == "account_assignment_net_value_amount" else c
        for c in ME2K_6400.amount_columns
    ),
    "quantity_columns": ME2K_6400.quantity_columns,
    "date_columns": ME2K_6400.date_columns,
    "expected_currency_totals": None,
    "empty_in_every_row": (),
    "module": "purchasing",
    "target_schema": "purchasing",
    "target_table": "document_item",
    "proposed_mapping_version": "purchasing-me2j-proposed-v1",
}

ME2J_6400: Final = PurchasingDataset(
    dataset_id="ME2J_6400",
    company_code="6400",
    relative_path=(
        "ME2J_6400/ME2J_6400/ME2J_6400_20090701_20240331/deliverables/csv/ME2J_final_dataset.csv"
    ),
    expected_columns=126,
    column_map=COLUMN_MAP_6400,
    position_map=None,
    date_form=DateForm.DD_DOT_MM_YYYY,
    additional_date_forms=(),
    measured_rows=372_099,
    dropped_positions={
        1: "Row no. - the extractor's row counter, not a SAP field",
        124: "Project group - the extractor's project-group query, not a SAP field",
        125: "Duplicate status - the extractor's duplicate classification (0 duplicates)",
        126: "Checks - the extractor's per-row check result, not a SAP field",
    },
    title="Purchasing Documents per Project (ME2J), company 6400",
    **_COMMON,
)

ME2J_1885: Final = PurchasingDataset(
    dataset_id="ME2J_1885",
    company_code="1885",
    relative_path="ME2J_1885/1_Purchasing_documents_per_project_1885.csv",
    expected_columns=124,
    column_map={},
    position_map=POSITION_MAP_1885,
    date_form=DateForm.MM_DD_YYYY,
    additional_date_forms=(),
    measured_rows=2_066,
    dropped_positions={
        1: "Column 2 (_COLUMN_2) - an empty ALV spacer, empty in all 2,066 rows",
        124: "Check: document date in period - the extractor's check, not a SAP field",
    },
    title="Purchasing Documents per Project (ME2J), company 1885",
    **_COMMON,
)

ME2J_DATASETS: Final = (ME2J_1885, ME2J_6400)
