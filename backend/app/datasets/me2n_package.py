"""ME2N's cleared processed package and the table it is stored in.

Owner 2026-12-09: *"me2n start import"*, then two choices: **rebuild the table
like FI** (from the package's own column dictionary, with the project's approved
English names) and **one date column** (the package's single date, SAP field
BEDAT, stored as `purchase_order_date`, the Q27-approved name).

ONE FILE, TWO DATASETS
----------------------
`Data/ME2N/data/me2n_purchase_order_item.csv` holds both companies:
1,198,981 rows of 6400 and 8,719 rows of 1885. Each dataset is imported on its
own, from that one file, taking only the rows whose `source_company_code` is its
own. The other company's rows are not rejected: they belong to the other
dataset.

WHAT THE VERIFIER CLEARED (verification session, 2026-12-09)
--------------------------------------------------------------
* sha256 `d1590f43...` over exactly these bytes, 1,207,700 rows. A file with
  any other hash is refused before anything is written.
* `net_order_value` per currency and `order_quantity` per company, below. Both
  were also re-measured here from the file on 2026-12-09 and agree exactly.
* Line items only. 6400's attachments were never checked (0 of 202,574 POs);
  1885's 10 files were checked in full and are a separate step.

The package's corrections, relayed by the verifier as owner rulings: one KDATE
year corrected (3011 -> 2011, the single evidence-consistent candidate; the raw
value is kept in `anomalous_date_fields_json`); four KDATE 12/31/2999 values
kept as SAP holds them; 367 RMB codes stored as CNY with RMB kept in
`source_document_currency_code` (Q19); control characters cleaned in 8,613 rows;
six 1885 rows whose columns a TAB had shifted realigned. SAP's high date
9999-12-31 is stored as delivered (437 KDATE values).

WHAT IS NOT STORED
------------------
`id` (a per-file row counter), `created_at` (the package build time) and
`po_history_status_icon` (SAP field ICON_PO_HIST, ALV presentation markup, empty
in all 1,207,700 rows; the importer refuses the file if any row ever has one).
BLDAT is not in the package: it was byte-identical to BEDAT in every 6400 row,
and the 1885 extract has one date column.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

__all__ = [
    "AMOUNT_COLUMNS",
    "BUSINESS_COLUMNS",
    "COLUMNS",
    "DATE_COLUMNS",
    "EVIDENCE_COLUMNS",
    "INTEGER_COLUMNS",
    "MAPPING_VERSION",
    "ME2N_PACKAGE_DATASETS",
    "NOT_STORED",
    "PACKAGE_NAME_TO_COLUMN",
    "QUANTITY_COLUMNS",
    "SCHEMA",
    "TABLE",
    "Me2nPackageDataset",
    "by_id",
]

SCHEMA: Final = "materials_management"
TABLE: Final = "me2n"
MAPPING_VERSION: Final = "me2n-verified-package-v1"
CLEARED_BY: Final = "verification session, 2026-12-09"
RELATIVE_PATH: Final = "ME2N/data/me2n_purchase_order_item.csv"
SHA256: Final = "d1590f430c1b7c38883578e0fc81d83da58bfc9222bfdf26cae22d6fc56e9479"
FILE_ROWS: Final = 1_207_700

#: (table column, type, package column, SAP field or "-", 6400 heading,
#:  populated rows 6400, populated rows 1885). Evidence columns carry "-" and -1.
#: ⚠ The same literal is in revision 0066; a test asserts they are identical.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int, int], ...]] = (
    ('purchase_order_date', 'date', 'document_date', 'BEDAT', 'Document Date', 1198981, 8719),
    ('purchasing_document_number', 'varchar(10)', 'purchasing_document_number', 'EBELN', 'Purchasing Document', 1198981, 8719),
    ('purchasing_document_item', 'integer', 'purchasing_document_item_number', 'EBELP', 'Item', 1198981, 8719),
    ('plant_code', 'varchar(4)', 'plant_code', 'WERKS', 'Plant', 1198952, 8719),
    ('vendor_or_supplying_plant', 'varchar(64)', 'vendor_or_supplying_plant', 'SUPERFIELD', 'Vendor/supplying plant', 1198962, 8719),
    ('vendor_name', 'varchar(64)', 'vendor_display_name', 'VENDOR_NAME', 'Name of Vendor', 1198962, 8719),
    ('material_code', 'varchar(18)', 'material_number', 'EMATN', 'Material', 645142, 5013),
    ('item_short_text', 'varchar(64)', 'item_short_text', 'TXZ01', 'Short Text', 1198671, 8719),
    ('material_group_code', 'varchar(10)', 'material_group_code', 'MATKL', 'Material Group', 1198981, 8719),
    ('deletion_indicator_item', 'varchar(2)', 'deletion_indicator', 'LOEKZ', 'Deletion Indicator', 10029, 1659),
    ('purchasing_document_type', 'varchar(4)', 'purchasing_document_type_code', 'BSART', 'Purchasing Doc. Type', 1198981, 8719),
    ('purchasing_document_category', 'varchar(2)', 'purchasing_document_category_code', 'BSTYP', 'Purch. Doc. Category', 1198981, 8719),
    ('purchasing_organization_code', 'varchar(4)', 'purchasing_organization_code', 'EKORG', 'Purch. Organization', 1198981, 8719),
    ('purchasing_group_code', 'varchar(4)', 'purchasing_group_code', 'EKGRP', 'Purchasing Group', 1198981, 8719),
    ('account_assignment_category', 'varchar(2)', 'account_assignment_category_code', 'KNTTP', 'Acct Assignment Cat.', 569680, 3705),
    ('storage_location_code', 'varchar(4)', 'storage_location_code', 'LGORT', 'Storage Location', 612134, 4981),
    ('issuing_storage_location', 'varchar(4)', 'issuing_storage_location_code', 'RESLO', 'Issuing Storage Loc.', 467873, 4862),
    ('order_quantity', 'numeric(15,3)', 'order_quantity', 'MENGE', 'Order Quantity', 1198981, 8719),
    ('order_unit_of_measure', 'varchar(4)', 'order_unit_of_measure_code', 'MEINS', 'Order Unit', 1198981, 8719),
    ('quantity_in_stockkeeping_unit', 'numeric(15,3)', 'stockkeeping_unit_quantity', 'LAGMG', 'Quantity in SKU', 1198981, 5013),
    ('stockkeeping_unit', 'varchar(4)', 'stockkeeping_unit_code', 'LMEIN', 'Stockkeeping unit', 645142, 5013),
    ('net_price_amount', 'numeric(23,2)', 'net_unit_price', 'NETPR', 'Net Price', 1198981, 8719),
    ('price_unit', 'integer', 'price_unit_quantity', 'PEINH', 'Price Unit', 1198981, 8719),
    ('order_price_unit', 'varchar(4)', 'order_price_unit_code', 'BPRME', 'Order Price Unit', 1198981, 8719),
    ('net_order_value_amount', 'numeric(23,2)', 'net_order_value', 'NETWR', 'Net Order Value', 1198981, 8719),
    ('document_currency_code', 'varchar(3)', 'currency_code', 'WAERS', 'Currency', 1198962, 8719),
    ('quantity_still_to_deliver', 'numeric(15,3)', 'still_to_deliver_quantity', 'MGLIEF', 'Still to be delivered (qty)', 1198981, 8719),
    ('quantity_still_to_invoice', 'numeric(15,3)', 'still_to_invoice_quantity', 'MGINV', 'Still to be invoiced (qty)', 1198981, 8719),
    ('value_still_to_deliver', 'numeric(23,2)', 'still_to_deliver_value', 'WTLIEF', 'Still to be delivered (value)', 1198981, 8719),
    ('value_still_to_invoice', 'numeric(23,2)', 'still_to_invoice_value', 'WTINV', 'Still to be invoiced (val.)', 1198981, 8719),
    ('item_category_purchasing', 'varchar(2)', 'item_category_internal_code', 'PSTYP', 'Item Category', 1198981, 8719),
    ('item_category_external', 'varchar(2)', 'item_category_external_code', 'EPSTP', 'Item Category', 508339, 793),
    ('requirement_tracking_number', 'varchar(16)', 'requirement_tracking_number', 'BEDNR', 'Req. Tracking Number', 31923, 0),
    ('outline_agreement_number', 'varchar(10)', 'principal_agreement_number', 'KONNR', 'Outline Agreement', 24978, 0),
    ('principal_agreement_item', 'integer', 'principal_agreement_item_number', 'KTPNR', 'Principal Agmt Item', 1198981, 0),
    ('target_value_header_amount', 'numeric(23,2)', 'header_target_value', 'KTWRT', 'Target Val. (Header)', 1198981, 8719),
    ('total_open_value_amount', 'numeric(23,2)', 'total_open_value', 'OFZWT', 'Total open value', 1198981, 8719),
    ('open_value_amount', 'numeric(23,2)', 'open_target_value', 'KTWTO', 'Open value', 1198981, 8719),
    ('released_value_amount', 'numeric(23,2)', 'released_value', 'KTWTR', 'Released value', 1198981, 8719),
    ('target_quantity', 'numeric(15,3)', 'target_quantity', 'KTMNG', 'Target Quantity', 1198981, 8719),
    ('open_target_quantity', 'numeric(15,3)', 'open_target_quantity', 'OFZMG', 'Open Target Quantity', 1198981, 8719),
    ('quantity_released_to_date', 'numeric(15,3)', 'released_quantity', 'KTMGR', 'Qty Released to Date', 1198981, 8719),
    ('validity_period_start_date', 'date', 'validity_period_start_date', 'KDATB', 'Validity Per. Start', 25350, 0),
    ('validity_period_end_date', 'date', 'validity_period_end_date', 'KDATE', 'Validity Period End', 25347, 0),
    ('quotation_deadline_date', 'date', 'quotation_deadline_date', 'AGDAT', 'Quotation Deadline', 0, 0),
    ('rfq_status', 'varchar(4)', 'rfq_status_code', 'STATU', 'RFQ status', 0, 0),
    ('collective_number', 'varchar(12)', 'collective_number', 'SUBMI', 'Collective Number', 186294, 14),
    ('number_of_positions', 'integer', 'number_of_positions', 'AZPOS', 'No. of Positions', 1198981, 8719),
    ('control_indicator', 'varchar(2)', 'control_indicator', 'BSAKZ', 'Control indicator', 485566, 793),
    ('purchasing_info_record', 'varchar(10)', 'purchasing_info_record_number', 'INFNR', 'Purchasing Info Rec.', 420089, 3160),
    ('package_number', 'integer', 'service_package_number', 'PACKNO', 'Package number', 1198981, 0),
    ('release_group', 'varchar(4)', 'release_group_code', 'FRGGR', 'Release group', 53792, 0),
    ('release_strategy', 'varchar(4)', 'release_strategy_code', 'FRGSX', 'Release Strategy', 53792, 0),
    ('release_indicator', 'varchar(2)', 'release_indicator', 'FRGKE', 'Release indicator', 53792, 0),
    ('release_state', 'varchar(8)', 'release_status_code', 'FRGZU', 'Release State', 52733, 0),
    ('tax_code', 'varchar(2)', 'tax_code', 'MWSKZ', 'Tax code', 893441, 1420),
    ('tax_jurisdiction_code', 'varchar(16)', 'tax_jurisdiction_code', 'TXJCD', 'Tax Jurisdiction', 119271, 0),
    ('incomplete_indicator', 'varchar(2)', 'incomplete_document_indicator', 'MEMORY', 'Incomplete', 4790, 0),
    ('notified_quantity', 'numeric(15,3)', 'notified_quantity', 'LAMNG', 'Notified Quantity', 1198981, 8719),
    ('stock_segment', 'varchar(16)', 'stock_segment_code', 'SGT_SCAT', 'Stock Segment', 0, 0),
    ('requirement_segment', 'varchar(16)', 'requirement_segment_code', 'SGT_RCAT', 'Requirement Segment', 0, 0),
    ('configurable_item_number', 'varchar(10)', 'configurable_item_number', 'EXLIN', 'Configurable Item Number', 0, 0),
    ('external_sort_number', 'integer', 'external_sort_number', 'EXSNR', 'External Sort Number', 1198981, 0),
    ('external_hierarchy_category', 'varchar(4)', 'external_hierarchy_category', 'EHTYP', 'Ext.Hierarchy Category', 0, 0),
    ('requirement_urgency', 'integer', 'requirement_urgency_code', 'PRIO_URG', 'Requirement Urgency', 1198981, 0),
    ('requirement_priority', 'integer', 'requirement_priority_code', 'PRIO_REQ', 'Reqmt Priority', 1198981, 0),
    ('smart_number', 'varchar(40)', 'smart_item_number', 'LONGNUM', 'Smart Number', 0, 0),
    ('source_company_code', 'varchar(4)', 'source_company_code', '-', '', -1, -1),
    ('source_file_name', 'varchar(128)', 'source_file_name', '-', '', -1, -1),
    ('source_row_number', 'integer', 'source_row_number', '-', '', -1, -1),
    ('source_document_currency_code', 'varchar(3)', 'source_currency_code', '-', '', -1, -1),
    ('anomalous_date_fields_json', 'text', 'anomalous_date_fields_json', '-', '', -1, -1),
    ('data_quality_notes', 'varchar(256)', 'data_quality_notes', '-', '', -1, -1),
)

BUSINESS_COLUMNS: Final[tuple[str, ...]] = tuple(c[0] for c in COLUMNS if c[3] != "-")
EVIDENCE_COLUMNS: Final[tuple[str, ...]] = tuple(c[0] for c in COLUMNS if c[3] == "-")
PACKAGE_NAME_TO_COLUMN: Final[dict[str, str]] = {c[2]: c[0] for c in COLUMNS}
DATE_COLUMNS: Final = frozenset(c[0] for c in COLUMNS if c[1] == "date")
AMOUNT_COLUMNS: Final = frozenset(c[0] for c in COLUMNS if c[1] == "numeric(23,2)")
QUANTITY_COLUMNS: Final = frozenset(c[0] for c in COLUMNS if c[1] == "numeric(15,3)")
INTEGER_COLUMNS: Final = frozenset(
    c[0] for c in COLUMNS if c[1] == "integer" and c[3] != "-"
)

#: Package columns deliberately not stored, with the reason.
NOT_STORED: Final[dict[str, str]] = {
    "id": "a per-file row counter; source_file_name + source_row_number identify the row",
    "created_at": "the package build timestamp, not SAP data",
    "po_history_status_icon": "ICON_PO_HIST is ALV presentation markup and is empty in every "
                              "row; the importer refuses any row that carries a value",
}
#: Package columns that must be empty in every row for NOT_STORED to lose nothing.
MUST_BE_EMPTY: Final = ("po_history_status_icon",)
#: The package column naming the company; it fills the spine `company_code`
#: and is also kept as evidence (`source_company_code`).
COMPANY_COLUMN: Final = "source_company_code"


@dataclass(frozen=True)
class Me2nPackageDataset:
    dataset_id: str
    company_code: str
    rows: int
    #: sum(net_order_value) per currency_code after RMB->CNY; "" = no currency.
    net_order_value_totals: Mapping[str, Decimal]
    #: sum(order_quantity) over the dataset's rows.
    order_quantity_total: Decimal
    #: rows whose currency is blank (all of their monetary columns are 0.00).
    blank_currency_rows: int
    t_code: str = "ME2N"
    source_system: str = "SAP-ECC"
    relative_path: str = RELATIVE_PATH
    sha256: str = SHA256

    def __post_init__(self) -> None:
        for code, value in self.net_order_value_totals.items():
            if not isinstance(value, Decimal):
                raise TypeError(f"{self.dataset_id}: total for {code!r} is not a Decimal")
        if not isinstance(self.order_quantity_total, Decimal):
            raise TypeError(f"{self.dataset_id}: order quantity is not a Decimal")


def _d(**totals: str) -> dict[str, Decimal]:
    return {k: Decimal(v) for k, v in totals.items()}


ME2N_PACKAGE_DATASETS: Final[tuple[Me2nPackageDataset, ...]] = (
    Me2nPackageDataset(
        dataset_id="ME2N_6400",
        company_code="6400",
        rows=1_198_981,
        net_order_value_totals=_d(
            INR="363196884355.96", USD="1162916237.63", EUR="888052746.52",
            CNY="192626709.34", JPY="1343124985.00", GBP="704165.27",
            BRL="683811.09", SGD="143037.20", DKK="63379.89", CHF="61200.00",
        ),
        order_quantity_total=Decimal("965667155.501"),
        blank_currency_rows=19,
    ),
    Me2nPackageDataset(
        dataset_id="ME2N_1885",
        company_code="1885",
        rows=8_719,
        net_order_value_totals=_d(
            LKR="1052185286.19", INR="19226046.59", EUR="2922030.34", USD="1454142.94",
        ),
        order_quantity_total=Decimal("13207364.112"),
        blank_currency_rows=0,
    ),
)


def by_id(dataset_id: str) -> Me2nPackageDataset:
    for d in ME2N_PACKAGE_DATASETS:
        if d.dataset_id == dataset_id:
            return d
    raise KeyError(f"{dataset_id!r} is not a cleared ME2N package dataset")
