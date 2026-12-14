"""ME2K_6400 - the purchasing source spec, every value measured.

WHY A SEPARATE MODULE
---------------------
ME2K is the archive's third fact shape. `app/datasets/real_fi.py` describes
the FI datasets and `logistics_sources.py` the ZFI114 stock-transfer
extract; neither can hold ME2K, whose 122 columns carry **both** money
(9 amount columns across 10 currencies) and quantity (9 columns) on the
same row, against `purchasing.document_item` (migration `0044`).

EVERYTHING HERE WAS MEASURED, NOT INFERRED FROM `Columns.xlsx`
-------------------------------------------------------------
Full evidence: `docs/reports/me2k-6400-import-evidence-2026-12-07.md`.

    rows                    626,621   (CSV, real csv.reader; workbook agrees)
    columns                 122       (every row exactly 122 fields, 0 malformed)
    header convention       LABEL_ONLY
    distinct header cells   122 of 122 - ZERO duplicate labels
    layout verdict          POSITION_VERIFIED 122/122 vs Columns.xlsx
    empty in every row      39        (workbook `Summary` agrees exactly)
    dates                   MM/DD/YYYY, proven by field maxima
    thousands separator     ","       (478,297 values carry one)
    max text length         46

⚠ THE MAP IS KEYED ON THE **RAW DELIVERED HEADER CELL**, not on the
discovered `label` and never on a position. Two reasons, both measured
in this project: `_BARE_TECH` (`^[A-Z][A-Z0-9_]{1,29}$`) misclassifies a
short all-caps cell as a technical name and discards the label (the
`UOM` defect), and resolving by position is licensed only for a
`POSITION_VERIFIED` layout (R-67) - which ME2K happens to be, but the map
does not rely on it. ME2K's 122 header cells are **unique**, unlike
FBL1N_6400 (4 duplicate groups) and ME2N_6400 (13), so no tie-break is
needed at all.

⚠ `purchasing_document_number`, NOT `purchase_order_number`. In ME2N,
`BSTYP` carries `F` (purchase order, 1,173,726 rows) **and** `L`
(scheduling agreement, 25,255), so `EBELN` is a purchasing document.
Whether ME2K's population is similarly mixed has **not** been measured,
which is itself the reason not to assert "purchase order".

⚠ 39 COLUMNS ARE EMPTY IN EVERY ROW AND ALL 39 ARE STILL MAPPED AND
STORED. Never silently discard a source field: an empty column here may
be populated in a later extraction, and a column absent from the table
cannot receive it without a migration. `purchase_order_history_icon`
(`ICON_PO_HIST`) is ALV presentation markup, kept as provenance and never
offered as a business value.

⚠ `RMB` IS PRESENT (342 rows) AND IS NOT ISO 4217. Q19: `CNY` is the
standardised reporting code, the source value is preserved, and **no
monetary conversion** is performed here.

RECONCILIATION BASIS
--------------------
`expected_records` is the workbook's figure, which the CSV measurement
independently reproduces. `expected_currency_totals` is `NETWR` summed
per currency over the whole population; the per-year breakdown was
compared against `Validation_Reconciliation.xlsx` -> `Per period` and
matched **71 of 71** year x currency totals with **0 differences**
before any import ran.

⚠ NO QUANTITY EXPECTATION IS DECLARED, DELIBERATELY. The ME2K workbook
publishes no quantity control total, and deriving one from the file about
to be loaded would compare a figure against itself -
`DatabaseQuantities` refuses exactly that by construction. With no
expectation supplied the verdict is `NOT_MEASURED`, never a pass.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.importer.conversion import DateForm


@dataclass(frozen=True)
class PurchasingDataset:
    """One purchasing extract and everything measured about it."""

    dataset_id: str
    t_code: str
    company_code: str
    source_system: str
    relative_path: str
    expected_columns: int
    #: RAW delivered header cell -> English business column name.
    column_map: dict[str, str]
    date_form: DateForm
    additional_date_forms: tuple[DateForm, ...]
    thousands_separator: str | None
    measured_rows: int | None
    amount_columns: tuple[str, ...]
    quantity_columns: tuple[str, ...]
    date_columns: tuple[str, ...]
    currency_column: str
    #: ISO/source currency code -> measured sum of `net_order_value_amount`.
    #: `None` = SAP published NO control total for any amount (ME2J), so the money verdict is
    #: NOT_MEASURED. Never `{}` for that: an empty mapping compares every currency to zero and
    #: reports AMOUNT_DIFFERENCE on a correct load.
    expected_currency_totals: dict[str, Decimal] | None
    #: Columns measured EMPTY in every one of the source rows. Stored
    #: anyway; recorded so a later extract populating one is visible as a
    #: change rather than a surprise.
    empty_in_every_row: tuple[str, ...]
    title: str
    module: str
    #: 1-BASED DELIVERED POSITION -> English business column name, for an
    #: extract whose header cells are NOT unique. When set, this is the
    #: authority and `column_map` is ignored for resolution.
    #:
    #: ⚠ REQUIRED FOR ME2N_6400 AND LICENSED ONLY BY ITS LAYOUT VERDICT.
    #: `column_map` is keyed on the raw header cell, and the importer
    #: resolves it with `column_map.get(cell)` while enumerating the
    #: header - so where a cell repeats, the LAST position carrying it
    #: wins and the others are dropped with no error. ME2K's 122 header
    #: cells are unique, so that is safe there. ME2N_6400 has **13
    #: duplicate header groups** (measured), which a header-keyed dict
    #: cannot represent at all: 13 columns would be silently mis-bound.
    #:
    #: Positional resolution is licensed here and nowhere by default:
    #: `validate_layout` returns **POSITION_VERIFIED 83/83** for
    #: ME2N_6400 against `Columns.xlsx`, re-measured 2026-12-07 from the
    #: delivered file. R-67 permits positional transfer for exactly that
    #: verdict. FBL1N_6400 is 1/177 and must never use this field.
    #:
    #: Positions are 1-BASED, matching `discover_layout`.
    position_map: dict[int, str] | None = None
    #: The fact table this extract loads into. Defaults to ME2K's
    #: `purchasing.document_item` so that dataset is unchanged; ME2N
    #: declares its own table per the owner's decision.
    target_schema: str = "purchasing"
    target_table: str = "document_item"
    #: Delivered positions NOT stored, each with the measured reason.
    #: Recorded so a dropped column is a documented decision rather than
    #: an omission - `Never silently discard source records or fields`.
    dropped_positions: dict[int, str] | None = None
    #: Column whose value identifies a row in the DELIVERED file, stored
    #: as sourced. ME2N_1885 carries `Source_Line` (SAP's own ALV export
    #: line); ME2N_6400 and ME2K_6400 carry nothing equivalent, so this
    #: stays `None` for them and the column is left NULL.
    #: The amount column the monetary reconciliation measures.
    #:
    #: ⚠ WAS HARDCODED TO `net_order_value_amount` AND THAT IS WRONG FOR
    #: ME2N_1885. Measured 2026-12-07: its first full import reported
    #: `AMOUNT_DIFFERENCE` with correct data, because the engine summed
    #: `net_order_value_amount` and compared it against SAP's grand
    #: total for `value_still_to_deliver` - two different financial
    #: meanings, which is exactly the R-68 error ("never interchange
    #: amount fields"). ME2N_1885's ALV grand total covers only the two
    #: still-to-deliver/invoice VALUE columns; `net_order_value_amount`
    #: has no control total at all, so reconciling it is impossible and
    #: comparing it to another column's total is meaningless.
    #:
    #: ME2K_6400 and ME2N_6400 keep `net_order_value_amount`, which is
    #: what their workbooks publish totals for - so the default
    #: preserves their behaviour exactly.
    #: The mapping version this dataset's rows carry, when it differs
    #: from the shared `PROPOSED_MAPPING_VERSION`. `None` means use the
    #: shared one, so ME2K_6400 and ME2N_6400 are unchanged.
    #:
    #: ⚠ ME2N_1885 names its own because its mapping genuinely differs:
    #: 0 of 69 header positions agree with ME2N_6400, it stores 46
    #: columns rather than 69, and it reconciles a different amount
    #: column. Recording both under one version would claim a sameness
    #: that was measured false - and bumping the shared constant would
    #: have changed the identity of ME2N_6400's 1,198,981 PUBLISHED
    #: rows.
    proposed_mapping_version: str | None = None
    reconciled_amount_column: str = "net_order_value_amount"
    source_line_column: str | None = None
    #: Source line numbers REJECTED WHOLE, each with the measured reason.
    #:
    #: ⚠ KEYED ON A MEASURED VALUE, NOT ON A STRUCTURAL PROPERTY. The
    #: existing row-level rejection fires on `len(row) != len(header)`,
    #: which cannot see ME2N_1885's 6 column-shifted rows: measured
    #: 2026-12-07, all 6 are EXACTLY 69 fields wide and the file has 0
    #: rows of any other width. A shift that preserves the field count
    #: is invisible to every structural detector in this project - the
    #: extractor's own 9 SAP checks, including *"Lines longer than the
    #: heading: 0"*, all passed.
    #:
    #: The rows were found by a value-domain check: `Crcy` held
    #: AMOUNTS (`472,500.00`, `750.00`) where ISO codes belong, because
    #: every value from position 11 onward is shifted right by one (by
    #: two in row 1831). No repair is performed - two shift widths, no
    #: in-row discriminator, and row 5845 is shifted with no TAB at all,
    #: so sliding values back would write a reconstructed `Net price`,
    #: `Type` and `Cat` into the archive as sourced business facts.
    #:
    #: Listed EXPLICITLY rather than detected, so the set is a recorded
    #: owner decision (approved 2026-12-07) that cannot silently grow or
    #: shrink. The importer VERIFIES each listed row still fails the
    #: value-domain check it was listed for, and REFUSES if one does not
    #: - a hardcoded exclusion list that stops matching its reason is a
    #: silent discard.
    rejected_source_lines: dict[str, str] | None = None

    @property
    def expected_stored_records(self) -> int | None:
        """Delivered rows MINUS the rows declared rejected whole.

        The number that should be in the table after a full import, as
        distinct from `measured_rows`, which is what the file holds.
        Conflating the two made ME2N_1885's first full import report a
        quantity `DIFFERENCE` of exactly 6 - the six quarantined rows -
        on a load that was correct.

        `None` stays `None`: a dataset with no measured row count
        expects nothing, and the verdict is `NOT_MEASURED` rather than
        a pass.
        """
        if self.measured_rows is None:
            return None
        return self.measured_rows - len(self.rejected_source_lines or {})


ME2K_6400 = PurchasingDataset(
    dataset_id="ME2K_6400",
    t_code="ME2K",
    company_code="6400",
    source_system="SAP-ECC",
    relative_path="ME2K_6400/ME2K_6400_2009-07-01_2024-03-31.csv",
    expected_columns=122,
    date_form=DateForm.MM_DD_YYYY,
    # None observed. An ISO-form value appears in FBL1N's Document Date
    # alongside the slash form, so this is stated from measurement rather
    # than left to a default: 0 rows failed MM/DD/YYYY parsing.
    additional_date_forms=(),
    thousands_separator=",",
    measured_rows=626621,
    currency_column="document_currency_code",
    title="Purchasing Documents by Cost Center",
    module="purchasing",
    column_map={
        "Document Date": "purchase_order_date",  # -
        "Purchasing Document": "purchasing_document_number",  # -
        "Vendor/supplying plant": "vendor_or_supplying_plant",  # -
        "Cost Center": "cost_center",  # -
        "Short Text": "item_short_text",  # -
        "Material Group": "material_group_code",  # -
        "Deletion Indicator (LOEKZ)": "deletion_indicator_item",  # LOEKZ
        "Plant": "plant_code",  # -
        "Order Quantity": "order_quantity",  # -
        "Order Unit": "order_unit_of_measure",  # -
        "Net price": "net_price_amount",  # -
        "Currency": "document_currency_code",  # -
        "Still to be delivered (qty)": "quantity_still_to_deliver",  # -
        "Still to be invoiced (qty)": "quantity_still_to_invoice",  # -
        "Still to be delivered (value)": "value_still_to_deliver",  # -
        "Still to be invoiced (val.)": "value_still_to_invoice",  # -
        "Item (EBELP)": "purchasing_document_item",  # EBELP
        "Material": "material_code",  # -
        "Acc. assgt quantity": "account_assignment_quantity",  # -
        # Renamed by revision 0068 (owner 2026-12-09): it is EKKN-NETWR, the account
        # assignment's net value, not the item's order value.
        "Net Order Value": "account_assignment_net_value_amount",  # -
        "Open value": "open_value_amount",  # -
        "Total open value": "total_open_value_amount",  # -
        "WBS Element": "wbs_element_internal_id",  # -
        "Order": "order_number",  # -
        "Profit Center": "profit_center",  # -
        "G/L Account": "gl_account_code",  # -
        "Name of Vendor": "vendor_name",  # -
        "Purchasing Group": "purchasing_group_code",  # -
        "Purch. Organization": "purchasing_organization_code",  # -
        "Goods recipient": "goods_recipient",  # -
        "Lease-Out": "lease_out",  # -
        "Order Price Unit": "order_price_unit",  # -
        "WBS element": "wbs_element_code",  # -
        "Asset": "asset_number",  # -
        "Subnumber": "asset_subnumber",  # -
        "Acct Assignment Cat.": "account_assignment_category",  # -
        "Activity Type": "activity_type",  # -
        "Budget Period": "budget_period",  # -
        "Building": "building",  # -
        "Business Area": "business_area_code",  # -
        "Business Entity": "business_entity",  # -
        "Business Process": "business_process",  # -
        "Change ID": "change_id",  # -
        "Collective Number": "collective_number",  # -
        "Commitment Item": "commitment_item",  # -
        "Configurable Item Number": "configurable_item_number",  # -
        "Contract Number": "contract_number",  # -
        "Control indicator": "control_indicator",  # -
        "Controlling Area": "controlling_area_code",  # -
        "Correction items": "correction_items",  # -
        "Correction Object": "correction_object",  # -
        "Counter (APLZL)": "counter_routing",  # APLZL
        "Counter (APLZL_ORD)": "counter_routing_order",  # APLZL_ORD
        "Created on": "created_on_date",  # -
        "Deletion Indicator (LOEKZ_K)": "deletion_indicator_account_assignment",  # LOEKZ_K
        "Distribution (%)": "distribution_percentage",  # -
        "Document item": "document_item",  # -
        "Earmarked Funds": "earmarked_funds",  # -
        "Ext.Hierarchy Category": "external_hierarchy_category",  # -
        "External Sort Number": "external_sort_number",  # -
        "Functional Area": "functional_area",  # -
        "Fund": "fund",  # -
        "Funds Center": "funds_center",  # -
        "Grant": "grant_number",  # -
        "Incomplete": "incomplete_indicator",  # -
        "Issuing Storage Loc.": "issuing_storage_location",  # -
        "Item (VBELP)": "sales_document_item",  # VBELP
        "Item Category (PSTYP)": "item_category_purchasing",  # PSTYP
        "Item Category (EPSTP)": "item_category_external",  # EPSTP
        "Land": "land",  # -
        "Management Contract": "management_contract",  # -
        "Network": "network_number",  # -
        "No. of Positions": "number_of_positions",  # -
        "Non-deductible": "non_deductible_amount",  # -
        "Notified Quantity": "notified_quantity",  # -
        "Open Target Quantity": "open_target_quantity",  # -
        "Operation/Activity": "operation_activity",  # -
        "Outline Agreement": "outline_agreement_number",  # -
        "Package number": "package_number",  # -
        "Partner": "partner",  # -
        "PO history/release documentation": "purchase_order_history_icon",  # -
        "Price Unit": "price_unit",  # -
        "Principal Agmt Item": "principal_agreement_item",  # -
        "Profitab. Segmt No.": "profitability_segment_number",  # -
        "Purch. Doc. Category": "purchasing_document_category",  # -
        "Purchasing Doc. Type": "purchasing_document_type",  # -
        "Purchasing Info Rec.": "purchasing_info_record",  # -
        "Qty Released to Date": "quantity_released_to_date",  # -
        "Quantity in SKU": "quantity_in_stockkeeping_unit",  # -
        "Quotation Deadline": "quotation_deadline_date",  # -
        "Real Estate Key": "real_estate_key",  # -
        "Recovery Indicator": "recovery_indicator",  # -
        "Reference Date": "reference_date",  # -
        "Release group": "release_group",  # -
        "Release indicator": "release_indicator",  # -
        "Release status": "release_status",  # -
        "Release Strategy": "release_strategy",  # -
        "Released value": "released_value_amount",  # -
        "Rental Unit": "rental_unit",  # -
        "Req. Tracking Number": "requirement_tracking_number",  # -
        "Reqmt Priority": "requirement_priority",  # -
        "Requirement Segment": "requirement_segment",  # -
        "Requirement Urgency": "requirement_urgency",  # -
        "RFQ status": "rfq_status",  # -
        "Routing number for operations (AUFPL)": "routing_number",  # AUFPL
        "Routing number for operations (AUFPL_ORD)": "routing_number_order",  # AUFPL_ORD
        "Schedule Line Number": "schedule_line_number",  # -
        "SD Document": "sales_document_number",  # -
        "Seq. No. of Account Assgt": "account_assignment_sequence_number",  # -
        "Service Charge Key": "service_charge_key",  # -
        "Settlement Unit": "settlement_unit",  # -
        "Smart Number": "smart_number",  # -
        "Stock Segment": "stock_segment",  # -
        "Stockkeeping unit": "stockkeeping_unit",  # -
        "Storage Location": "storage_location_code",  # -
        "Target Quantity": "target_quantity",  # -
        "Target Val. (Header)": "target_value_header_amount",  # -
        "Tax code": "tax_code",  # -
        "Tax Jurisdiction": "tax_jurisdiction_code",  # -
        "Unloading Point": "unloading_point",  # -
        "Validity Per. Start": "validity_period_start_date",  # -
        "Validity Period End": "validity_period_end_date",  # -
    },
    amount_columns=(
        "net_price_amount",
        "value_still_to_deliver",
        "value_still_to_invoice",
        "account_assignment_net_value_amount",
        "open_value_amount",
        "total_open_value_amount",
        "non_deductible_amount",
        "released_value_amount",
        "target_value_header_amount",
    ),
    quantity_columns=(
        "order_quantity",
        "quantity_still_to_deliver",
        "quantity_still_to_invoice",
        "account_assignment_quantity",
        "notified_quantity",
        "open_target_quantity",
        "quantity_released_to_date",
        "quantity_in_stockkeeping_unit",
        "target_quantity",
    ),
    date_columns=(
        "purchase_order_date",
        "created_on_date",
        "quotation_deadline_date",
        "reference_date",
        "validity_period_start_date",
        "validity_period_end_date",
    ),
    expected_currency_totals={
        "CHF": Decimal("0.00"),
        "DKK": Decimal("0.00"),
        "EUR": Decimal("1066340.20"),
        "GBP": Decimal("0.00"),
        "INR": Decimal("10630800935.46"),
        "JPY": Decimal("0"),
        "LKR": Decimal("0.00"),
        "RMB": Decimal("0.00"),
        "SGD": Decimal("0.00"),
        "USD": Decimal("9459739.98"),
    },
    empty_in_every_row=(
        "lease_out",
        "activity_type",
        "budget_period",
        "building",
        "business_entity",
        "business_process",
        "change_id",
        "commitment_item",
        "configurable_item_number",
        "contract_number",
        "correction_items",
        "correction_object",
        "deletion_indicator_account_assignment",
        "earmarked_funds",
        "external_hierarchy_category",
        "functional_area",
        "fund",
        "funds_center",
        "grant_number",
        "land",
        "management_contract",
        "network_number",
        "operation_activity",
        "partner",
        "purchase_order_history_icon",
        "quotation_deadline_date",
        "real_estate_key",
        "recovery_indicator",
        "reference_date",
        "rental_unit",
        "requirement_segment",
        "rfq_status",
        "service_charge_key",
        "settlement_unit",
        "smart_number",
        "stock_segment",
        "unloading_point",
        "validity_period_start_date",
        "validity_period_end_date",
    ),
)

#: ✅ OWNER APPROVED 2026-12-07: *"approve the business names and import
#: me2k"* - the 122 English business column names above, as listed in
#: `docs/reports/me2k-6400-import-evidence-2026-12-07.md`.
#:
#: What the owner approved is the NAMING (Q17: English business names,
#: no SAP technical field name application-facing). That is a naming
#: decision, and it is the thing `publish_version` gates on.
#:
#: ⚠ IT IS NOT A CLAIM THAT EVERY SOURCE FIELD'S BUSINESS MEANING IS
#: SETTLED. Three things stay open and are NOT approved by this constant:
#:   * 39 columns are empty in every one of the 626,621 rows, so their
#:     value domain is unmeasured - an empty column's type is absence of
#:     evidence, not evidence of a type.
#:   * `purchasing_document_number` is deliberately NOT called a purchase
#:     order: in ME2N, `BSTYP` carries `F` (purchase order) AND `L`
#:     (scheduling agreement), and ME2K's own distribution is unmeasured.
#:   * 31 of the 122 map entries are extractor PSEUDO-fields
#:     (`evidence=HEADING`, no SAP table, no DDIC type), not SAP fields.
APPROVED_PURCHASING_MAPPING_VERSION: Final[str | None] = (
    "purchasing-owner-approved-v1"
)

#: Datasets whose mapping the owner has approved for execution. ME2K_6400
#: added 2026-12-07 on the approval above. A dataset absent from this set
#: has no approved mapping and cannot publish - the empty set fails
#: closed, so membership is always an explicit act.
#:
#: ME2N_6400 added 2026-12-07 on the owner's approval of its business
#: column names, together with three decisions recorded in
#: `app/datasets/me2n_sources.py`: store ONE column per byte-identical
#: twin pair (69 of 83 delivered), load its OWN table
#: `purchasing.me2n`, and record the 19 blank currency codes as ABSENT
#: after cross-checking company code and plant code.
#:
#: ⚠ APPROVAL OF THE NAMES IS NOT APPROVAL OF A SOURCE MAPPING. Q27's
#: `BLDAT`/`BEDAT` semantics are still PENDING, so `document_date` and
#: `purchase_order_date` are stored as two separate columns and neither
#: is asserted to be the other.
EXECUTABLE_PURCHASING_DATASETS: frozenset[str] = frozenset(
    # ME2N_1885 approved 2026-12-07: all 46 business column names REUSED
    # from ME2N_6400's approved vocabulary (one standard, not a second
    # one for the same concepts), `company_code='1885'` by owner ruling
    # because the extract carries a PLANT and no company code, the 6
    # column-shifted rows quarantined WHOLE with no repair, and
    # `net_order_value_amount` stored flagged unreconciled.
    #
    # ⚠ APPROVAL OF THE NAMES IS NOT APPROVAL OF A SOURCE MAPPING. No
    # technical SAP field name is bound to any ME2N_1885 column: the
    # extract ships no map and the `raw/` directory its README promises
    # does not exist, so there is nothing to bind. Q27 (`BLDAT`/`BEDAT`)
    # remains pending and is untouched by this.
    #
    # ME2J_1885 and ME2J_6400 approved 2026-12-08 (owner: "all a prove", on
    # holds item ME2J-3): ME2J is ME2K's report (RM06EKPS), so it loads
    # `purchasing.document_item` under ME2K's APPROVED names, not new ones.
    # Every cell verified against the originals; SAP published no amount
    # total for ME2J, so its money verdict is NOT_MEASURED, never a pass.
    #
    # ME2K_1885 added 2026-12-09 (owner: "then start me2k import", "Keep all
    # populated columns" and the name rulings in `me2k_package`): the approved
    # 122 names plus 51 accepted EKPO/EKKO/EKKN names.
    {"ME2K_6400", "ME2K_1885", "ME2N_6400", "ME2N_1885", "ME2J_1885", "ME2J_6400"}
)
