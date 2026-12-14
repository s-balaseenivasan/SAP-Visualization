"""The report over `sales_distribution.va05`: VA05@6400 on screen.

Revision 0078 built the table from the VA05 processed package (the report list, one
row per sales order schedule line), owner-approved 2026-12-09.

Selection criteria (owner 2026-12-09): sales order number and customer number, plus
the company code every report has (the extraction scope 6400). No date range was
asked for, so the selection mode is MASTER_DATA (as MKVZ / VCUST).

Its ids are its OWN (8750-8799). The package evidence column (the currency code as
delivered) is not served.

MONEY: totals are the per-currency sum of the DERIVED
`counted_item_net_value_amount` - the item net value on ONE schedule line per item -
because every schedule line repeats its item's full value (owner: "Count each item
once"). A plain row sum would overstate INR by 53%.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Final

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)
from app.contract.fields import FieldSet, build_field_set
from app.datasets import va05_package as _V

VA05_TABLE: Final = f"{_V.SCHEMA}.{_V.TABLE}"

#: Registry ids for VA05's 50 columns: 8750-8799. Clear of MKVZ (8700-8725) and
#: VCUST (8850-); a test asserts it.
VA05_ID_BASE: Final = 8750

VA05_TABLE_OF_DATASET: Final[dict[str, str]] = {
    d.dataset_id: VA05_TABLE for d in _V.VA05_DATASETS
}
EXECUTABLE_VA05_DATASETS: Final = frozenset(VA05_TABLE_OF_DATASET)

AMOUNT_COLUMN: Final = _V.COUNTED_COLUMN
CURRENCY_COLUMN: Final = "document_currency_code"
#: Keyset order: the sales order, then the surrogate key (index `va05_scope`).
ORDER_COLUMN: Final = "sales_document_number"

BUSINESS_COLUMN_ORDER: Final[tuple[str, ...]] = (*_V.BUSINESS_COLUMNS, *_V.DERIVED_COLUMNS)
DATE_COLUMNS: Final = frozenset(n for n in _V.BUSINESS_COLUMNS if _V.TYPE_OF[n] == "date")
AMOUNT_COLUMNS: Final = frozenset(
    n for n in BUSINESS_COLUMN_ORDER
    if n in _V.DERIVED_COLUMNS or _V.TYPE_OF[n] == "numeric(23,2)")
QUANTITY_COLUMNS: Final = frozenset(
    n for n in _V.BUSINESS_COLUMNS if _V.TYPE_OF[n] == "numeric(15,3)")
_SOURCE_OF: Final = {c[0]: c for c in _V.COLUMNS}
_POSITION_OF: Final = {c[0]: i for i, c in enumerate(_V.COLUMNS, start=2)}

DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "sales_document_number",
    "sales_document_item",
    "schedule_line_number",
    "sales_document_type",
    "document_date",
    "customer_code",
    "customer_name",
    "customer_po_number",
    "material_code",
    "item_short_text",
    "plant_code",
    "schedule_line_order_quantity",
    "confirmed_quantity",
    "sales_unit_of_measure",
    "schedule_line_delivery_date",
    "item_net_value_amount",
    CURRENCY_COLUMN,
    "processing_status_text",
)

_LABELS: Final[dict[str, str]] = {
    "sales_document_number": "Sales order",
    "sales_document_item": "Item",
    "schedule_line_number": "Schedule line",
    "customer_code": "Customer",
    "customer_name": "Customer name",
    "customer_po_number": "Customer PO number",
    "customer_po_reference_number": "Customer PO reference",
    "plant_code": "Plant",
    "document_currency_code": "Currency",
    "item_net_value_amount": "Item net value",
    "order_net_value_amount": "Order net value",
    AMOUNT_COLUMN: "Item net value (counted once)",
    "processing_status_text": "Processing status",
}

NOTES: Final[dict[str, str]] = {
    "item_net_value_amount": (
        "The item's net value as SAP's VA05 list showed it. It repeats on every "
        "schedule line of the item; the totals count each item once."
    ),
    "order_net_value_amount": (
        "The whole sales order's net value, repeated on every line of the order."
    ),
    AMOUNT_COLUMN: (
        "Calculated by the archive: the item net value on the item's first schedule "
        "line only, empty on its other lines, so a sum counts each item once."
    ),
    CURRENCY_COLUMN: (
        "ISO 4217. 2 rows were delivered as 'RMB' and are stored as CNY (Q19). No "
        "amount is converted."
    ),
}


def column_id(name: str) -> int:
    """The stable id of one VA05 column."""
    return VA05_ID_BASE + BUSINESS_COLUMN_ORDER.index(name)


def _label(name: str) -> str:
    if name in _LABELS:
        return _LABELS[name]
    text = name.replace("_", " ")
    return text[:1].upper() + text[1:]


def _data_type(name: str) -> str:
    if name in DATE_COLUMNS:
        return "date"
    if name in AMOUNT_COLUMNS:
        return "numeric(23,2)"
    if name in QUANTITY_COLUMNS:
        return "numeric(15,3)"
    if name in _V.TYPE_OF and _V.TYPE_OF[name] in ("integer", "boolean"):
        return _V.TYPE_OF[name]
    return "text"


def _mapping(dataset_id: str, name: str) -> ColumnMapping:
    if name in _V.DERIVED_COLUMNS:
        return ColumnMapping(
            business_column_id=column_id(name), dataset_id=dataset_id,
            physical_column=name, source_position=0,
            source_header="(derived in the database, revision 0078: item value counted once)",
            sap_field_name=None, status=MappingStatus.APPROVED,
            provenance="owner 2026-12-09: totals 'Count each item once' (revision 0078)",
        )
    src = _SOURCE_OF[name]
    return ColumnMapping(
        business_column_id=column_id(name), dataset_id=dataset_id,
        physical_column=name, source_position=_POSITION_OF[name],
        source_header=src[4],
        sap_field_name=None,  # provenance only; never application-facing (Q17)
        status=MappingStatus.APPROVED,
        provenance=(
            "owner 2026-12-09 approved docs/reports/va05-name-proposal-2026-12-09.csv "
            "('Approve as proposed'; revision 0078)"
        ),
    )


VA05_RESOLVER: Final = RegistryResolver(
    columns={
        column_id(name): BusinessColumn(
            business_column_id=column_id(name),
            canonical_name=name,
            display_label=_label(name),
            data_type=_data_type(name),
            currency_basis_column=CURRENCY_COLUMN if name in AMOUNT_COLUMNS else None,
        )
        for name in BUSINESS_COLUMN_ORDER
    },
    mappings=[_mapping(d, n) for d in VA05_TABLE_OF_DATASET for n in BUSINESS_COLUMN_ORDER],
    profiled_datasets=EXECUTABLE_VA05_DATASETS,
    source=ResolutionSource.REAL_APPROVED,
)


def is_va05_report(dataset_id: str) -> bool:
    """True for a VA05 dataset wired to its table."""
    return dataset_id in EXECUTABLE_VA05_DATASETS


def _display_type(field: str, default: str) -> str:
    if field in QUANTITY_COLUMNS:
        return "quantity"
    return default


def va05_field_set(dataset_id: str) -> FieldSet:
    """All 50 columns: the default layout first, every other one switchable."""
    order = (*DEFAULT_VISIBLE, *(n for n in BUSINESS_COLUMN_ORDER if n not in DEFAULT_VISIBLE))
    fs = build_field_set(
        resolver=VA05_RESOLVER, dataset_id=dataset_id,
        concept_ids=tuple(column_id(n) for n in order),
        identifier_ids=(column_id("sales_document_number"),),
    )
    return replace(fs, fields=tuple(
        replace(f, default_visible=f.field in DEFAULT_VISIBLE, note=NOTES.get(f.field),
                display_type=_display_type(f.field, f.display_type),
                basis_field=f.basis_field if f.field in AMOUNT_COLUMNS else None)
        for f in fs.fields
    ))
