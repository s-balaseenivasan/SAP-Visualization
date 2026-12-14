"""ME2J's processed package and the table it is stored in.

Owner 2026-12-09: *"next start me2j"*, then *"all verfication is done by another
session now only import process data"*. So this imports `Data/ME2J` (the processed
package) as delivered; the originals are not re-read here.

TWO FILES, TWO DATASETS
-----------------------
`Data/ME2J/data/1885/me2j_1885_2012-03_to_2024-03.csv` (2,066 rows) and
`Data/ME2J/data/6400/me2j_6400_2009-07_to_2024-03.csv` (372,099 rows), each refused
unless its sha256 is the one the package's own `me2j_validation_summary.csv`
records. 131 columns, no BOM, every row 131 wide (measured 2026-12-09).

NAMES AND TYPES: ME2K's, ONE STANDARD
-------------------------------------
ME2J's 122 SAP fields are exactly ME2K's layout fields. Each keeps the name ME2K
uses for that SAP field (Q17: one name per field across T-Codes), so the package's
`net_order_value_amount` is `account_assignment_net_value_amount` (NETWR on an
account-assignment row, EKKN-NETWR; revision 0068) and `vendor_account_name` is
`vendor_name`. Types are ME2K's too: profiled over both files, every value fits
(max length within each varchar, every integer column integral, 0 stray whitespace).

DERIVED COLUMNS: ME2K's RULES
-----------------------------
As for ME2K (owner rulings 2026-12-09, revisions 0068 and 0069):
`counted_item_net_value_amount`/`_basis` (the item's value on ONE row per item,
quantity x net price / price unit - ME2J has no SAP item net value; 126 split items
of 6400 repeat their full quantity on 365 rows) and `vendor_code_and_name` /
`supplying_plant_code_and_name` (24 plant cells, all on ZUB/ZUBX).

WHAT IS NOT STORED
------------------
`company_code` fills the spine. `t_code`, `dataset_id` and `extraction_run_id` are
constant per file (ME2J, the dataset id, Jul2009-Mar2024); the importer REFUSES a
row with any other value, so nothing is lost by not repeating them.
ICON_PO_HIST (`purchase_order_history_icon`) is empty in every row and is stored.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

SCHEMA: Final = "materials_management"
TABLE: Final = "me2j"
MAPPING_VERSION: Final = "me2j-processed-package-v1"

#: (table column, type, package column, SAP field or "-", heading,
#:  populated rows 6400, populated rows 1885). Evidence columns carry "-" and -1.
#: ⚠ The same literal is in revision 0070; a test asserts they are identical.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int, int], ...]] = (
    ('purchase_order_date', 'date', 'purchase_order_date', 'BEDAT', 'Document Date', 372099, 2066),
    ('purchasing_document_number', 'varchar(10)', 'purchasing_document_number', 'EBELN', 'Purchasing Document', 372099, 2066),
    ('created_on_date', 'date', 'created_on_date', 'AEDAT', 'Created on', 308994, 1864),
    ('vendor_or_supplying_plant', 'varchar(64)', 'vendor_or_supplying_plant', 'SUPERFIELD', 'Vendor/supplying plant', 372099, 2066),
    ('asset_number', 'varchar(12)', 'asset_number', 'ANLN1', 'Asset', 65433, 94),
    ('asset_subnumber', 'varchar(4)', 'asset_subnumber', 'ANLN2', 'Subnumber', 65433, 94),
    ('item_short_text', 'varchar(64)', 'item_short_text', 'TXZ01', 'Short Text', 372088, 2066),
    ('order_quantity', 'numeric(15,3)', 'order_quantity', 'MENGE', 'Order Quantity', 372099, 2066),
    ('order_unit_of_measure', 'varchar(4)', 'order_unit_of_measure', 'MEINS', 'Order Unit', 372099, 2066),
    ('order_price_unit', 'varchar(4)', 'order_price_unit', 'BPRME', 'Order Price Unit', 372099, 2066),
    ('price_unit', 'integer', 'price_unit', 'PEINH', 'Price Unit', 372099, 2066),
    ('net_price_amount', 'numeric(23,2)', 'net_price_amount', 'NETPR', 'Net price', 372099, 2066),
    ('account_assignment_net_value_amount', 'numeric(23,2)', 'net_order_value_amount', 'NETWR', 'Net Order Value', 372099, 2066),
    ('document_currency_code', 'varchar(3)', 'document_currency_code', 'WAERS', 'Currency (ISO 4217; RMB normalized to CNY per Q19)', 372099, 2066),
    ('total_open_value_amount', 'numeric(23,2)', 'total_open_value_amount', 'OFZWT', 'Total open value', 372099, 2066),
    ('quantity_still_to_deliver', 'numeric(15,3)', 'quantity_still_to_deliver', 'MGLIEF', 'Still to be delivered (qty)', 372099, 2066),
    ('value_still_to_deliver', 'numeric(23,2)', 'value_still_to_deliver', 'WTLIEF', 'Still to be delivered (value)', 372099, 2066),
    ('quantity_still_to_invoice', 'numeric(15,3)', 'quantity_still_to_invoice', 'MGINV', 'Still to be invoiced (qty)', 372099, 2066),
    ('value_still_to_invoice', 'numeric(23,2)', 'value_still_to_invoice', 'WTINV', 'Still to be invoiced (val.)', 372099, 2066),
    ('purchasing_document_item', 'integer', 'purchasing_document_item', 'EBELP', 'Item', 372099, 2066),
    ('order_number', 'varchar(12)', 'order_number', 'AUFNR', 'Order', 9182, 1),
    ('wbs_element_internal_id', 'varchar(24)', 'wbs_element_internal_id', 'PS_PSP_PNR', 'WBS Element (internal)', 362918, 2065),
    ('purchasing_organization_code', 'varchar(4)', 'purchasing_organization_code', 'EKORG', 'Purch. Organization', 372099, 2066),
    ('purchasing_group_code', 'varchar(4)', 'purchasing_group_code', 'EKGRP', 'Purchasing Group', 372099, 2066),
    ('material_code', 'varchar(18)', 'material_code', 'EMATN', 'Material', 7713, 0),
    ('material_group_code', 'varchar(10)', 'material_group_code', 'MATKL', 'Material Group', 372099, 2066),
    ('purchase_order_history_icon', 'varchar(20)', 'purchase_order_history_icon', 'ICON_PO_HIST', 'PO history/release documentation', 0, 0),
    ('deletion_indicator_item', 'varchar(2)', 'deletion_indicator_item', 'LOEKZ', 'Deletion Indicator (item)', 44335, 96),
    ('goods_recipient', 'varchar(24)', 'goods_recipient', 'WEMPF', 'Goods recipient', 1588, 0),
    ('unloading_point', 'varchar(32)', 'unloading_point', 'ABLAD', 'Unloading Point', 0, 0),
    ('profit_center', 'varchar(10)', 'profit_center', 'PRCTR', 'Profit Center', 366230, 2066),
    ('land', 'varchar(12)', 'land', 'SGRNR', 'Land', 0, 0),
    ('rental_unit', 'varchar(12)', 'rental_unit', 'SMENR', 'Rental Unit', 0, 0),
    ('cost_center', 'varchar(10)', 'cost_center', 'KOSTL', 'Cost Center', 3, 0),
    ('lease_out', 'varchar(20)', 'lease_out', 'SMIVE', 'Lease-Out', 0, 0),
    ('purchasing_document_type', 'varchar(4)', 'purchasing_document_type', 'BSART', 'Purchasing Doc. Type', 372099, 2066),
    ('purchasing_document_category', 'varchar(2)', 'purchasing_document_category', 'BSTYP', 'Purch. Doc. Category', 372099, 2066),
    ('item_category_purchasing', 'varchar(2)', 'item_category_purchasing', 'PSTYP', 'Item Category (PSTYP)', 372099, 2066),
    ('item_category_external', 'varchar(2)', 'item_category_external', 'EPSTP', 'Item Category (EPSTP)', 7374, 0),
    ('account_assignment_category', 'varchar(2)', 'account_assignment_category', 'KNTTP', 'Acct Assignment Cat.', 372099, 2066),
    ('requirement_tracking_number', 'varchar(16)', 'requirement_tracking_number', 'BEDNR', 'Req. Tracking Number', 2, 0),
    ('plant_code', 'varchar(4)', 'plant_code', 'WERKS', 'Plant', 372099, 2066),
    ('storage_location_code', 'varchar(4)', 'storage_location_code', 'LGORT', 'Storage Location', 2691, 0),
    ('quantity_in_stockkeeping_unit', 'numeric(15,3)', 'quantity_in_stockkeeping_unit', 'LAGMG', 'Quantity in SKU', 7713, 0),
    ('stockkeeping_unit', 'varchar(4)', 'stockkeeping_unit', 'LMEIN', 'Stockkeeping unit', 7713, 0),
    ('outline_agreement_number', 'varchar(10)', 'outline_agreement_number', 'KONNR', 'Outline Agreement', 11, 0),
    ('principal_agreement_item', 'integer', 'principal_agreement_item', 'KTPNR', 'Principal Agmt Item', 11, 0),
    ('target_value_header_amount', 'numeric(23,2)', 'target_value_header_amount', 'KTWRT', 'Target Val. (Header)', 372099, 2066),
    ('open_value_amount', 'numeric(23,2)', 'open_value_amount', 'KTWTO', 'Open value', 372099, 2066),
    ('released_value_amount', 'numeric(23,2)', 'released_value_amount', 'KTWTR', 'Released value', 372099, 2066),
    ('target_quantity', 'numeric(15,3)', 'target_quantity', 'KTMNG', 'Target Quantity', 372099, 2066),
    ('open_target_quantity', 'numeric(15,3)', 'open_target_quantity', 'OFZMG', 'Open Target Quantity', 372099, 2066),
    ('quantity_released_to_date', 'numeric(15,3)', 'quantity_released_to_date', 'KTMGR', 'Qty Released to Date', 372099, 2066),
    ('validity_period_start_date', 'date', 'validity_period_start_date', 'KDATB', 'Validity Per. Start', 0, 0),
    ('validity_period_end_date', 'date', 'validity_period_end_date', 'KDATE', 'Validity Period End', 0, 0),
    ('quotation_deadline_date', 'date', 'quotation_deadline_date', 'AGDAT', 'Quotation Deadline', 0, 0),
    ('rfq_status', 'varchar(4)', 'rfq_status', 'STATU', 'RFQ status', 0, 0),
    ('collective_number', 'varchar(12)', 'collective_number', 'SUBMI', 'Collective Number', 37847, 4),
    ('number_of_positions', 'integer', 'number_of_positions', 'AZPOS', 'No. of Positions', 372099, 2066),
    ('control_indicator', 'varchar(2)', 'control_indicator', 'BSAKZ', 'Control indicator', 24, 0),
    ('purchasing_info_record', 'varchar(10)', 'purchasing_info_record', 'INFNR', 'Purchasing Info Rec.', 2276, 0),
    ('account_assignment_sequence_number', 'integer', 'account_assignment_sequence_number', 'ZEKKN', 'Seq. No. of Account Assgt', 372099, 2066),
    ('package_number', 'integer', 'package_number', 'PACKNO', 'Package number', 7346, 0),
    ('release_group', 'varchar(4)', 'release_group', 'FRGGR', 'Release group', 171, 0),
    ('release_strategy', 'varchar(4)', 'release_strategy', 'FRGSX', 'Release Strategy', 171, 0),
    ('release_status', 'varchar(8)', 'release_status', 'FRGZU', 'Release status', 165, 0),
    ('release_indicator', 'varchar(2)', 'release_indicator', 'FRGKE', 'Release indicator', 171, 0),
    ('issuing_storage_location', 'varchar(4)', 'issuing_storage_location', 'RESLO', 'Issuing Storage Loc.', 11, 0),
    ('vendor_name', 'varchar(64)', 'vendor_account_name', 'VENDOR_NAME', 'Name of Vendor', 372099, 2066),
    ('tax_code', 'varchar(2)', 'tax_code', 'MWSKZ', 'Tax code', 342484, 587),
    ('tax_jurisdiction_code', 'varchar(16)', 'tax_jurisdiction_code', 'TXJCD', 'Tax Jurisdiction', 48834, 0),
    ('incomplete_indicator', 'varchar(2)', 'incomplete_indicator', 'MEMORY', 'Incomplete', 0, 0),
    ('notified_quantity', 'numeric(15,3)', 'notified_quantity', 'LAMNG', 'Notified Quantity', 372099, 2066),
    ('stock_segment', 'varchar(16)', 'stock_segment', 'SGT_SCAT', 'Stock Segment', 0, 0),
    ('requirement_segment', 'varchar(16)', 'requirement_segment', 'SGT_RCAT', 'Requirement Segment', 0, 0),
    ('configurable_item_number', 'varchar(10)', 'configurable_item_number', 'EXLIN', 'Configurable Item Number', 0, 0),
    ('external_sort_number', 'integer', 'external_sort_number', 'EXSNR', 'External Sort Number', 0, 0),
    ('external_hierarchy_category', 'varchar(4)', 'external_hierarchy_category', 'EHTYP', 'Ext.Hierarchy Category', 0, 0),
    ('requirement_urgency', 'integer', 'requirement_urgency', 'PRIO_URG', 'Requirement Urgency', 0, 0),
    ('requirement_priority', 'integer', 'requirement_priority', 'PRIO_REQ', 'Reqmt Priority', 0, 0),
    ('smart_number', 'varchar(40)', 'smart_number', 'LONGNUM', 'Smart Number', 0, 0),
    ('account_assignment_quantity', 'numeric(15,3)', 'account_assignment_quantity', 'KNTMG', 'Acc. assgt quantity', 372099, 2066),
    ('sales_document_number', 'varchar(10)', 'sales_document_number', 'VBELN', 'SD Document', 6, 0),
    ('sales_document_item', 'integer', 'sales_document_item', 'VBELP', 'Item (SD)', 6, 0),
    ('schedule_line_number', 'integer', 'schedule_line_number', 'VETEN', 'Schedule Line Number', 0, 0),
    ('network_number', 'varchar(12)', 'network_number', 'NPLNR', 'Network', 0, 0),
    ('operation_activity', 'varchar(8)', 'operation_activity', 'VORNR', 'Operation/Activity', 0, 0),
    ('deletion_indicator_account_assignment', 'varchar(2)', 'deletion_indicator_account_assignment', 'LOEKZ_K', 'Deletion Indicator (account assignment)', 0, 0),
    ('distribution_percentage', 'numeric(5,2)', 'distribution_percentage', 'VPROZ', 'Distribution (%)', 372099, 2066),
    ('gl_account_code', 'varchar(10)', 'gl_account_code', 'SAKTO', 'G/L Account', 372086, 2066),
    ('business_area_code', 'varchar(4)', 'business_area_code', 'GSBER', 'Business Area', 77923, 1515),
    ('controlling_area_code', 'varchar(4)', 'controlling_area_code', 'KOKRS', 'Controlling Area', 372099, 2066),
    ('profitability_segment_number', 'integer', 'profitability_segment_number', 'PAOBJNR', 'Profitab. Segmt No.', 0, 0),
    ('routing_number', 'integer', 'routing_number', 'AUFPL', 'Opertn task list no.', 0, 0),
    ('real_estate_key', 'varchar(12)', 'real_estate_key', 'IMKEY', 'Real Estate Key', 0, 0),
    ('counter_routing', 'integer', 'counter_routing', 'APLZL', 'Counter', 0, 0),
    ('partner', 'varchar(12)', 'partner', 'VPTNR', 'Partner', 0, 0),
    ('commitment_item', 'varchar(16)', 'commitment_item', 'FIPOS', 'Commitment Item', 0, 0),
    ('recovery_indicator', 'varchar(4)', 'recovery_indicator', 'RECID', 'Recovery Indicator', 0, 0),
    ('funds_center', 'varchar(16)', 'funds_center', 'FISTL', 'Funds Center', 0, 0),
    ('fund', 'varchar(12)', 'fund', 'GEBER', 'Fund', 0, 0),
    ('grant_number', 'varchar(20)', 'grant_number', 'GRANT_NBR', 'Grant', 0, 0),
    ('functional_area', 'varchar(16)', 'functional_area', 'FKBER', 'Functional Area', 0, 0),
    ('reference_date', 'date', 'reference_date', 'DABRZ', 'Reference Date', 0, 0),
    ('routing_number_order', 'integer', 'routing_number_order', 'AUFPL_ORD', 'Opertn task list no. (order)', 0, 0),
    ('counter_routing_order', 'integer', 'counter_routing_order', 'APLZL_ORD', 'Counter (order)', 0, 0),
    ('non_deductible_amount', 'numeric(23,2)', 'non_deductible_amount', 'NAVNW', 'Non-deductible', 372099, 2066),
    ('activity_type', 'varchar(8)', 'activity_type', 'LSTAR', 'Activity Type', 0, 0),
    ('business_process', 'varchar(12)', 'business_process', 'PRZNR', 'Business Process', 0, 0),
    ('earmarked_funds', 'varchar(12)', 'earmarked_funds', 'KBLNR', 'Earmarked Funds', 0, 0),
    ('document_item', 'integer', 'document_item', 'KBLPOS', 'Document item', 0, 0),
    ('business_entity', 'varchar(12)', 'business_entity', 'SWENR', 'Business Entity', 0, 0),
    ('building', 'varchar(12)', 'building', 'SGENR', 'Building', 0, 0),
    ('service_charge_key', 'varchar(8)', 'service_charge_key', 'SNKSL', 'Service Charge Key', 0, 0),
    ('settlement_unit', 'varchar(8)', 'settlement_unit', 'SEMPSL', 'Settlement Unit', 0, 0),
    ('management_contract', 'varchar(16)', 'management_contract', 'SVWNR', 'Management Contract', 0, 0),
    ('contract_number', 'varchar(16)', 'contract_number', 'RECNNR', 'Contract Number', 0, 0),
    ('correction_items', 'varchar(10)', 'correction_items', 'SBERI', 'Correction items', 0, 0),
    ('correction_object', 'varchar(16)', 'correction_object', 'TCNO', 'Correction Object', 0, 0),
    ('wbs_element_code', 'varchar(24)', 'wbs_element_code', 'PSP_PNR', 'WBS element (external)', 362918, 2065),
    ('change_id', 'varchar(2)', 'change_id', 'SRV_UPDKZ', 'Change ID', 0, 0),
    ('budget_period', 'varchar(10)', 'budget_period', 'BUDGET_PD', 'Budget Period', 0, 0),
    ('source_document_currency_code', 'varchar(3)', 'source_document_currency_code', '-', '', -1, -1),
    ('source_sap_system', 'varchar(16)', 'source_system', '-', '', -1, -1),
    ('source_project_group', 'varchar(16)', 'source_project_group', '-', '', -1, -1),
    ('source_file_name', 'varchar(64)', 'source_file', '-', '', -1, -1),
    ('source_row_number', 'integer', 'source_row_no', '-', '', -1, -1),
)

#: Package columns not stored: constant per file, checked on every row.
CONSTANT_COLUMNS: Final = ("t_code", "dataset_id", "extraction_run_id")
#: The package column naming the company; it fills the spine `company_code`.
COMPANY_COLUMN: Final = "company_code"
NOT_STORED: Final = (*CONSTANT_COLUMNS, COMPANY_COLUMN)
PACKAGE_NAME_TO_COLUMN: Final[dict[str, str]] = {c[2]: c[0] for c in COLUMNS}
TYPE_OF: Final[dict[str, str]] = {c[0]: c[1] for c in COLUMNS}
BUSINESS_COLUMNS: Final[tuple[str, ...]] = tuple(c[0] for c in COLUMNS if c[3] != "-")

DERIVED_COLUMNS: Final[tuple[str, ...]] = (
    "counted_item_net_value_amount",
    "counted_item_net_value_basis",
    "vendor_code_and_name",
    "supplying_plant_code_and_name",
)
COUNTED_AMOUNT_COLUMN: Final = "counted_item_net_value_amount"
COUNTED_BASIS_COLUMN: Final = "counted_item_net_value_basis"

#: Item net value counted once per item (rule of revision 0068, ME2K). ME2J delivers
#: no SAP item net value for either company, so the value is always calculated.
DERIVE_COUNTED_SQL: Final = """
UPDATE materials_management.me2j t
SET counted_item_net_value_amount = d.amount,
    counted_item_net_value_basis = d.basis
FROM (
    SELECT fact_id,
        CASE
            WHEN rn > 1 THEN NULL
            WHEN price_unit IS NULL OR price_unit = 0 THEN NULL
            WHEN order_price_unit IS DISTINCT FROM order_unit_of_measure THEN NULL
            WHEN order_quantity IS NULL OR net_price_amount IS NULL THEN NULL
            ELSE round(order_quantity * net_price_amount / price_unit, 2)
        END AS amount,
        CASE
            WHEN rn > 1 THEN 'COUNTED_ON_ANOTHER_ROW_OF_ITEM'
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
        FROM materials_management.me2j e
        WHERE true /*VERSION*/
    ) ranked
) d
WHERE t.fact_id = d.fact_id
"""

#: "Vendor/supplying plant" split by the cell's shape (rule of revision 0069, ME2K).
DERIVE_PARTY_SQL: Final = """
UPDATE materials_management.me2j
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

DERIVE_SQLS: Final[tuple[str, ...]] = (DERIVE_COUNTED_SQL, DERIVE_PARTY_SQL)


@dataclass(frozen=True)
class Me2jDataset:
    """One ME2J dataset and its targets, measured from the package file 2026-12-09."""

    dataset_id: str
    company_code: str
    relative_path: str
    sha256: str
    rows: int
    package_source_system: str
    #: sum(account_assignment_net_value_amount) per currency (package NETWR).
    account_assignment_net_value: Mapping[str, Decimal]
    value_still_to_deliver: Mapping[str, Decimal]
    value_still_to_invoice: Mapping[str, Decimal]
    order_quantity: Decimal
    rmb_rows: int
    counted_item_net_value: Mapping[str, Decimal] = field(default_factory=dict)
    counted_basis_rows: Mapping[str, int] = field(default_factory=dict)
    vendor_rows: int = 0
    supplying_plant_rows: int = 0
    t_code: str = "ME2J"
    source_system: str = "SAP-ECC"
    extraction_run: str = "Jul2009-Mar2024"
    reconciled_amount_column: str = "account_assignment_net_value_amount"
    currency_column: str = "document_currency_code"


def _d(**totals: str) -> dict[str, Decimal]:
    return {k: Decimal(v) for k, v in totals.items()}


ME2J_DATASETS: Final[tuple[Me2jDataset, ...]] = (
    Me2jDataset(
        dataset_id="ME2J_6400",
        company_code="6400",
        relative_path="ME2J/data/6400/me2j_6400_2009-07_to_2024-03.csv",
        sha256="386847ec0b665494b2b20dafadfb5023aebf420834158a68819024772eb19e3d",
        rows=372_099,
        package_source_system="SAP_GEP",
        account_assignment_net_value=_d(
            CHF="0.00", CNY="0.00", DKK="0.00", EUR="1066340.20", INR="10623054003.45",
            LKR="0.00", USD="9459739.98"),
        value_still_to_deliver=_d(
            CHF="0.00", CNY="2198628.05", DKK="0.00", EUR="1052171.94", INR="3789733291.86",
            LKR="0.00", USD="576896.08"),
        value_still_to_invoice=_d(
            CHF="0.00", CNY="2198628.05", DKK="0.00", EUR="2395178.93", INR="3773984511.06",
            LKR="0.00", USD="735418.02"),
        order_quantity=Decimal("352213911.906"),
        rmb_rows=345,
        counted_item_net_value=_d(
            CHF="337122.30", CNY="41497052.74", DKK="108481.80", EUR="108007111.79",
            INR="171032712224.76", LKR="1280000.00", USD="148355606.47"),
        counted_basis_rows={
            "CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT": 371_478,
            "NOT_CALCULATED_PRICE_UNIT_DIFFERS": 358,
            "COUNTED_ON_ANOTHER_ROW_OF_ITEM": 239,
            "NOT_CALCULATED_NO_PRICE_UNIT": 24,
        },
        vendor_rows=372_075,
        supplying_plant_rows=24,
    ),
    Me2jDataset(
        dataset_id="ME2J_1885",
        company_code="1885",
        relative_path="ME2J/data/1885/me2j_1885_2012-03_to_2024-03.csv",
        sha256="eb8fb814d9645a03259b1517f9d29a52096cc051082c5dc66d0b797a6218575c",
        rows=2_066,
        package_source_system="SAP_GEI_900",
        account_assignment_net_value=_d(EUR="0.00", INR="0.00", LKR="0.00", USD="0.00"),
        value_still_to_deliver=_d(EUR="0.00", INR="0.00", LKR="6342609.91", USD="0.00"),
        value_still_to_invoice=_d(EUR="0.00", INR="0.00", LKR="8454729.30", USD="600.00"),
        order_quantity=Decimal("115805.734"),
        rmb_rows=0,
        counted_item_net_value=_d(
            EUR="25243.21", INR="1727635.00", LKR="276345543.87", USD="1103966.85"),
        counted_basis_rows={"CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT": 2_066},
        vendor_rows=2_066,
        supplying_plant_rows=0,
    ),
)


def by_id(dataset_id: str) -> Me2jDataset:
    for d in ME2J_DATASETS:
        if d.dataset_id == dataset_id:
            return d
    raise KeyError(f"{dataset_id!r} is not an ME2J dataset")
