"""Import specifications for logistics (non-FI) datasets.

Separate from `app/datasets/real_fi.py` because `RealDataset` carries
`measured_currencies` and a `label_map` keyed to FI fact columns, and a
logistics dataset has neither a currency nor those columns.

Every field here is MEASURED. Nothing is a placeholder: a spec that
states an unmeasured figure makes the import's own header and row-count
checks assert a guess.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.importer.conversion import DateForm


@dataclass(frozen=True)
class LogisticsDataset:
    """One importable logistics deliverable.

    `column_map` maps the DELIVERED HEADER CELL to the fact column. It is
    keyed on the header rather than on a position because position
    ordering carries no meaning across extracts - measured elsewhere in
    this archive, two extracts of the same T-Code agreed positionally at
    1 of 177 columns.
    """

    dataset_id: str
    t_code: str
    company_code: str
    source_system: str
    relative_path: str
    #: Total delivered columns, INCLUDING the extractor's own provenance
    #: columns. Measured with `discover_layout`, never counted by hand.
    expected_columns: int
    column_map: dict[str, str]
    date_form: DateForm
    additional_date_forms: tuple[DateForm, ...]
    thousands_separator: str | None
    measured_rows: int | None
    #: The quantity columns to reconcile, and the column naming their
    #: unit. A quantity total is meaningless without its unit.
    quantity_columns: tuple[str, ...]
    unit_column: str
    #: Control totals from the SOURCE's own reconciliation evidence,
    #: per quantity column, per unit. `Decimal`, never float.
    expected_quantities: dict[str, dict[str, Decimal]]
    title: str
    module: str


#: ZFI114_6400 - Stock Transfer Report with GSTIN data, company 6400.
#:
#: Measured 2026-12-07 with `discover_layout` over
#: `ZFI114_6400_Jul2009-Mar2024_all_lines.csv`:
#:   * 56 delivered columns = 3 extractor provenance (`Source run`,
#:     `Source file`, `Row in file`) + 53 SAP columns;
#:   * convention LABEL_ONLY, delimiter `,`, UTF-8 BOM present;
#:   * header fingerprint f6b7df573e49b930899a6d07d441a336...;
#:   * no duplicate labels and no blank headers - unlike FBL1N_6400,
#:     which has 4 duplicate groups and 5 blank headers.
#:
#: The map is `POSITION_VERIFIED` 53/53 against the workbook's own
#: `Column map` sheet with 0 issues, so this is one of only two datasets
#: in the archive where positional transfer is licensed (R-67). It is
#: still resolved BY HEADER CELL here, because a verified map licenses
#: the mapping, not a shortcut past the delivered header.
#:
#: ⚠ Position 37's header cell is the bare token `UOM`, which
#: `parse_header_cell` classifies as a SAP technical name and so
#: discards the label (the `_BARE_TECH` false positive recorded in
#: `docs/reports/bare-tech-false-positive-2026-12-07.md`). The key below
#: is the RAW delivered cell, so this spec is unaffected - but the
#: resolver must match on raw cells, not on parsed labels.
ZFI114_6400 = LogisticsDataset(
    dataset_id="ZFI114_6400",
    t_code="ZFI114",
    company_code="6400",
    source_system="SAP-ECC",
    relative_path=(
        "ZFI114_6400/ZFI114_6400_Jul2009-Mar2024/1_Data/"
        "ZFI114_6400_Jul2009-Mar2024_all_lines.csv"
    ),
    expected_columns=56,
    column_map={
        "DC Date": "delivery_challan_date",
        "Supplying Plant": "supplying_plant_code",
        "Receiving Plant": "receiving_plant_code",
        "Procurement State/Country": "procurement_region",
        "DC No.": "delivery_challan_number",
        "Outbound Invoice Number": "outbound_invoice_number",
        "Posting Date-PGI": "goods_issue_posting_date",
        "Material Code": "material_code",
        "Material Description": "material_description",
        "P.O Number": "purchasing_document_number",
        "DC Qty": "delivery_challan_quantity",
        "Form JJ No.": "form_jj_number",
        "PGI No.": "goods_issue_document_number",
        "PGI Qty": "goods_issue_quantity",
        "MIGO No.": "goods_receipt_document_number",
        "MIGO Date.": "goods_receipt_date",
        "MIGO Qty": "goods_receipt_quantity",
        "Consignor Name": "consignor_name",
        "Consignee Name": "consignee_name",
        "Form JJ Date": "form_jj_date",
        "Way Bill No": "way_bill_number",
        "Transporter Name": "transporter_name",
        "LR No": "lorry_receipt_number",
        "LR Date": "lorry_receipt_date",
        "Vehicle No.": "vehicle_number",
        "Nature of Transaction": "transaction_nature",
        "SAP Username": "entered_by_user_id",
        "Outbound Inv Date": "outbound_invoice_date",
        "Final Nature of Transaction": "final_transaction_nature",
        "Outbound Accounting Invoice Number":
            "outbound_accounting_document_number",
        "Inbound Accounting Invoice Number":
            "inbound_accounting_document_number",
        "P.O Item": "purchasing_document_item",
        "DC Item.": "delivery_challan_item",
        "UOM": "unit_of_measure",
        "Consignor TIN No.": "consignor_tax_registration_number",
        "Consignor Address": "consignor_city",
        "Consignor State": "consignor_state_name",
        "Consignor Region": "consignor_region_code",
        "Consignee TIN No.": "consignee_tax_registration_number",
        "Consignee Address": "consignee_city",
        "Consignee State": "consignee_state_name",
        "Consignee Region": "consignee_region_code",
        "FORM 47 SR.NO": "form_47_serial_number",
        "ESUGAM NO": "esugam_number",
        "Form 403": "form_403_number",
        "Form 49": "form_49_number",
        "Vendor Name": "vendor_name",
        "Remarks": "remarks",
        "Vendor Number": "vendor_code",
        "Customer Number": "customer_code",
        "Inbound Inv Date": "inbound_invoice_posting_date",
        "Consignor GSTIN Number": "consignor_gstin",
        "Consignee GSTIN Number": "consignee_gstin",
    },
    # Measured over all 860,426 rows: all six date columns are
    # DD.MM.YYYY, 100 percent consistent, ZERO exceptions. No slash
    # form at all, so the MM/DD vs DD/MM ambiguity does not arise here.
    date_form=DateForm.DD_DOT_MM_YYYY,
    additional_date_forms=(),
    # Measured: no thousands separator in any quantity value.
    thousands_separator=None,
    measured_rows=860426,
    quantity_columns=(
        "delivery_challan_quantity",
        "goods_issue_quantity",
        "goods_receipt_quantity",
    ),
    unit_column="unit_of_measure",
    # Computed as `Decimal` from the delivered CSV over all 860,426
    # rows, 2026-12-07. ⚠ NOT read from the workbook: its
    # `By PGI month` sheet sums `DC Qty` to 42500415.0820000004, an
    # Excel FLOAT artifact. The exact value is 42500415.082, and the
    # per-month lines and three other sheets all agree on 860,426 rows.
    expected_quantities={
        "delivery_challan_quantity": {
            "ST": Decimal("24770311.644"),
            "KG": Decimal("7602930.461"),
            "L": Decimal("6889633.474"),
            "M": Decimal("1873996.686"),
            "M2": Decimal("1305554.284"),
            "ROL": Decimal("44880.51"),
            "EA": Decimal("2912.4"),
            "ML": Decimal("2919.225"),
            "PAA": Decimal("4921"),
            "KAN": Decimal("876.532"),
            "DM": Decimal("383.938"),
            "DZ": Decimal("633.417"),
            "BTE": Decimal("142.076"),
            "PAK": Decimal("68.615"),
            "BAG": Decimal("98.57"),
            "KI": Decimal("35.25"),
            "GLL": Decimal("110"),
            "SET": Decimal("7"),
            "UNIT_ABSENT": Decimal("0"),
        },
        "goods_issue_quantity": {
            "ST": Decimal("24771640.565"),
            "UNIT_ABSENT": Decimal("6387326.685"),
            "KG": Decimal("7604709.929"),
            "L": Decimal("6884691.437"),
            "M": Decimal("1865706.836"),
            "M2": Decimal("1204728.915"),
            "ROL": Decimal("44944.51"),
            "EA": Decimal("2952.4"),
            "ML": Decimal("2919.225"),
            "PAA": Decimal("4921"),
            "KAN": Decimal("876.532"),
            "DM": Decimal("383.938"),
            "DZ": Decimal("633.417"),
            "BTE": Decimal("134.876"),
            "PAK": Decimal("68.615"),
            "BAG": Decimal("98.57"),
            "KI": Decimal("35.25"),
            "GLL": Decimal("411.4"),
            "SET": Decimal("7"),
        },
        "goods_receipt_quantity": {
            "ST": Decimal("24175748.128"),
            "UNIT_ABSENT": Decimal("1007861"),
            "KG": Decimal("6627189.160"),
            "L": Decimal("6819384.524"),
            "M": Decimal("1840976.036"),
            "M2": Decimal("1195100.615"),
            "ROL": Decimal("44618.01"),
            "EA": Decimal("2624.64"),
            "ML": Decimal("2919.215"),
            "PAA": Decimal("4921"),
            "KAN": Decimal("851.542"),
            "DM": Decimal("381.498"),
            "DZ": Decimal("633.417"),
            "BTE": Decimal("133.333"),
            "PAK": Decimal("68.090"),
            "BAG": Decimal("86.65"),
            "KI": Decimal("33.700"),
            "GLL": Decimal("411.4"),
            "SET": Decimal("7"),
        },
    },
    title="Stock Transfer Report",
    module="Materials Management",
)

LOGISTICS_DATASETS: tuple[LogisticsDataset, ...] = (ZFI114_6400,)

#: Keyed lookup, so a caller names a dataset rather than an index.
BY_ID: dict[str, LogisticsDataset] = {
    d.dataset_id: d for d in LOGISTICS_DATASETS
}

#: The mapping version recorded once the owner has approved the names.
#: Distinct from `logistics-proposed-v1`: rows loaded BEFORE approval
#: keep the proposed version, so the archive records which mapping each
#: row was actually loaded under rather than retroactively relabelling
#: them. The approval is a decision about the NAMES; it does not change
#: a single stored value.
APPROVED_LOGISTICS_MAPPING_VERSION: Final = "logistics-owner-approved-v1"

#: Datasets whose mapping the OWNER has approved for PUBLICATION.
#:
#: OWNER APPROVAL, 2026-12-07: *"approve the business names and
#: publish"* - the 53 English business names proposed for ZFI114_6400
#: are approved. Recorded here rather than passed at a call site so the
#: gate itself moves: a `publish=True` that works because the caller
#: asked nicely is not a gate.
#:
#: ⚠ WHAT THIS APPROVAL COVERS, AND WHAT IT DOES NOT.
#: Approved: the 53 column NAMES, as the English business names this
#: application exposes (Q17). Those names are a presentation decision
#: over a layout that is independently `POSITION_VERIFIED` 53/53.
#:
#: NOT approved, and still open:
#:   * the SOURCE MAPPING of any column whose business meaning is
#:     unverified - `consignor_city`/`consignee_city` are named after
#:     their measured contents (`CITY1`/`CITY2`) while the delivered
#:     heading reads "Address", and `procurement_region` covers a
#:     heading reading "State/Country" without asserting which;
#:   * any fiscal semantics. ZFI114 has NO fiscal column; the dataset
#:     is date-filtered only and `supports_fiscal_period` stays False.
EXECUTABLE_LOGISTICS_DATASETS: frozenset[str] = frozenset({"ZFI114_6400"})
