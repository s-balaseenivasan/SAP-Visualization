"""MKVZ's processed package (the report list) and the table it is stored in.

Owner 2026-12-09: *"start import mkvz"*, then two decisions:

* **"Report list first"** - `materials_management.mkvz` holds the MKVZ report list
  (`Data/MKVZ/data/mkvz_purchasing_list.csv`, 11,712 rows, one per vendor x
  purchasing organization). The LFA1 / LFB1 / LFM1 vendor master tables of the same
  package are a LATER step; nothing here reads them. The 792-row attachment manifest
  is also a later step: no purchasing T-Code stores attachments yet, and the existing
  evidence store and download route key on ACCOUNTING documents, not vendors.
* **"Propose, then approve"** - the column names below were proposed in
  `docs/reports/mkvz-name-proposal-2026-12-09.csv` and approved by the owner the same
  day ("yes"). LIFNR -> `vendor_code` and EKORG -> `purchasing_organization_code` are
  the registry / earlier approvals; WAERS is `order_currency`, deliberately NOT the
  registry's `transaction_currency_code` (here it is the vendor's default PO
  currency, not a transaction's).

CLEARANCE: the verification session cleared the list cell by cell against the
original MKVZ_6400 export, full population, 0 differences (2026-12-09). The file is
refused unless its sha256 is the cleared one.

WHAT company_code MEANS HERE: the MKVZ list is keyed by vendor and PURCHASING
ORGANIZATION (9004 / 9009 / 9014), and its rows carry no company code. The
extraction was run for company 6400 (dataset MKVZ_6400), so `company_code` is that
EXTRACTION SCOPE - stated in the column comment, never presented as a field SAP put
on the row.

NOT STORED, checked on every row instead: the package's `id` (equal to the 1-based
row number in every row, measured) and its `created_at` (one timestamp, the moment
the package was built - not SAP data). A row that breaks either is rejected with
durable evidence, never stored.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

SCHEMA: Final = "materials_management"
TABLE: Final = "mkvz"
MAPPING_VERSION: Final = "mkvz-processed-package-v1"

#: (table column, type, package column, SAP field / "-" for package evidence,
#:  SAP heading, populated rows in the package - measured over all 11,712 rows).
#: ⚠ The same literal is in revision 0072; a test asserts they are identical.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int], ...]] = (
    ('vendor_code', 'varchar(10)', 'vendor', 'LIFNR', 'Vendor', 11712),
    ('vendor_name', 'varchar(64)', 'name_of_vendor', 'NAME1', 'Name of vendor', 11712),
    ('street', 'varchar(60)', 'street', 'STRAS', 'Street', 11588),
    ('country_code', 'varchar(3)', 'country', 'LAND1', 'Country', 11712),
    ('postal_code', 'varchar(10)', 'postal_code', 'PSTLZ', 'Postal Code', 11591),
    ('city', 'varchar(40)', 'city', 'ORT01', 'City', 11533),
    ('vendor_account_group_code', 'varchar(4)', 'account_group', 'KTOKK', 'Account group', 11712),
    ('central_purchasing_block', 'varchar(1)', 'central_purchasing_block', 'SPERM',
     'Central purchasing block', 833),
    ('central_deletion_flag', 'varchar(1)', 'central_deletion_flag', 'LOEVM',
     'Central deletion flag', 10),
    ('purchasing_organization_purchasing_block', 'varchar(1)',
     'purchasing_block_for_purchasing_organization', 'LFM1-SPERM',
     'Purch. block for purchasing organization', 576),
    ('purchasing_organization_deletion_flag', 'varchar(1)',
     'delete_flag_for_purchasing_organization', 'LFM1-LOEVM',
     'Delete flag for purchasing organization', 2),
    ('order_currency', 'varchar(3)', 'order_currency', 'WAERS', 'Order currency', 11156),
    ('payment_terms_key', 'varchar(4)', 'terms_of_payment', 'ZTERM', 'Terms of Payment', 11156),
    ('purchasing_organization_code', 'varchar(4)', 'purchasing_organization', 'EKORG',
     'Purch. Organization', 11712),
    ('purchasing_organization_description', 'varchar(20)', 'purchasing_organization_description',
     'EKOTX', 'Purch. Org. Descr.', 11712),
    ('incoterms_code', 'varchar(3)', 'incoterms', 'INCO1', 'Incoterms', 1775),
    ('incoterms_part_2', 'varchar(28)', 'incoterms_part_2', 'INCO2', 'Incoterms (Part 2)', 1775),
    ('telephone_number', 'varchar(16)', 'telephone', 'TELF1', 'Telephone', 1321),
    ('search_term', 'varchar(10)', 'search_term', 'SORTL', 'Search term', 10399),
    ('block_function', 'varchar(2)', 'block_function', 'SPERQ', 'Block function', 965),
    ('one_time_account', 'varchar(1)', 'one_time_account', 'XCPDK', 'One-time account', 0),
    ('minimum_order_value', 'numeric(23,2)', 'minimum_order_value', 'MINBW',
     'Minimum order value', 11712),
    ('salesperson', 'varchar(30)', 'salesperson', 'VERKF', 'Salesperson', 1558),
    ('reference_purchasing_organization', 'varchar(4)', 'reference_purchasing_organization',
     'EKORZ', 'Reference Purchasing Org.', 0),
    ('number_of_purchasing_organizations', 'integer', 'number_of_purchasing_organizations',
     'AZEKORG', 'Number of Purchasing Organizations', 11712),
    ('source_currency_code', 'varchar(3)', 'source_currency_code', '-', '', 27),
    ('source_file_name', 'varchar(64)', 'source_file_name', '-', '', 11712),
    ('source_row_number', 'integer', 'source_row_number', '-', '', 11712),
)

#: Package columns not stored; checked on every row (see the module docstring).
ROW_ID_COLUMN: Final = "id"
PACKAGE_TIMESTAMP_COLUMN: Final = "created_at"
NOT_STORED: Final = (ROW_ID_COLUMN, PACKAGE_TIMESTAMP_COLUMN)
PACKAGE_NAME_TO_COLUMN: Final[dict[str, str]] = {c[2]: c[0] for c in COLUMNS}
TYPE_OF: Final[dict[str, str]] = {c[0]: c[1] for c in COLUMNS}
BUSINESS_COLUMNS: Final[tuple[str, ...]] = tuple(c[0] for c in COLUMNS if c[3] != "-")
POPULATED: Final[dict[str, int]] = {c[0]: c[5] for c in COLUMNS}


# --- DERIVED: the plant a vendor represents (owner 2026-12-09, "Add from LFA1") ---
#: The cleared LFA1 file of the same package. Only its WERKS ("plant") is used.
VENDOR_GENERAL_FILE: Final = (
    "MKVZ/data/mkvz_vendor_general.csv",
    "018217318d5b94245e232c67a69a8bb0230332f678d37dcb0ccf15e586dbb8e4",
    15375,
)
#: Table column, filled by the archive, NOT by the MKVZ list.
PLANT_COLUMN: Final = "plant_code"
PLANT_SOURCE_COLUMN: Final = "plant"
#: Columns the archive fills after the load; the package does not.
DERIVED_COLUMNS: Final[tuple[str, ...]] = (PLANT_COLUMN,)
#: Vendor -> plant, for the 122 list vendors whose LFA1 record names a plant (all
#: internal plant-vendors, one plant each). MEASURED from VENDOR_GENERAL_FILE
#: 2026-12-09: 123 LFA1 rows carry a plant, one per vendor, all 4 characters; vendor
#: 502631 (plant 5900) is not in the MKVZ list and so is not here. A test re-derives
#: this from the file. ⚠ The same literal is in revision 0077; a test asserts equality.
PLANT_BY_VENDOR: Final[dict[str, str]] = {
    "500005": "1000", "500006": "3200", "500007": "3300", "500014": "3900",
    "500024": "5301", "500031": "1040", "500144": "4103", "500504": "1300",
    "500515": "1004", "500540": "2170", "500569": "9999", "500572": "1350",
    "500624": "1500", "500634": "3101", "500635": "3100", "500636": "3000",
    "500637": "3102", "500638": "3400", "500659": "4500", "500669": "3800",
    "500679": "1321", "500689": "3025", "500704": "2180", "500729": "9997",
    "500734": "1520", "500740": "1016", "500754": "9993", "500764": "1550",
    "500819": "5500", "500854": "1125", "500859": "3600", "500894": "1007",
    "500944": "9992", "500990": "4150", "501019": "1038", "501034": "5560",
    "501039": "1451", "501097": "6411", "501098": "6412", "501099": "3700",
    "501104": "6431", "501109": "1455", "501274": "1505", "501314": "7690",
    "501315": "7691", "501316": "7692", "501317": "7696", "501318": "7520",
    "501319": "7521", "501320": "7522", "501321": "7526", "501349": "3110",
    "501350": "3610", "501359": "6416", "501389": "4104", "501404": "5300",
    "501414": "4105", "501415": "4106", "501458": "6220", "501484": "1885",
    "501485": "1886", "501486": "1887", "501487": "1888", "501504": "6401",
    "501513": "6060", "501514": "5100", "501519": "6010", "501520": "6100",
    "501521": "6120", "501522": "6130", "501524": "6280", "501525": "6330",
    "501563": "6221", "501574": "6131", "501575": "6061", "501576": "6101",
    "501599": "3710", "501619": "6281", "501628": "6402", "501704": "1035",
    "501740": "5610", "501754": "6012", "501755": "6062", "501757": "6122",
    "501758": "6132", "501759": "6202", "501760": "6222", "501839": "7510",
    "501955": "6110", "501956": "6240", "502055": "6112", "502056": "6242",
    "502115": "6339", "502116": "6289", "502117": "6249", "502118": "6139",
    "502124": "6119", "502125": "6229", "502126": "6109", "502127": "6369",
    "502128": "6209", "502129": "6129", "502130": "6019", "502131": "6069",
    "502149": "6011", "502216": "6123", "502217": "6124", "502218": "6063",
    "502244": "6064", "502245": "6013", "502246": "6014", "502247": "6203",
    "502248": "6204", "502249": "6133", "502250": "6134", "502251": "6103",
    "502252": "6104", "502284": "5700", "502374": "6223", "502375": "6224",
    "502615": "6114", "502621": "6113",
}
#: List rows that receive a plant (a vendor can appear in several purchasing orgs).
PLANT_ROWS: Final = 196

#: The fill, shared by the importer (bound values; the revision inlines the same pairs).
DERIVE_PLANT_SQL: Final = (
    f"UPDATE {SCHEMA}.{TABLE} t SET {PLANT_COLUMN} = m.plant "  # noqa: S608 - constants; values bound
    "FROM unnest(%s::text[], %s::text[]) AS m(vendor, plant) "
    "WHERE t.vendor_code = m.vendor AND t.dataset_version_id = %s"
)

@dataclass(frozen=True)
class MkvzDataset:
    """The MKVZ report list, measured from the cleared file 2026-12-09."""

    dataset_id: str
    company_code: str
    #: (relative path under the data root, sha256, data rows).
    file: tuple[str, str, int]
    package_timestamp: str
    rows_by_purchasing_organization: Mapping[str, int]
    #: Rows per order_currency ("" = no currency).
    rows_by_currency: Mapping[str, int]
    distinct_vendors: int
    rmb_rows: int
    t_code: str = "MKVZ"
    source_system: str = "SAP-ECC"

    @property
    def rows(self) -> int:
        return self.file[2]


MKVZ_LIST: Final = MkvzDataset(
    dataset_id="MKVZ_6400",
    company_code="6400",
    file=(
        "MKVZ/data/mkvz_purchasing_list.csv",
        "546e8a05433c97227fbc6cd10712bcc196626ee18c3b45cebb2a9c5683dac31d",
        11712,
    ),
    package_timestamp="2026-12-08T09:28:34Z",
    rows_by_purchasing_organization={"9004": 7333, "9009": 2767, "9014": 1612},
    rows_by_currency={
        "INR": 10107, "EUR": 631, "": 556, "USD": 205, "LKR": 156, "CNY": 28, "DKK": 7,
        "JPY": 5, "BRL": 5, "GBP": 4, "CHF": 3, "IQD": 2, "SGD": 2, "XEU": 1,
    },
    distinct_vendors=9728,
    rmb_rows=27,
)

MKVZ_DATASETS: Final[tuple[MkvzDataset, ...]] = (MKVZ_LIST,)
DATASET_BY_ID: Final[dict[str, MkvzDataset]] = {d.dataset_id: d for d in MKVZ_DATASETS}


def by_id(dataset_id: str) -> MkvzDataset:
    return DATASET_BY_ID[dataset_id]
