"""ME2N_6400 - the purchasing source spec, every value measured.

WHY A SEPARATE MODULE AND A SEPARATE TABLE
------------------------------------------
Owner decision, 2026-12-07: ME2N loads `purchasing.me2n`, its own fact
table, and stores **one column per byte-identical twin pair**.

ME2N is the archive's second purchasing extract. It is NOT ME2K with
different rows: ME2K delivers 122 columns with 122 **unique** header
cells, ME2N delivers 83 columns with **13 duplicate header groups**.
That difference is structural, not cosmetic - see POSITION_MAP below.

EVERYTHING HERE WAS MEASURED FROM THE DELIVERED FILE
----------------------------------------------------
Measured 2026-12-07; full evidence in
`docs/reports/me2n-6400-layout-evidence-2026-12-07.md`.

    rows                    1,198,981  (real csv.reader; workbook agrees)
    columns                 83         (every row exactly 83 fields)
    row-width distribution  {83: 1198981} - 0 malformed, 0 long rows
    header convention       LABEL_ONLY
    duplicate header groups 13
    layout verdict          POSITION_VERIFIED 83/83 vs Columns.xlsx
    empty in every row      9          (workbook `Summary` agrees exactly)
    purchasing documents    202,574
    dates                   MM/DD/YYYY
    thousands separator     ","
    BSTYP                   F 1,173,726 | L 25,255
    BUKRS                   ABSENT from the layout

⚠ A HEADER-KEYED COLUMN MAP CANNOT REPRESENT THIS EXTRACT, so this
dataset declares `position_map` and leaves `column_map` empty. The
importer resolves a header-keyed map with `column_map.get(cell)` while
enumerating the header, so where a cell repeats the LAST position
carrying it wins and the earlier members are dropped **with no error**.
ME2K's cells are unique so that is safe there; here it would silently
mis-bind 13 columns. `import_purchasing` now refuses a duplicate-header
dataset that declares no `position_map`, so this is enforced rather than
merely documented.

⚠ POSITIONAL RESOLUTION IS LICENSED HERE AND NOT BY DEFAULT.
`validate_layout` returns **POSITION_VERIFIED 83/83** for ME2N_6400,
re-measured 2026-12-07 from the delivered file, which is what R-67
requires. FBL1N_6400 agrees at **1 of 177** and must never use this
mechanism. Positions are **1-BASED**, matching `discover_layout`.

⚠ 12 TWIN PAIRS ARE BYTE-IDENTICAL IN ALL 1,198,981 ROWS and one member
of each is stored, per the owner's decision. Every dropped position is
recorded in DROPPED_POSITIONS with its technical name and the reason -
a dropped column must be a documented decision, never an omission.
Equal populated counts were re-verified for all 12 pairs.

⚠ POSITIONS 8 AND 41 ARE NOT A MEASURED TWIN PAIR. Both carry the
header `PO history/release documentation` and both are populated in **0
of 1,198,981 rows**. Position 41 names `ICON_PO_HIST` (ALV presentation
markup); position 8 names no technical field at all. The other 12 pairs
are safe to collapse because they are *populated and identical*; these
two are *empty*, which is absence of evidence that they are the same
field. Neither is stored, and both are recorded above.

⚠ 7 STORED COLUMNS ARE EMPTY IN EVERY ROW AND ARE STILL STORED. Never
silently discard a source field: a later extraction may populate one,
and a column absent from the table cannot receive it without a
migration. All 7 are typed `text` - a single observed value, or none at
all, is no evidence of a type.

⚠ `document_date` (BLDAT) AND `purchase_order_date` (BEDAT) ARE STORED
SEPARATELY. They are populated in every row and **equal in every row,
0 differences over all 1,198,981** - which is evidence, not equivalence
(the `LIFNR`/`U_LIFNR` precedent is explicit). Q27 approved the NAME
`purchase_order_date`; the semantics ruling is still **PENDING**, so the
two columns are kept distinct and neither collapses into the other.

⚠ `item_category_purchasing` (PSTYP) AND `item_category_external`
(EPSTP) ARE STORED SEPARATELY. Measured as a 1:1 encoding map with 0
exceptions, but they are distinct SAP fields and EPSTP is populated in
508,339 rows against PSTYP's 1,198,981.

⚠ `RMB` (367 rows) AND `CNY` (2 rows) ARE BOTH PRESENT AND DISTINCT.
Q19: `CNY` is the standardised reporting code, the source value is
preserved in `source_currency_code`, and **no monetary conversion** is
performed anywhere in this chain.

⚠ 19 ROWS CARRY A BLANK CURRENCY CODE AND LOAD NORMALLY WITH NULL.
Cross-checked at the owner's request against company code and plant
code: all 19 are 2 documents of type `ZUB` under company 6400, and
**all eight monetary columns are 0.00 in every one of them**, so R-68's
cross-currency hazard does not arise. Recorded as ABSENT (NULL), not
quarantined (that would report a defect that is not there) and not
defaulted to INR (that would fabricate a business fact). They are
excluded from per-currency totals. The workbook corroborates
independently: its `Per month` sheet writes those rows with an empty
currency code and an amount of `0.00`, in exactly the two months
measured from the CSV (2017-11, 2024-03).

RECONCILIATION BASIS
--------------------
`expected_currency_totals` is `NETWR` summed per currency over the whole
population, and it is an INDEPENDENT control total, not a figure
compared against itself: the workbook's `Per month` sheet publishes net
order value per currency for each of 177 months, and summing those
months reproduces **all 12 currency groups to the cent with 0
differences**, while the same 177 months sum to exactly 1,198,981 PO
item lines. 0 NETWR values were unparseable.

⚠ NO QUANTITY EXPECTATION IS DECLARED, DELIBERATELY. The ME2N workbook
publishes no quantity control total, and deriving one from the file
about to be loaded would compare a figure against itself -
`DatabaseQuantities` refuses exactly that by construction. With no
expectation supplied the verdict is `NOT_MEASURED`, never a pass.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Final

from app.datasets.purchasing_sources import PurchasingDataset
from app.importer.conversion import DateForm

POSITION_MAP: Final[dict[int, str]] = {
    1: "release_indicator",  # FRGKZ
    2: "release_state",  # FRGZU
    3: "purchasing_document_number",  # EBELN
    4: "purchasing_document_item",  # label: Item
    5: "purchasing_document_type",  # BSART
    6: "purchasing_document_category",  # BSTYP
    7: "purchasing_group_code",  # EKGRP
    9: "document_date",  # BLDAT
    10: "vendor_or_supplying_plant",  # label: Supplier/Supplying Plant
    11: "purchasing_organization_code",  # EKORG
    12: "material_code",  # label: Material
    13: "item_short_text",  # TXZ01
    14: "material_group_code",  # MATKL
    15: "deletion_indicator_item",  # LOEKZ
    16: "item_category",  # label: Item Category
    17: "account_assignment_category",  # KNTTP
    18: "plant_code",  # WERKS
    19: "storage_location_code",  # LGORT
    20: "order_quantity",  # label: Order Quantity
    21: "order_unit_of_measure",  # MEINS
    22: "quantity_in_stockkeeping_unit",  # label: Quantity in SKU
    23: "stockkeeping_unit",  # label: Stockkeeping unit
    24: "net_price_amount",  # NETPR
    25: "document_currency_code",  # label: Currency
    26: "quantity_still_to_invoice",  # label: Still to be invoiced (qty)
    27: "value_still_to_invoice",  # label: Still to be invoiced (val.)
    28: "quantity_still_to_deliver",  # label: Still to be delivered (qty)
    29: "value_still_to_deliver",  # label: Still to be delivered (value)
    30: "purchase_order_date",  # BEDAT
    39: "net_order_value_amount",  # NETWR
    42: "stock_segment",  # SGT_SCAT
    44: "item_category_purchasing",  # PSTYP
    45: "item_category_external",  # EPSTP
    46: "requirement_tracking_number",  # BEDNR
    49: "price_unit",  # PEINH
    50: "outline_agreement_number",  # KONNR
    51: "principal_agreement_item",  # KTPNR
    52: "target_value_header_amount",  # KTWRT
    53: "total_open_value_amount",  # OFZWT
    54: "open_value_amount",  # KTWTO
    55: "released_value_amount",  # KTWTR
    56: "target_quantity",  # KTMNG
    57: "open_target_quantity",  # OFZMG
    58: "quantity_released_to_date",  # KTMGR
    59: "validity_period_start_date",  # KDATB
    60: "validity_period_end_date",  # KDATE
    61: "quotation_deadline_date",  # AGDAT
    62: "rfq_status",  # STATU
    63: "collective_number",  # SUBMI
    64: "number_of_positions",  # AZPOS
    65: "control_indicator",  # BSAKZ
    66: "purchasing_info_record",  # INFNR
    67: "package_number",  # PACKNO
    68: "release_group",  # FRGGR
    69: "release_strategy",  # FRGSX
    70: "issuing_storage_location",  # RESLO
    71: "vendor_name",  # VENDOR_NAME
    72: "order_price_unit",  # BPRME
    73: "tax_code",  # MWSKZ
    74: "tax_jurisdiction_code",  # TXJCD
    75: "incomplete_indicator",  # MEMORY
    76: "notified_quantity",  # LAMNG
    77: "requirement_segment",  # SGT_RCAT
    78: "configurable_item_number",  # EXLIN
    79: "external_sort_number",  # EXSNR
    80: "external_hierarchy_category",  # EHTYP
    81: "requirement_urgency",  # PRIO_URG
    82: "requirement_priority",  # PRIO_REQ
    83: "smart_number",  # LONGNUM
}

DROPPED_POSITIONS: Final[dict[int, str]] = {
    31: ("SUPERFIELD: byte-identical to position 10 (Supplier/Supplying Plant) in all 1,198,981 rows; one stored as "
          "vendor_or_supplying_plant"),
    32: ("EBELP: byte-identical to position 4 (Item) in all 1,198,981 rows; one stored as "
          "purchasing_document_item"),
    33: ("EMATN: byte-identical to position 12 (Material) in all 1,198,981 rows; one stored as "
          "material_code"),
    34: ("MENGE: byte-identical to position 20 (Order Quantity) in all 1,198,981 rows; one stored as "
          "order_quantity"),
    35: ("MGLIEF: byte-identical to position 28 (Still to be delivered (qty)) in all 1,198,981 rows; one stored as "
          "quantity_still_to_deliver"),
    36: ("MGINV: byte-identical to position 26 (Still to be invoiced (qty)) in all 1,198,981 rows; one stored as "
          "quantity_still_to_invoice"),
    37: ("WTLIEF: byte-identical to position 29 (Still to be delivered (value)) in all 1,198,981 rows; one stored as "
          "value_still_to_deliver"),
    38: ("WTINV: byte-identical to position 27 (Still to be invoiced (val.)) in all 1,198,981 rows; one stored as "
          "value_still_to_invoice"),
    40: ("WAERS: byte-identical to position 25 (Currency) in all 1,198,981 rows; one stored as "
          "document_currency_code"),
    43: ("FRGKE: byte-identical to position 1 (FRGKZ) in all 1,198,981 rows; one stored as "
          "release_indicator"),
    47: ("LAGMG: byte-identical to position 22 (Quantity in SKU) in all 1,198,981 rows; one stored as "
          "quantity_in_stockkeeping_unit"),
    48: ("LMEIN: byte-identical to position 23 (Stockkeeping unit) in all 1,198,981 rows; one stored as "
          "stockkeeping_unit"),
    8: ("duplicate of the position-41 header with no technical name and "
        "0 of 1,198,981 rows populated; not business data"),
    41: ("ICON_PO_HIST: ALV presentation markup, 0 of 1,198,981 rows "
         "populated; icon columns are presentation, never a business value"),
}

AMOUNT_COLUMNS: Final[tuple[str, ...]] = (
    "net_price_amount",
    "value_still_to_invoice",
    "value_still_to_deliver",
    "net_order_value_amount",
    "target_value_header_amount",
    "total_open_value_amount",
    "open_value_amount",
    "released_value_amount",
)
QUANTITY_COLUMNS: Final[tuple[str, ...]] = (
    "order_quantity",
    "quantity_in_stockkeeping_unit",
    "quantity_still_to_invoice",
    "quantity_still_to_deliver",
    "target_quantity",
    "open_target_quantity",
    "quantity_released_to_date",
    "notified_quantity",
)
DATE_COLUMNS: Final[tuple[str, ...]] = (
    "document_date",
    "purchase_order_date",
    "validity_period_start_date",
    "validity_period_end_date",
    "quotation_deadline_date",
)
EMPTY_IN_EVERY_ROW: Final[tuple[str, ...]] = (
    "stock_segment",   # SGT_SCAT
    "quotation_deadline_date",   # AGDAT
    "rfq_status",   # STATU
    "requirement_segment",   # SGT_RCAT
    "configurable_item_number",   # EXLIN
    "external_hierarchy_category",   # EHTYP
    "smart_number",   # LONGNUM
)

#: Source currency code as delivered -> measured sum of `NETWR` over the
#: whole population. Reconciled to the cent against the workbook's 177
#: per-month control totals (0 differences, all 12 groups).
#: ⚠ `RMB` and `CNY` are BOTH here and are NOT combined: Q19 makes `CNY`
#: the reporting code while the source value is preserved, and no
#: conversion is performed. The blank-currency group is excluded - its
#: 19 rows carry 0.00 in all eight monetary columns.
EXPECTED_CURRENCY_TOTALS: Final[dict[str, Decimal]] = {
    "BRL": Decimal("683811.09"),
    "CHF": Decimal("61200.00"),
    "CNY": Decimal("110652172.00"),
    "DKK": Decimal("63379.89"),
    "EUR": Decimal("888052746.52"),
    "GBP": Decimal("704165.27"),
    "INR": Decimal("363196884355.96"),
    "JPY": Decimal("1343124985"),
    "RMB": Decimal("81974537.34"),
    "SGD": Decimal("143037.20"),
    "USD": Decimal("1162916237.63"),
}


ME2N_6400: Final = PurchasingDataset(
    dataset_id="ME2N_6400",
    t_code="ME2N",
    company_code="6400",
    source_system="SAP-ECC",
    relative_path="ME2N_6400/ME2N_6400_2009-07-01_2024-03-31.csv",
    expected_columns=83,
    # ⚠ EMPTY ON PURPOSE. 13 duplicate header groups make a header-keyed
    # map unable to express this layout; `position_map` is the authority
    # and the importer refuses this dataset without it.
    column_map={},
    position_map=POSITION_MAP,
    dropped_positions=DROPPED_POSITIONS,
    target_schema="materials_management",
    target_table="me2n",
    date_form=DateForm.MM_DD_YYYY,
    # 0 rows failed MM/DD/YYYY parsing, so this is stated from
    # measurement rather than left to a default.
    additional_date_forms=(),
    thousands_separator=",",
    measured_rows=1198981,
    currency_column="document_currency_code",
    amount_columns=AMOUNT_COLUMNS,
    quantity_columns=QUANTITY_COLUMNS,
    date_columns=DATE_COLUMNS,
    expected_currency_totals=EXPECTED_CURRENCY_TOTALS,
    empty_in_every_row=EMPTY_IN_EVERY_ROW,
    title="Purchase Orders by PO Number (ME2N), company 6400",
    module="Purchasing",
)
