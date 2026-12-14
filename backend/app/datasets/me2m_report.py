"""The report over `materials_management.me2m`: ME2M@6400 and ME2M@1885 on screen.

Revision 0071 (2026-12-09) built `materials_management.me2m` from the ME2M processed
package (`app.datasets.me2m_package`). Layout columns carry ME2N's / ME2K's approved
names, 49 EKKO/EKPO columns ME2K's; the unnamed EKKO/EKPO fields are held as JSON
provenance and are NOT served (Q17).

Its ids are its OWN (8500-8621). Rows: only `record_source = 'me2m_item'` - the
lines SAP's ME2M listed. The 44,498 contract items the package added from EKPO are
stored beside them and are not shown here; the scope says so in SQL.

Selection criteria (owner 2026-12-09): company code, supplier code, PO date from/to,
PO status (multi-select, DERIVED as for ME2N/ME2K/ME2J), material code (optional),
plant (tick-list), PO group (tick-list).

MONEY: one row per item (measured), so the totals are the per-currency sum of SAP's
ME2M net value, `net_order_value_amount`; nothing is counted twice. 21 6400
stock-transport rows carry no currency and no value.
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
from app.datasets import me2m_package as _M
from app.datasets.purchasing_report import label_of

ME2M_TABLE: Final = f"{_M.SCHEMA}.{_M.TABLE}"

#: Registry ids for ME2M's 122 columns: 8500-8621. Clear of every other report's
#: range (ME2N 8200-8268, ME2J 8300-8425, per-T-Code 9000+); a test asserts it.
ME2M_ID_BASE: Final = 8500

ME2M_TABLE_OF_DATASET: Final[dict[str, str]] = {
    d.dataset_id: ME2M_TABLE for d in _M.ME2M_DATASETS
}

#: Approved in `me2m_package` (owner 2026-12-09); wired here.
EXECUTABLE_ME2M_DATASETS: Final = _M.EXECUTABLE_ME2M_DATASETS & frozenset(
    ME2M_TABLE_OF_DATASET)

AMOUNT_COLUMN: Final = "net_order_value_amount"
CURRENCY_COLUMN: Final = "document_currency_code"
#: The base date: `Document Date` (BEDAT), populated in every row.
BUSINESS_DATE_COLUMN: Final = "purchase_order_date"

#: Tick-list fields (owner 2026-12-09).
PICKLIST_FIELDS: Final[tuple[str, ...]] = ("plant_code", "purchasing_group_code")

#: The rows this report shows: what SAP's ME2M listed (a bound scope pair).
RECORD_SCOPE: Final = (_M.RECORD_SOURCE_COLUMN, _M.ME2M_RECORD_SOURCE)

#: The package's per-item schedule-line summary, served as package-derived.
SCHEDULE_SUMMARY_COLUMNS: Final[tuple[str, ...]] = tuple(
    c[0] for c in _M.COLUMNS if c[3] == "EKET")

_SOURCE_OF: Final = {c[0]: c for c in _M.COLUMNS}
_POSITION_OF: Final = {c[0]: i for i, c in enumerate(_M.COLUMNS, start=1)}

BUSINESS_COLUMN_ORDER: Final[tuple[str, ...]] = (
    *_M.BUSINESS_COLUMNS, *SCHEDULE_SUMMARY_COLUMNS, *_M.DERIVED_COLUMNS,
)
_SOURCED: Final = (*_M.BUSINESS_COLUMNS, *SCHEDULE_SUMMARY_COLUMNS)

DATE_COLUMNS: Final = frozenset(n for n in _SOURCED if _M.TYPE_OF[n] == "date")
AMOUNT_COLUMNS: Final = frozenset(n for n in _SOURCED if _M.TYPE_OF[n] == "numeric(23,2)")
QUANTITY_COLUMNS: Final = frozenset(n for n in _SOURCED if _M.TYPE_OF[n] == "numeric(15,3)")
DECIMAL_COLUMNS: Final = frozenset(
    n for n in _SOURCED
    if _M.TYPE_OF[n].startswith("numeric(")
    and _M.TYPE_OF[n] not in ("numeric(23,2)", "numeric(15,3)")
)

#: ALV presentation markup (`ICON_PO_HIST`), empty in every source row.
PRESENTATION_ONLY: Final[dict[str, str]] = {
    "purchase_order_history_icon": "PRESENTATION_MARKUP_NOT_BUSINESS_DATA",
}

#: Every figure measured from the package 2026-12-09.
NOTES: Final[dict[str, str]] = {
    CURRENCY_COLUMN: (
        "ISO 4217. 937 ME2M rows of 6400 were delivered as 'RMB' and are stored as CNY "
        "(Q19); the delivered code is kept as evidence. 21 stock-transport rows of 6400 "
        "carry no currency. No amount is converted."
    ),
    AMOUNT_COLUMN: (
        "SAP's ME2M net value of the item, as the report showed it (negative for return "
        "items). One row per item, so totals count each item once."
    ),
    "item_net_order_value_amount": (
        "The item's net value from the purchasing document item table. It differs from "
        "the ME2M net value for JPY (factor 100), return items (sign) and scheduling "
        "agreements, as delivered."
    ),
    "vendor_code_and_name": (
        "Calculated by the archive from SAP's 'Vendor/supplying plant' column: its "
        "value when it shows a vendor, empty when it shows a supplying plant."
    ),
    "supplying_plant_code_and_name": (
        "Calculated by the archive from SAP's 'Vendor/supplying plant' column: its "
        "value when it shows a supplying plant (stock-transport orders), empty otherwise."
    ),
    "schedule_line_count": "From the package: number of schedule lines of the item.",
    "first_delivery_date": "From the package: earliest schedule-line delivery date of the item.",
    "last_delivery_date": "From the package: latest schedule-line delivery date of the item.",
}

DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "purchase_order_date",
    "purchasing_document_number",
    "purchasing_document_item",
    "purchasing_document_type",
    "vendor_code_and_name",
    "supplying_plant_code_and_name",
    "material_code",
    "item_short_text",
    "plant_code",
    "purchasing_group_code",
    "order_quantity",
    "order_unit_of_measure",
    "net_price_amount",
    AMOUNT_COLUMN,
    CURRENCY_COLUMN,
    "quantity_still_to_deliver",
    "quantity_still_to_invoice",
)

_LABELS: Final[dict[str, str]] = {
    "schedule_line_count": "Schedule lines",
    "first_delivery_date": "First delivery date",
    "last_delivery_date": "Last delivery date",
    "item_net_order_value_amount": "Item net value (item table)",
    AMOUNT_COLUMN: "Net order value",
}


def column_id(name: str) -> int:
    """The stable id of one ME2M column."""
    return ME2M_ID_BASE + BUSINESS_COLUMN_ORDER.index(name)


def _label(name: str) -> str:
    return _LABELS.get(name) or label_of(name)


def _data_type(name: str) -> str:
    if name in DATE_COLUMNS:
        return "date"
    if name in AMOUNT_COLUMNS:
        return "numeric(23,2)"
    if name in QUANTITY_COLUMNS:
        return "numeric(15,3)"
    if name in DECIMAL_COLUMNS:
        return _M.TYPE_OF[name]
    return "text"


def _concepts() -> dict[int, BusinessColumn]:
    return {
        column_id(name): BusinessColumn(
            business_column_id=column_id(name),
            canonical_name=name,
            display_label=_label(name),
            data_type=_data_type(name),
            currency_basis_column=CURRENCY_COLUMN if name in AMOUNT_COLUMNS else None,
        )
        for name in BUSINESS_COLUMN_ORDER
    }


def _mappings() -> list[ColumnMapping]:
    sourced = [
        ColumnMapping(
            business_column_id=column_id(name),
            dataset_id=dataset_id,
            physical_column=name,
            source_position=_POSITION_OF[name],
            source_header=_SOURCE_OF[name][4],
            sap_field_name=None,  # provenance only; never application-facing (Q17)
            status=MappingStatus.APPROVED,
            provenance=(
                "ME2N's / ME2K's approved names for the same SAP fields (owner "
                "2026-12-07/2026-12-09); owner 2026-12-09 'next me2m' (revision 0071)"
            ),
        )
        for dataset_id in ME2M_TABLE_OF_DATASET
        for name in _SOURCED
    ]
    derived = [
        ColumnMapping(
            business_column_id=column_id(name),
            dataset_id=dataset_id,
            physical_column=name,
            source_position=0,
            source_header="(derived in the database, revision 0071 by ME2K's 0069 rule)",
            sap_field_name=None,
            status=MappingStatus.APPROVED,
            provenance="owner 2026-12-09 ruling for ME2K (vendor/supplying plant split)",
        )
        for dataset_id in ME2M_TABLE_OF_DATASET
        for name in _M.DERIVED_COLUMNS
    ]
    return [*sourced, *derived]


def me2m_resolver() -> RegistryResolver:
    """ME2M's columns, approved for ME2M only."""
    return RegistryResolver(
        columns=_concepts(),
        mappings=_mappings(),
        profiled_datasets=EXECUTABLE_ME2M_DATASETS,
        source=ResolutionSource.REAL_APPROVED,
    )


ME2M_RESOLVER: Final = me2m_resolver()


def is_me2m_report(dataset_id: str) -> bool:
    """True for an ME2M dataset that is approved AND wired to its table."""
    return dataset_id in EXECUTABLE_ME2M_DATASETS


def _display_type(f: FieldDescriptor) -> str:
    if f.field in QUANTITY_COLUMNS:
        return "quantity"
    if f.field in DECIMAL_COLUMNS:
        return "decimal"
    return f.display_type


def me2m_field_set(dataset_id: str) -> FieldSet:
    """121 of 122 columns: the default layout first, every other one switchable.
    The ALV icon column is omitted WITH its reason."""
    shown_names = tuple(n for n in BUSINESS_COLUMN_ORDER if n not in PRESENTATION_ONLY)
    fs = build_field_set(
        resolver=ME2M_RESOLVER,
        dataset_id=dataset_id,
        concept_ids=tuple(column_id(n) for n in shown_names),
    )

    def dressed(f: FieldDescriptor, visible: bool) -> FieldDescriptor:
        return FieldDescriptor(
            field=f.field, label=f.label, display_type=_display_type(f),
            business_column_id=f.business_column_id,
            is_identifier=f.is_identifier,
            basis_field=f.basis_field if f.field in AMOUNT_COLUMNS else None,
            sortable=f.sortable, filterable=f.filterable,
            default_visible=visible, note=NOTES.get(f.field),
        )

    by_name = {f.field: f for f in fs.fields}
    shown = [dressed(by_name[n], True) for n in DEFAULT_VISIBLE if n in by_name]
    rest = [dressed(f, False) for f in fs.fields if f.field not in DEFAULT_VISIBLE]
    omitted = (
        *fs.omitted,
        *((column_id(n), reason) for n, reason in PRESENTATION_ONLY.items()),
    )
    return FieldSet(dataset_id=fs.dataset_id, fields=(*shown, *rest), omitted=omitted)
