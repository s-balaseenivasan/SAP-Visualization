"""The report over `logistics.stock_transfer`: ZFI114@6400 on screen.

Owner, 2026-12-07: *"import data frontend not show check it"*, then *"you
do the ZFI114 wiring yourself"*. ZFI114_6400 was imported, reconciled and
PUBLISHED (owner: *"approve the business names and publish"*), but nothing
read its table: the catalogue had no entry, there was no selection
configuration, and the retrieval route only knew the FI line-item tables.
This module is the read side.

WHY A RESOLVER OF ITS OWN
-------------------------
The selection engine, the query builder and the field-set generator all
resolve columns through a `RegistryResolver`, so ZFI114 gets one, built
from the import's own `column_map`. It does NOT add these names to the
global FI registry: they are approved for ZFI114 only, and placing
`goods_issue_posting_date` beside FI's `posting_date` concept would invite
the reading that they are one field. They are not - ZFI114's `BUDAT` is
the post-goods-issue date (`zfi114-6400-column-evidence-2026-12-07.md`).

WHAT THE APPROVAL COVERS (`logistics_sources.py`)
-------------------------------------------------
The 53 English business NAMES are approved. Not approved: the SOURCE
MAPPING of three columns - `consignor_city` / `consignee_city` (named after
their measured contents while the delivered heading reads "Address") and
`procurement_region` (heading "State/Country", which it is not asserted to
be). All three are SHOWN, each with a `note` saying its name is
provisional. Withholding them was considered and rejected: the values are
real source data, loaded, reconciled and published, so hiding them would
discard three source fields from view, and a blank-by-policy column reads
exactly like "the source held nothing". The risk they carry is a later
RENAME, not a data change.

NO CURRENCY, NO FISCAL PERIOD
-----------------------------
ZFI114 carries no monetary column and no fiscal year or period. Totals are
QUANTITIES per unit of measure (`QUANTITY_COLUMNS`, `UNIT_COLUMN`), never
summed across units, and selection is by date only.
"""
from __future__ import annotations

from typing import Final

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)
from app.contract.fields import FieldDescriptor, FieldSet, build_field_set
from app.datasets.logistics_sources import (
    EXECUTABLE_LOGISTICS_DATASETS,
    ZFI114_6400,
)

#: The table the report reads. Schema-qualified; passed through the query
#: builder's identifier check like every other table.
STOCK_TRANSFER_TABLE: Final = "custom_reports.zfi114"

#: Registry ids for ZFI114's columns. Clear of the FI registry (max 1022),
#: the real-chain range (8000+) and the per-T-Code range (9000+).
LOGISTICS_ID_BASE: Final = 7000

#: Dataset id -> report table. One entry per wired logistics dataset.
LOGISTICS_TABLE_OF_DATASET: Final[dict[str, str]] = {
    ZFI114_6400.dataset_id: STOCK_TRANSFER_TABLE,
}

#: The six DATE columns, measured from the live table (`information_schema`
#: `data_type = date`). `lorry_receipt_date` is stored as TEXT and is NOT
#: one of them - it is shown as delivered.
DATE_COLUMNS: Final = frozenset({
    "delivery_challan_date",
    "goods_issue_posting_date",
    "goods_receipt_date",
    "form_jj_date",
    "outbound_invoice_date",
    "inbound_invoice_posting_date",
})

#: The quantity columns (numeric(15,3)) and the unit that scopes them.
QUANTITY_COLUMNS: Final = ZFI114_6400.quantity_columns
UNIT_COLUMN: Final = ZFI114_6400.unit_column

#: The selection screen's base date: 100% populated over all 860,426 rows
#: and indexed with the company scope (`stock_transfer_scope`).
BUSINESS_DATE_COLUMN: Final = "goods_issue_posting_date"

#: Columns whose NAME is approved but whose SOURCE MAPPING is not. Shown,
#: with this note beside the header. See the module docstring.
PROVISIONAL: Final[dict[str, str]] = {
    "consignor_city": (
        "Provisional name: the delivered heading reads 'Consignor Address'; "
        "named after its contents, which are cities. Source mapping not yet approved."
    ),
    "consignee_city": (
        "Provisional name: the delivered heading reads 'Consignee Address'; "
        "named after its contents, which are cities. Source mapping not yet approved."
    ),
    "procurement_region": (
        "Provisional name: the delivered heading reads 'Procurement "
        "State/Country'; which of the two it holds is not established."
    ),
}

#: Populated in ZERO of 860,426 rows (measured by the import). Stored,
#: because omitting a source field is silent loss, and selectable; never in
#: the default layout, where an all-empty column only costs width.
EMPTY_IN_SOURCE: Final = frozenset({
    "way_bill_number",
    "transaction_nature",
    "final_transaction_nature",
    "esugam_number",
    "form_49_number",
    "vendor_name",
    "remarks",
})

#: Shown first, in this order, when the user has no saved layout; every
#: other served column is returned too, hidden until switched on.
DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "goods_issue_posting_date",
    "delivery_challan_number",
    "delivery_challan_item",
    "delivery_challan_date",
    "supplying_plant_code",
    "receiving_plant_code",
    "material_code",
    "material_description",
    "delivery_challan_quantity",
    "goods_issue_quantity",
    "goods_receipt_quantity",
    "unit_of_measure",
    "purchasing_document_number",
    "goods_issue_document_number",
    "goods_receipt_document_number",
    "goods_receipt_date",
)

#: Upper-case tokens in a label. The approved names are lower snake case;
#: these are abbreviations a reader expects in capitals.
_UPPER: Final = frozenset({"gstin", "jj", "pgi", "id"})

#: One stated label where title-casing the name reads badly.
_LABEL_OVERRIDES: Final[dict[str, str]] = {
    "esugam_number": "e-Sugam number",
    "form_47_serial_number": "Form 47 serial number",
    "form_403_number": "Form 403 number",
    "form_49_number": "Form 49 number",
    "entered_by_user_id": "Entered by (user ID)",
}

#: The order this module's ids are assigned in: the delivered
#: column order, so the Columns panel lists them as the report did.
BUSINESS_COLUMN_ORDER: Final[tuple[str, ...]] = tuple(ZFI114_6400.column_map.values())


def label_of(name: str) -> str:
    """The display label: the approved English name, as words.

    Presentation of an approved name, never a new name: the words are the
    name's own, in its own order.
    """
    if name in _LABEL_OVERRIDES:
        return _LABEL_OVERRIDES[name]
    words = [w.upper() if w in _UPPER else w for w in name.split("_")]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def _data_type(name: str) -> str:
    if name in DATE_COLUMNS:
        return "date"
    return "text"


def column_id(name: str) -> int:
    """The stable id of one ZFI114 column."""
    return LOGISTICS_ID_BASE + BUSINESS_COLUMN_ORDER.index(name)


def _concepts() -> dict[int, BusinessColumn]:
    out: dict[int, BusinessColumn] = {}
    for name in BUSINESS_COLUMN_ORDER:
        cid = column_id(name)
        out[cid] = BusinessColumn(
            business_column_id=cid,
            canonical_name=name,
            display_label=label_of(name),
            # A quantity column is "numeric" with its unit as basis, so the
            # field set types it `quantity` and the grid shows it verbatim
            # (scale 3) rather than through the 2-decimal amount renderer.
            data_type="numeric(15,3)" if name in QUANTITY_COLUMNS else _data_type(name),
            quantity_basis_column=UNIT_COLUMN if name in QUANTITY_COLUMNS else None,
        )
    return out


def _mappings() -> list[ColumnMapping]:
    out: list[ColumnMapping] = []
    for position, (header, name) in enumerate(ZFI114_6400.column_map.items(), start=1):
        out.append(ColumnMapping(
            business_column_id=column_id(name),
            dataset_id=ZFI114_6400.dataset_id,
            physical_column=name,
            source_position=position,
            source_header=header,
            # Provenance only; never application-facing (Q17). The import
            # resolves by header cell, so no technical name is claimed here.
            sap_field_name=None,
            status=MappingStatus.APPROVED,
            provenance=(
                "owner approval 2026-12-07: 'approve the business names and "
                "publish' (logistics_sources.EXECUTABLE_LOGISTICS_DATASETS)"
            ),
        ))
    return out


def logistics_resolver() -> RegistryResolver:
    """ZFI114's columns, approved for ZFI114 only."""
    return RegistryResolver(
        columns=_concepts(),
        mappings=_mappings(),
        # "Profiled" gates fiscal and column selection (R-48). ZFI114 has no
        # fiscal column at all; its dates are measured clean (100% DD.MM.YYYY).
        profiled_datasets=EXECUTABLE_LOGISTICS_DATASETS,
        source=ResolutionSource.REAL_APPROVED,
    )


LOGISTICS_RESOLVER: Final = logistics_resolver()


def is_logistics_report(dataset_id: str) -> bool:
    """True for a logistics dataset that is approved AND wired to a table."""
    return (
        dataset_id in EXECUTABLE_LOGISTICS_DATASETS
        and dataset_id in LOGISTICS_TABLE_OF_DATASET
    )


def logistics_field_set(dataset_id: str) -> FieldSet:
    """All 53 columns: the default layout first, every other one switchable."""
    fs = build_field_set(
        resolver=LOGISTICS_RESOLVER,
        dataset_id=dataset_id,
        concept_ids=tuple(column_id(n) for n in BUSINESS_COLUMN_ORDER),
    )
    def dressed(f: FieldDescriptor, visible: bool) -> FieldDescriptor:
        return FieldDescriptor(
            field=f.field, label=f.label, display_type=f.display_type,
            business_column_id=f.business_column_id,
            is_identifier=f.is_identifier, basis_field=f.basis_field,
            sortable=f.sortable, filterable=f.filterable,
            default_visible=visible, note=PROVISIONAL.get(f.field),
        )

    by_name = {f.field: f for f in fs.fields}
    shown = [dressed(by_name[n], True) for n in DEFAULT_VISIBLE if n in by_name]
    rest = [dressed(f, False) for f in fs.fields if f.field not in DEFAULT_VISIBLE]
    return FieldSet(dataset_id=fs.dataset_id, fields=(*shown, *rest), omitted=fs.omitted)
