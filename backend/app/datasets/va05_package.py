"""VA05's processed package (the report list) and the table it is stored in.

Owner 2026-12-09: *"start import VA05 and selection screen Sale order no, customer
no"*, then three decisions:

* **"Report list first"** - `sales_distribution.va05` holds VA05's own list
  (`Data/VA05/data/va05_schedule_line.csv`, 343,173 rows, one per sales order
  schedule line). The package's VBAK header, VBAP item and ZAGT tables and its 31
  attachments are LATER steps; nothing here reads them.
* **"Approve as proposed"** - the names below are
  `docs/reports/va05-name-proposal-2026-12-09.csv`, approved the same day.
* **"Count each item once"** - every schedule line repeats its item's full net
  value (72,795 items have more than one line; 0 items whose value differs between
  lines), so a row sum overstates INR by 53%. The DERIVED
  `counted_item_net_value_amount` holds the item net value on ONE line per item -
  its lowest schedule line number (an item with no number has exactly one line,
  measured), then source order - and NULL on its other lines. Totals sum it. They
  equal the package's own header-vs-item reconciliation to the cent.

CLEARANCE: the verification session cleared the file against the original
VA05_6400 extract, full population, 2026-12-09: 16,815,477 cells, only 2 value
differences (RMB->CNY, Q19; the delivered code is kept in
`source_document_currency_code`). The file is refused unless its sha256 is the
cleared one. None of the package's 68 audited date repairs are in this file.

NOT STORED, checked on every row instead: the package's `id` (equal to the 1-based
row number in every row, measured) and its `created_at` (one timestamp, the moment
the package was built). A row that breaks either is rejected with durable evidence.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

SCHEMA: Final = "sales_distribution"
TABLE: Final = "va05"
MAPPING_VERSION: Final = "va05-processed-package-v1"

#: (table column, type, package column, SAP field or "-", SAP heading, populated rows).
#: ⚠ The same literal is in revision 0078; a test asserts equality.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int], ...]] = (
    ("sales_document_number", "varchar(10)", "sales_document_number", "VBELN",
     "Sales document number", 343173),
    ("sales_document_item", "integer", "sales_document_item", "POSNR",
     "Sales document item number", 343173),
    ("schedule_line_number", "integer", "schedule_line_number", "ETENR",
     "Schedule line number", 335579),
    ("item_short_text", "varchar(40)", "item_description", "ARKTX",
     "Short text for sales order item", 343157),
    ("sales_document_type", "varchar(4)", "sales_document_type", "AUART",
     "Sales document type", 343173),
    ("document_date", "date", "document_date", "AUDAT",
     "Document date", 343173),
    ("confirmed_quantity", "numeric(15,3)", "confirmed_quantity", "BMENG",
     "Confirmed quantity", 343173),
    ("customer_po_number", "varchar(35)", "customer_po_number", "BSTNK",
     "Customer purchase order number", 341963),
    ("customer_po_reference_number", "varchar(35)", "po_reference_number", "BSTKD",
     "Customer purchase order reference", 342810),
    ("batch_number", "varchar(10)", "batch_number", "CHARG",
     "Batch number", 444),
    ("schedule_line_delivery_date", "date", "schedule_line_delivery_date", "EDATU",
     "Schedule line delivery date", 335579),
    ("created_by_user", "varchar(12)", "created_by_user", "ERNAM",
     "User who created record", 343173),
    ("billing_block_code", "varchar(2)", "billing_block_code", "FAKSK",
     "Billing block", 71),
    ("customer_code", "varchar(10)", "sold_to_customer_number", "KUNNR",
     "Sold-to party", 343173),
    ("exchange_rate", "numeric(14,5)", "exchange_rate", "KURSK",
     "Exchange rate for price determination", 343173),
    ("cumulative_order_quantity", "numeric(15,3)", "cumulative_order_quantity", "KWMENG",
     "Cumulative order quantity in sales units", 343173),
    ("storage_location_code", "varchar(4)", "storage_location_code", "LGORT",
     "Storage location", 31894),
    ("delivery_block_code", "varchar(2)", "delivery_block_code", "LIFSK",
     "Delivery block", 34),
    ("material_code", "varchar(18)", "material_number", "MATNR",
     "Material number", 343173),
    ("base_unit_of_measure", "varchar(3)", "base_unit_of_measure", "MEINS",
     "Base unit of measure", 343173),
    ("customer_name", "varchar(40)", "customer_name", "NAME1",
     "Sold-to party name", 343173),
    ("customer_price_unit", "integer", "cp_price_unit", "CSEIN",
     "Customer price unit", 343173),
    ("net_price_amount", "numeric(23,2)", "net_price_amount", "NETPR",
     "Net price", 343173),
    ("condition_pricing_unit", "integer", "condition_pricing_unit", "KPEIN",
     "Condition pricing unit", 343173),
    ("condition_unit_of_measure", "varchar(3)", "condition_unit_of_measure", "KMEIN",
     "Condition unit", 333509),
    ("order_net_value_amount", "numeric(23,2)", "order_net_value_amount", "NETWR_AK",
     "Net value from header/order summary", 343173),
    ("item_net_value_amount", "numeric(23,2)", "item_net_value_amount", "NETWR",
     "Net value of sales document item", 343173),
    ("division_code", "varchar(2)", "division_code", "SPART",
     "Division", 343173),
    ("item_status_code", "varchar(1)", "item_status_code", "STATUS",
     "Short document status code", 281985),
    ("processing_status_text", "varchar(40)", "processing_status_text", "STATU",
     "Overall processing status label", 343173),
    ("sales_organization_code", "varchar(4)", "sales_organization_code", "VKORG",
     "Sales organization", 343173),
    ("sales_unit_of_measure", "varchar(3)", "sales_unit_of_measure", "VRKME",
     "Sales unit", 343173),
    ("shipping_point_code", "varchar(4)", "shipping_point_code", "VSTEL",
     "Shipping point", 342928),
    ("distribution_channel_code", "varchar(2)", "distribution_channel_code", "VTWEG",
     "Distribution channel", 343173),
    ("goods_issue_date", "date", "goods_issue_date", "WADAT",
     "Planned goods issue date", 335013),
    ("document_currency_code", "varchar(3)", "document_currency_code", "WAERK",
     "Normalized ISO currency code (RMB->CNY)", 343173),
    ("plant_code", "varchar(4)", "plant_code", "WERKS",
     "Plant", 343035),
    ("schedule_line_order_quantity", "numeric(15,3)", "schedule_order_quantity", "WMENG",
     "Schedule line order quantity in sales units", 343173),
    ("order_reason_code", "varchar(3)", "order_reason_code", "AUGRU",
     "Order reason", 9861),
    ("rejection_reason_code", "varchar(2)", "rejection_reason_code", "ABGRU",
     "Reason for rejection", 23108),
    ("order_probability_percent", "integer", "order_probability_pct", "AWAHR",
     "Order probability", 343173),
    ("customer_address_number", "varchar(10)", "sold_to_address_number", "ADRNR",
     "Sold-to address number", 343173),
    ("sales_document_category_code", "varchar(1)", "sd_document_category_code", "VBTYP",
     "SD document category", 343173),
    ("returns_item_flag", "boolean", "returns_item_flag", "SHKZG",
     "Returns / debit-credit indicator", 1836),
    ("pricing_date", "date", "pricing_date", "PRSDT",
     "Date for pricing and exchange rate", 343154),
    ("functional_location_code", "varchar(40)", "functional_location_code", "ZZTPLNR",
     "Functional location", 112812),
    ("functional_location_description", "varchar(40)", "functional_location_desc", "ZZPLTXT",
     "Functional location description", 112812),
    ("created_on_date", "date", "created_on_date", "ERDAT",
     "Created on date", 343173),
    ("created_on_time", "time", "created_at_time", "ERZET",
     "Entry time", 343173),
    ("source_document_currency_code", "varchar(3)", "source_document_currency_code", "-",
     "Original SAP currency code prior to RMB->CNY normalization", 343173),
)

ROW_ID_COLUMN: Final = "id"
PACKAGE_TIMESTAMP_COLUMN: Final = "created_at"
NOT_STORED: Final = (ROW_ID_COLUMN, PACKAGE_TIMESTAMP_COLUMN)
PACKAGE_NAME_TO_COLUMN: Final[dict[str, str]] = {c[2]: c[0] for c in COLUMNS}
TYPE_OF: Final[dict[str, str]] = {c[0]: c[1] for c in COLUMNS}
BUSINESS_COLUMNS: Final[tuple[str, ...]] = tuple(c[0] for c in COLUMNS if c[3] != "-")
POPULATED: Final[dict[str, int]] = {c[0]: c[5] for c in COLUMNS}

#: DERIVED (owner 2026-12-09, "Count each item once"). Filled by the database.
COUNTED_COLUMN: Final = "counted_item_net_value_amount"
DERIVED_COLUMNS: Final[tuple[str, ...]] = (COUNTED_COLUMN,)

#: Run by the importer after the load, fenced with the run's token. `/*VERSION*/` is
#: replaced by the importer's version scope. Plain literal: fixed identifiers only.
DERIVE_COUNTED_SQL: Final = (
    "UPDATE sales_distribution.va05 t SET counted_item_net_value_amount = t.item_net_value_amount "
    "FROM (SELECT DISTINCT ON (dataset_version_id, sales_document_number, sales_document_item) "
    "fact_id FROM sales_distribution.va05 WHERE true /*VERSION*/ "
    "ORDER BY dataset_version_id, sales_document_number, sales_document_item, "
    "schedule_line_number NULLS FIRST, source_record_number) first_line "
    "WHERE t.fact_id = first_line.fact_id"
)


@dataclass(frozen=True)
class Va05Dataset:
    """The VA05 report list, measured from the cleared file 2026-12-09."""

    dataset_id: str
    company_code: str
    #: (relative path under the data root, sha256, data rows).
    file: tuple[str, str, int]
    package_timestamp: str
    rows_by_currency: Mapping[str, int]
    #: Sum of the item net value counted once per item, per currency.
    counted_item_net_value: Mapping[str, Decimal]
    items: int
    sales_orders: int
    customers: int
    rmb_rows: int
    t_code: str = "VA05"
    source_system: str = "SAP-ECC"

    @property
    def rows(self) -> int:
        return self.file[2]


VA05_LIST: Final = Va05Dataset(
    dataset_id="VA05_6400",
    company_code="6400",
    file=(
        "VA05/data/va05_schedule_line.csv",
        "961a3eaddff33e6b9baa1230c4d0592594ed91da209605da208378a1fb02501d",
        343173,
    ),
    package_timestamp="2026-12-08T10:12:56+00:00",
    rows_by_currency={"INR": 319736, "EUR": 23361, "USD": 48, "CNY": 28},
    counted_item_net_value={
        "INR": Decimal("2336922461850.92"),
        "EUR": Decimal("9995942.14"),
        "USD": Decimal("391158.89"),
        "CNY": Decimal("7174690.00"),
    },
    items=224358,
    sales_orders=30065,
    customers=1040,
    rmb_rows=2,
)

VA05_DATASETS: Final[tuple[Va05Dataset, ...]] = (VA05_LIST,)
DATASET_BY_ID: Final[dict[str, Va05Dataset]] = {d.dataset_id: d for d in VA05_DATASETS}


def by_id(dataset_id: str) -> Va05Dataset:
    return DATASET_BY_ID[dataset_id]
