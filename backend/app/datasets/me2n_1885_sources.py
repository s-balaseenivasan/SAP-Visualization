"""ME2N_1885 - the plant-1885 purchasing extract, every value measured.

Full evidence: `docs/reports/me2n-1885-layout-evidence-2026-12-07.md`.

    rows (real csv.reader)      8,719   (README and reconciliation.csv agree)
    stored                      8,713   (6 rejected whole; see below)
    columns                     69      (every row exactly 69 fields, 0 malformed)
    header convention           LABEL_ONLY
    distinct header cells       69 of 69 - ZERO duplicate labels
    layout verdict              NONE POSSIBLE - no map ships with this extract
    real population 0           23 of 69 columns
    mapped and stored           46
    dates                       MM/DD/YYYY, proven by field maxima
    thousands separator         ","
    currencies                  EUR, INR, LKR, USD

WHY THIS IS A SEPARATE MODULE FROM `me2n_sources.py`
----------------------------------------------------
Same T-Code, and nothing else in common. Measured head to head with
`discover_layout` on both deliverables, 2026-12-07:

    positional header agreement     0 of 69
    shared header strings           6

ME2N_1885 carries SAP's SHORT ALV headings (`Purch.Doc.`, `Doc. Date`,
`Crcy`, `OUn`); ME2N_6400 the LONG descriptive ones (`Purchasing
Document`, `Document Date`, `Currency`, `Order Quantity`). Same fields,
different displayed labels, because the extracting users' ALV settings
differed - the same per-user variation this project already recorded for
date formats and for the UTF-8 BOM.

So R-67 refuses positional transfer (0/69, not merely unproven), and
label transfer is refused too: of the 6 shared strings, `Item` and
`Material` are among the labels ME2N_6400 *duplicates*, so even those
carry no unambiguous meaning across the two files. A map is scoped to its
RUN, never to its T-Code - here in the strongest form yet measured
(FBL1N 6400<->1885 was 1 of 177).

⚠ NO COLUMN MAP SHIPS WITH THIS EXTRACT. There is no `Columns.xlsx`, no
`column_names.csv`, and the `raw/` directory the README promises - *"SAP's
own export, the run result and the attachment check logs"* - DOES NOT
EXIST in either copy (`Data/` or `D:\\SAP\\Data`). So no technical SAP
field name is available for any column, and the delivered header is the
sole authority on the layout.

HOW THE 46 NAMES WERE ESTABLISHED, GIVEN NO MAP
-----------------------------------------------
Not from header resemblance. Each candidate pairing was corroborated
against ME2N_6400's measured value domain for that already-approved
concept, over all 1,198,981 of its rows. Columns with a closed domain
agree exactly:

    purchasing_document_type        100%  (ZI/ZG/ZUB/ZA/ZIN)
    purchasing_document_category    100%
    purchasing_organization_code    100%  (9009/9004)
    purchasing_group_code           100%  (8 of 8 values)
    account_assignment_category     100%  (P/K/F/A)
    item_category                   100%  (0/7)
    order_unit_of_measure           100%  (24 of 24 values)
    stockkeeping_unit               100%  (6 of 6)
    order_price_unit                100%  (24 of 24)
    target/open/released value      100%
    collective_number               100%

High-cardinality IDENTIFIERS are correctly disjoint - `Purch.Doc.`,
`Material`, `Info Rec.`, vendor codes and `Doc. Date` belong to a
different company's data, so a SHARED value would be the surprise. Where
a domain is bounded but incomplete the reason was measured, not waved
through: `Crcy` agrees on 3 of 4 because LKR does not occur in 6400 at
all, and `Tx` holds Sri-Lanka-specific tax codes.

⚠ ONE PAIRING WAS WRONG AND THE MEASUREMENT CAUGHT IT. `I (2)` was first
paired with `item_category_purchasing`. Measured: ME2N_6400's positions
16 and 44 (`item_category` / `item_category_purchasing`) are
byte-identical on the `0/7/3/9` domain, while position 45
(`item_category_external`) carries `''/U/L/D`. ME2N_1885's `I (2)` holds
`''`/`U` - so it is the EXTERNAL representation, and the cross-tab proves
it: `I`=0 <-> `I (2)`='' (7,920 rows) and `I`=7 <-> `I (2)`='U' (793),
with no exceptions. Re-pointed to `item_category_external`.

Owner approved all 46 reused names on 2026-12-07, reusing ME2N_6400's
vocabulary rather than minting a second one for the same concepts - the
one-application-one-standard rule. No name is re-declared here.

⚠ 23 COLUMNS ARE NOT STORED, AND EVERY ONE HAS A REAL POPULATION OF 0.
This is NOT the ME2K treatment, where 39 empty columns were all stored
because a later extract might populate them. The difference is that
ME2N's table already exists with all 69 concepts available, so a future
extract that populates one needs no migration - storing a permanently
NULL column here buys nothing. 13 are empty in every row; the other 10
hold values ONLY in the 6 rejected rows (section below), so they would be
NULL in every stored row regardless.

⚠ `VP Start` AND `VPer.End` ARE NOT DATE COLUMNS HERE. They look like the
validity-period dates ME2N_6400 declares and that `0049` built quarantine
flags for. Measured: their entire content is `0.000` and `0` from the 6
shifted rows - real population 0. Typing them as dates would have built
flags and a date domain for columns holding nothing. The inverse of *"an
empty column's type is absence of evidence"*: a column's apparent
evidence can belong to another column.

THE 6 REJECTED ROWS
-------------------
Owner decision 2026-12-07: quarantine whole, no repair.

Found by a value-domain check on `Crcy`, which held AMOUNTS where ISO
codes belong. In each row every value from position 11 (`To be del.`)
onward is shifted right by one; row 1831 by two (position 10 holds `Paw`,
a unit of measure). All 6 are EXACTLY 69 fields wide, so no structural
check sees them - the file has 0 rows of any other width.

The README blames 7 TABs in `Short Text`, but TAB and shift are
INDEPENDENT: 2 TAB rows (7949, 8520) are perfectly aligned, so the
extractor's rejoin worked where it fired, and row 5845 is shifted with a
clean `Short Text` containing no TAB at all.

⚠ THE RECONCILIATION DOES NOT NOTICE THEM. All 6 carry `0.000`/`0.00` in
both columns SAP supplied grand totals for, so all 8 totals match with or
without them - which is exactly why the defect survived. The damage lands
in `Net Value`, `Net price`, `Type`, `Cat`, `POrg`, `PGr` and ~44 more:
the columns with NO control total. A total that matches because the
suspect rows sum to zero has not tested them.

RECONCILIATION BASIS - SAP'S OWN GRAND TOTAL, 8 OF 8
----------------------------------------------------
`subtotal_rows.csv` carries SAP's ALV grand total, one row per currency.
Its header has 70 columns (`Total_Level` prepended), so its 0-based 13/14
are the item file's `To be del. (2)` and `To be inv. (2)` - established by
summing candidates, NOT assumed from position.

`expected_currency_totals` below is `value_still_to_deliver`, which
matches SAP's figure for all four currencies to the cent over the 8,713
clean rows. `value_still_to_invoice` matches equally and is pinned by a
test rather than duplicated into this field.

⚠ `net_order_value_amount` IS UNRECONCILED AND IS STILL STORED. SAP's
grand total covers only the two still-to-deliver/invoice VALUE columns.
Measured over the clean rows: EUR 2,922,030.34, INR 19,225,296.59,
LKR 1,051,674,036.19, USD 1,454,142.94 - stated as measurements of the
file, never as reconciled totals. Owner decision 2026-12-07: store it,
flagged unreconciled. `UNRECONCILED_AMOUNT_COLUMNS` records that.

⚠ FOUR CURRENCIES, so no single aggregate is valid (R-68). `LKR` is new
to this archive's purchasing data. No conversion is performed.

PLANT, NOT COMPANY CODE
-----------------------
> *"ME2N has no company code field; 1885 is a plant on this system."*
> - README, section Selection

Measured: `Plnt` = `1885` in all 8,719 rows, 1 distinct value, and there
is NO company code column among the 69. `company_code='1885'` below is
therefore the OWNER'S RULING of 2026-12-07, not a measurement - recorded
as such because RLS scopes on `company_code` and the extract supplies a
plant. Company code != plant code remains the rule; this is an approved
assignment for one dataset, never a general equivalence.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Final

from app.datasets.purchasing_sources import PurchasingDataset
from app.importer.conversion import DateForm

#: RAW delivered header cell -> English business column name. Keyed on the
#: header because ME2N_1885's 69 cells are UNIQUE (measured), unlike
#: ME2N_6400's 13 duplicate groups which forced a position map there.
#: Every name was already approved for ME2N_6400; none is re-declared.
COLUMN_MAP: Final[dict[str, str]] = {
    "Source_Line": "source_line_number",
    "Plnt": "plant_code",
    "Purch.Doc.": "purchasing_document_number",
    "Doc. Date": "document_date",
    "D": "deletion_indicator_item",
    "Vendor/supplying plant": "vendor_or_supplying_plant",
    "Item": "purchasing_document_item",
    "Material": "material_code",
    "Short Text": "item_short_text",
    "Quantity": "order_quantity",
    "To be del.": "quantity_still_to_deliver",
    "To be inv.": "quantity_still_to_invoice",
    "To be del. (2)": "value_still_to_deliver",
    "To be inv. (2)": "value_still_to_invoice",
    "Net Value": "net_order_value_amount",
    "Crcy": "document_currency_code",
    "Net price": "net_price_amount",
    "Type": "purchasing_document_type",
    "Cat": "purchasing_document_category",
    "POrg": "purchasing_organization_code",
    "PGr": "purchasing_group_code",
    "A": "account_assignment_category",
    "Matl Group": "material_group_code",
    "I": "item_category",
    # ⚠ EXTERNAL, not `item_category_purchasing`. Domain ''/U matches
    # ME2N_6400 position 45; positions 16/44 carry 0/7/3/9. See module
    # docstring.
    "I (2)": "item_category_external",
    "SLoc": "storage_location_code",
    "OUn": "order_unit_of_measure",
    "Quantity (2)": "quantity_in_stockkeeping_unit",
    "SKU": "stockkeeping_unit",
    "Per": "price_unit",
    "Targ. Val.": "target_value_header_amount",
    "TotOpenVal": "total_open_value_amount",
    "Open value": "open_value_amount",
    "Rel. value": "released_value_amount",
    "Quantity (3)": "target_quantity",
    "OpenTgtQty": "open_target_quantity",
    "Rel. Qty": "quantity_released_to_date",
    "Coll. No.": "collective_number",
    "Number": "number_of_positions",
    "Ctl": "control_indicator",
    "Info Rec.": "purchasing_info_record",
    "IStLoc": "issuing_storage_location",
    "Name of Vendor": "vendor_name",
    "OPU": "order_price_unit",
    "Tx": "tax_code",
    "Notified": "notified_quantity",
}

#: Delivered header cell -> the measured reason it is not stored. Every
#: one has a REAL population of 0 over the 8,713 clean rows.
NOT_STORED: Final[dict[str, str]] = {
    # Empty in every one of the 8,719 delivered rows.
    "Rel": "empty in every one of 8,719 rows",
    "QuotDdln": "empty in every one of 8,719 rows",
    "S": "empty in every one of 8,719 rows",
    "Number (2)": "empty in every one of 8,719 rows",
    "Grp": "empty in every one of 8,719 rows",
    "Strat": "empty in every one of 8,719 rows",
    "Rel.stat": "empty in every one of 8,719 rows",
    "I (3)": "empty in every one of 8,719 rows",
    "Sort No.": "empty in every one of 8,719 rows",
    "Ext.H Cat.": "empty in every one of 8,719 rows",
    "RU": "empty in every one of 8,719 rows",
    "ReqmtPrio.": "empty in every one of 8,719 rows",
    "Smart No.": "empty in every one of 8,719 rows",
    # Populated ONLY in the 6 rejected rows: the apparent content is
    # shift artefact belonging to a different column.
    "POH": "real population 0; all 6 values are shift artefact",
    "Stk Seg.": "real population 0; its 1 value is shift artefact",
    "TrackingNo": "real population 0; its 1 value is shift artefact",
    "Agmt": "real population 0; all 5 values are shift artefact",
    "Item (2)": "real population 0; its 1 value is shift artefact",
    "VP Start": "real population 0; all 6 values are shift artefact, NOT dates",
    "VPer.End": "real population 0; its 1 value is shift artefact, NOT a date",
    "Req. Seg.": "real population 0; all 5 values are shift artefact",
    "ConfItemNo": "real population 0; its 1 value is shift artefact",
    "Tax Jur.": "real population 0; both values are shift artefact",
}

#: `Source_Line` -> the measured reason the row is rejected whole. The
#: `Crcy` value quoted is what the value-domain check found there; the
#: importer re-verifies it, so this list cannot stop matching its reason.
REJECTED_SOURCE_LINES: Final[dict[str, str]] = {
    "1829": "column-shifted right by 1 from position 11; Crcy='6,000.00'",
    "1830": "column-shifted right by 1 from position 11; Crcy='20,000.00'",
    "1831": "column-shifted right by 2 from position 11; Crcy='0.00'",
    "5845": "column-shifted right by 1 from position 11; Crcy='472,500.00'",
    "6111": "column-shifted right by 1 from position 11; Crcy='750.00'",
    "6618": "column-shifted right by 1 from position 11; Crcy='750.00'",
}

#: Amount columns stored for which SAP supplied NO control total. Recorded
#: so a reader cannot assume every stored amount was reconciled.
UNRECONCILED_AMOUNT_COLUMNS: Final[tuple[str, ...]] = (
    "net_order_value_amount",
    "net_price_amount",
)

AMOUNT_COLUMNS: Final[tuple[str, ...]] = (
    "value_still_to_deliver",
    "value_still_to_invoice",
    "net_order_value_amount",
    "net_price_amount",
    "target_value_header_amount",
    "total_open_value_amount",
    "open_value_amount",
    "released_value_amount",
)

QUANTITY_COLUMNS: Final[tuple[str, ...]] = (
    "order_quantity",
    "quantity_still_to_deliver",
    "quantity_still_to_invoice",
    "quantity_in_stockkeeping_unit",
    "target_quantity",
    "open_target_quantity",
    "quantity_released_to_date",
    "notified_quantity",
)

#: ONE real date column. `VP Start`/`VPer.End`/`QuotDdln` are NOT dates
#: here - see the module docstring.
DATE_COLUMNS: Final[tuple[str, ...]] = ("document_date",)

#: SAP's own ALV grand total per currency for `value_still_to_deliver`,
#: reproduced to the cent by summing the 8,713 clean rows.
EXPECTED_CURRENCY_TOTALS: Final[dict[str, Decimal]] = {
    "EUR": Decimal("96202.66"),
    "INR": Decimal("0.00"),
    "LKR": Decimal("11281095.77"),
    "USD": Decimal("24090.16"),
}

#: SAP's grand total for `value_still_to_invoice`. Pinned by test rather
#: than fed to the engine, which reconciles one amount column per run.
EXPECTED_STILL_TO_INVOICE_TOTALS: Final[dict[str, Decimal]] = {
    "EUR": Decimal("85985.91"),
    "INR": Decimal("23134.00"),
    "LKR": Decimal("13931870.36"),
    "USD": Decimal("24690.16"),
}

ME2N_1885: Final = PurchasingDataset(
    dataset_id="ME2N_1885",
    t_code="ME2N",
    # ⚠ THE OWNER'S RULING, NOT A MEASUREMENT. The extract has no company
    # code column; `Plnt` is 1885 in all 8,719 rows. See the module
    # docstring.
    company_code="1885",
    source_system="SAP-ECC",
    relative_path=(
        "ME2N_1885/ME2N_plant1885_201004_202403_items_all_columns.csv"
    ),
    expected_columns=69,
    # Header-keyed: ME2N_1885's 69 cells are unique, so no position map
    # is needed - and none would be licensed, there being no layout
    # verdict to license it (R-67).
    column_map=COLUMN_MAP,
    position_map=None,
    target_schema="materials_management",
    target_table="me2n",
    date_form=DateForm.MM_DD_YYYY,
    # 0 rows failed MM/DD/YYYY parsing and 0 ISO-form values occur -
    # stated from measurement, not left to a default.
    additional_date_forms=(),
    thousands_separator=",",
    # The DELIVERED row count. 8,713 are stored; the 6 rejected rows are
    # counted and reported, never silently dropped.
    measured_rows=8719,
    currency_column="document_currency_code",
    amount_columns=AMOUNT_COLUMNS,
    quantity_columns=QUANTITY_COLUMNS,
    date_columns=DATE_COLUMNS,
    expected_currency_totals=EXPECTED_CURRENCY_TOTALS,
    # ⚠ NOT `net_order_value_amount`, which SAP supplied no total for.
    # `expected_currency_totals` above is SAP's grand total for THIS
    # column, so the reconciliation compares like with like (R-68).
    reconciled_amount_column="value_still_to_deliver",
    # Its own, because the mapping is genuinely different from
    # ME2N_6400's - see `proposed_mapping_version` in
    # `purchasing_sources.py`. Still a PROPOSED version: approval of the
    # 46 names is recorded in the allow-list, never on the rows.
    proposed_mapping_version="purchasing-me2n-1885-proposed-v1",
    # Not stored, so not declared here; `NOT_STORED` carries the reasons.
    empty_in_every_row=(),
    source_line_column="Source_Line",
    rejected_source_lines=REJECTED_SOURCE_LINES,
    title="Purchase Orders by PO Number (ME2N), plant 1885 (Colombo)",
    module="Purchasing",
)
