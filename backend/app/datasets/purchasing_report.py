"""The report over `materials_management.me2k`: ME2K@6400 and ME2K@1885 on screen.

Since revision 0067 (2026-12-09) ME2K reads its own table, built from the ME2K
package plus the 1885 extract's own EKPO/EKKO/EKKN columns
(`app.datasets.me2k_package`). Column ids are kept BY NAME: the 122 approved names
keep 7200-7321 in delivered order, and the 51 accepted 1885-only columns follow
from 7322, served for ME2K@1885 only (6400's extract has no such column). The
package stores RMB as CNY (the source code kept in
`source_document_currency_code`), so the totals need no re-keying any more.

Owner, 2026-12-07: *"wire ME2K to the frontend like ZFI114"*. ME2K_6400 was
imported and reconciled by the purchasing chain (`purchasing_import.py`, archived 2026-12-09),
under the owner's approval of its 122 English business names
(`purchasing_sources.APPROVED_PURCHASING_MAPPING_VERSION`). This module is
the read side, built the way `logistics_report.py` is for ZFI114.

WHY A RESOLVER OF ITS OWN
-------------------------
The selection engine, the query builder and the field-set generator all
resolve columns through a `RegistryResolver`, so ME2K gets one, built from
the import's own `column_map`. The names are approved for ME2K only and are
NOT added to the global FI registry: ME2K's `gl_account_code` or
`cost_center` sitting beside FI's concepts would invite the reading that
they are verified as one field across T-Codes, which nobody has checked.

MONEY, PER DOCUMENT CURRENCY - AND RMB IS REPORTED AS CNY (Q19)
--------------------------------------------------------------
ME2K is an AMOUNT report. Since revision 0068 (owner 2026-12-09) its totals are
the per-currency sum of `counted_item_net_value_amount`: the item's net value
stored on ONE row per item, so a split item is never counted twice - SAP's own
item net value for 1885, quantity x net price / price unit for 6400 (DERIVED;
rows that cannot be calculated hold NULL and say why). The layout's "Net Order
Value" is EKKN-NETWR, the ACCOUNT ASSIGNMENT's value (0.00 in every 1885 row),
and is now `account_assignment_net_value_amount`, labelled as such. Grouped by
`document_currency_code`, which stores the SOURCE code: 342 rows carry
`RMB`, which is not ISO 4217. Q19 (approved, ADR-048) reports it as `CNY`,
preserves the source value and converts nothing, so the totals are re-keyed
here by the shared `app.standards.money.NON_ISO_ALIASES` - never a second
copy of the mapping - and each re-keyed total names its source codes.

The grid keeps the stored source value, with a note on the column saying
so. Rewriting cells would make the column disagree with its own filter:
`= CNY` would find nothing in a column that displays CNY.

QUANTITIES ARE SHOWN, NOT TOTALLED
----------------------------------
Nine quantity columns, and they do not share one unit: `Quantity in SKU`
sits beside a `Stockkeeping unit` column, `Order Quantity` beside `Order
Unit`, and for the other seven no unit is established by the delivered
file. A per-unit total needs a STATED basis for each column, so none is
offered; each value is shown exactly as delivered (scale 3), typed
`quantity` with NO unit asserted.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Final

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)
from app.contract.fields import FieldDescriptor, FieldSet, build_field_set
from app.datasets import me2k_package as _P
from app.datasets.purchasing_sources import (
    EXECUTABLE_PURCHASING_DATASETS,
    ME2K_6400,
)
from app.standards.money import NON_ISO_ALIASES

#: The table the report reads. Schema-qualified; passed through the query
#: builder's identifier check like every other table.
DOCUMENT_ITEM_TABLE: Final = f"{_P.SCHEMA}.{_P.TABLE}"

#: Registry ids for ME2K's columns: 7200-7321. Clear of the FI registry
#: (max 1022), ZFI114 (7000-7052), the real-chain range (8000+) and the
#: per-T-Code range (9000+).
PURCHASING_ID_BASE: Final = 7200

#: Dataset id -> report table. One entry per wired purchasing dataset.
PURCHASING_TABLE_OF_DATASET: Final[dict[str, str]] = {
    ME2K_6400.dataset_id: DOCUMENT_ITEM_TABLE,
    "ME2K_1885": DOCUMENT_ITEM_TABLE,
}

_SAP_OF: Final[dict[str, str]] = {c[0]: c[3] for c in _P.COLUMNS}

#: Revisions 0068 and 0069's derived columns, served for both companies.
DERIVED_COLUMNS: Final[tuple[str, ...]] = _P.DERIVED_COLUMNS

#: The 51 columns only the 1885 extract carries, in catalogue order.
SOURCE_ONLY_COLUMNS: Final[tuple[str, ...]] = tuple(
    c[0] for c in _P.COLUMNS if c[2].startswith("source:") and c[3] != "-"
)

#: The amount the totals sum and the column that scopes it (R-68).
AMOUNT_COLUMN: Final = _P.COUNTED_AMOUNT_COLUMN
CURRENCY_COLUMN: Final = ME2K_6400.currency_column

#: The selection screen's base date: `Document Date` (BEDAT), populated in
#: all 626,621 rows and indexed with the company scope
#: (`document_item_scope`). Measured range 2009-07-21 .. 2024-03-29, read
#: from the delivered CSV with a real csv.reader - not the file name's
#: 2009-07-01 .. 2024-03-31.
BUSINESS_DATE_COLUMN: Final = "purchase_order_date"

DATE_COLUMNS: Final = frozenset(ME2K_6400.date_columns) | frozenset(
    n for n in SOURCE_ONLY_COLUMNS if _P.TYPE_OF[n] == "date")
AMOUNT_COLUMNS: Final = frozenset(ME2K_6400.amount_columns) | frozenset(
    n for n in SOURCE_ONLY_COLUMNS if _P.TYPE_OF[n] == "numeric(23,2)") | {AMOUNT_COLUMN}
QUANTITY_COLUMNS: Final = frozenset(ME2K_6400.quantity_columns) | frozenset(
    n for n in SOURCE_ONLY_COLUMNS if _P.TYPE_OF[n] == "numeric(15,3)")

#: `numeric(5,1)` and neither money nor a quantity: shown with the plain
#: decimal renderer, never with a currency beside it.
DECIMAL_COLUMNS: Final = frozenset({"distribution_percentage"}) | frozenset(
    n for n in SOURCE_ONLY_COLUMNS
    if _P.TYPE_OF[n].startswith("numeric(") and _P.TYPE_OF[n] not in ("numeric(23,2)", "numeric(15,3)")
)

#: ALV presentation markup (`ICON_PO_HIST`), empty in every source row.
#: Stored as provenance; never offered as a business value.
PRESENTATION_ONLY: Final[dict[str, str]] = {
    "purchase_order_history_icon": "PRESENTATION_MARKUP_NOT_BUSINESS_DATA",
}

#: Shown beside the header and in row detail.
NOTES: Final[dict[str, str]] = {
    CURRENCY_COLUMN: (
        "ISO 4217. 342 rows of 6400 were delivered as 'RMB' and are stored as "
        "CNY (Q19); the delivered code is kept as evidence. No amount is converted."
    ),
    # MEASURED 2026-12-07 over all 626,621 delivered rows: `Purch. Doc.
    # Category` is `F` in every one. The approved name stays the neutral
    # one; the note states what this extract was measured to hold.
    AMOUNT_COLUMN: (
        "Calculated by the archive, not an SAP field. The item's net value, shown on ONE "
        "row per item (its first account-assignment row) so totals never count a split "
        "item twice; empty on the item's other rows. Company 1885: SAP's item net value. "
        "Company 6400: order quantity x net price / price unit; empty where SAP gave no "
        "price unit or priced in another unit - see 'Item net value basis'."
    ),
    _P.COUNTED_BASIS_COLUMN: (
        "Calculated by the archive: how the item net value on this row was obtained, or "
        "why it is empty."
    ),
    "vendor_code_and_name": (
        "Calculated by the archive from SAP's 'Vendor/supplying plant' column: its "
        "value when it shows a vendor, empty when it shows a supplying plant."
    ),
    "supplying_plant_code_and_name": (
        "Calculated by the archive from SAP's 'Vendor/supplying plant' column: its "
        "value when it shows a supplying plant (stock-transport orders), empty otherwise."
    ),
    "account_assignment_net_value_amount": (
        "The account assignment's net value as SAP's ME2K report delivered it - not the "
        "item's order value. 0.00 in every 1885 row and in most 6400 rows, as exported."
    ),
    "purchasing_document_number": (
        "Every row of this extract is purchasing document category F "
        "(purchase order): measured over all 626,621 delivered rows."
    ),
}

#: Shown first, in this order, when the user has no saved layout; every
#: other served column is returned too, hidden until switched on.
DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "purchase_order_date",
    "purchasing_document_number",
    "purchasing_document_item",
    "purchasing_document_type",
    "vendor_code_and_name",
    "supplying_plant_code_and_name",
    "vendor_name",
    "material_code",
    "item_short_text",
    "plant_code",
    "cost_center",
    "gl_account_code",
    "order_quantity",
    "order_unit_of_measure",
    "net_price_amount",
    AMOUNT_COLUMN,
    "account_assignment_net_value_amount",
    "document_currency_code",
)

#: One stated label where title-casing the approved name reads badly.
_LABEL_OVERRIDES: Final[dict[str, str]] = {
    "gl_account_code": "G/L account code",
    "wbs_element_internal_id": "WBS element (internal ID)",
    "wbs_element_code": "WBS element code",
    "rfq_status": "RFQ status",
    "distribution_percentage": "Distribution (%)",
    "sales_document_number": "Sales document number",
    "account_assignment_net_value_amount": "Account assignment net value",
    AMOUNT_COLUMN: "Item net value (counted once per item)",
    _P.COUNTED_BASIS_COLUMN: "Item net value basis",
    "vendor_code_and_name": "Vendor",
    "supplying_plant_code_and_name": "Supplying plant",
}

#: The order this module's ids are assigned in: the delivered column
#: order, so the Columns panel lists them as the report did.
BUSINESS_COLUMN_ORDER: Final[tuple[str, ...]] = (
    *ME2K_6400.column_map.values(), *SOURCE_ONLY_COLUMNS, *DERIVED_COLUMNS,
)


def label_of(name: str) -> str:
    """The display label: the approved English name, as words."""
    if name in _LABEL_OVERRIDES:
        return _LABEL_OVERRIDES[name]
    text = name.replace("_", " ")
    return text[:1].upper() + text[1:]


def column_id(name: str) -> int:
    """The stable id of one ME2K column."""
    return PURCHASING_ID_BASE + BUSINESS_COLUMN_ORDER.index(name)


def _data_type(name: str) -> str:
    if name in DATE_COLUMNS:
        return "date"
    if name in AMOUNT_COLUMNS:
        return "numeric(23,2)"
    if name in QUANTITY_COLUMNS:
        return "numeric(15,3)"
    if name in DECIMAL_COLUMNS:
        return _P.TYPE_OF.get(name, "numeric(5,1)")
    return "text"


def _concepts() -> dict[int, BusinessColumn]:
    return {
        column_id(name): BusinessColumn(
            business_column_id=column_id(name),
            canonical_name=name,
            display_label=label_of(name),
            data_type=_data_type(name),
            # Every ME2K amount is in the document currency: the column the
            # import reconciled every amount against, per currency, to the cent.
            currency_basis_column=CURRENCY_COLUMN if name in AMOUNT_COLUMNS else None,
        )
        for name in BUSINESS_COLUMN_ORDER
    }


def _mappings() -> list[ColumnMapping]:
    approved = [
        ColumnMapping(
            business_column_id=column_id(name),
            dataset_id=dataset_id,
            physical_column=name,
            source_position=position,
            source_header=header,
            # Provenance only; never application-facing (Q17).
            sap_field_name=None,
            status=MappingStatus.APPROVED,
            provenance=(
                "owner approval 2026-12-07: 'approve the business names and "
                "import me2k' (purchasing_sources.EXECUTABLE_PURCHASING_DATASETS)"
            ),
        )
        for dataset_id in PURCHASING_TABLE_OF_DATASET
        for position, (header, name) in enumerate(ME2K_6400.column_map.items(), start=1)
    ]
    source_only = [
        ColumnMapping(
            business_column_id=column_id(name),
            dataset_id="ME2K_1885",
            physical_column=name,
            source_position=_P.SOURCE_POSITION[_SAP_OF[name]],
            source_header=_SAP_OF[name],
            sap_field_name=None,
            status=MappingStatus.APPROVED,
            provenance=(
                "owner rulings 2026-12-09 on docs/reports/"
                "me2k-1885-name-proposal-2026-12-09.csv (app.datasets.me2k_package)"
            ),
        )
        for name in SOURCE_ONLY_COLUMNS
    ]
    derived = [
        ColumnMapping(
            business_column_id=column_id(name),
            dataset_id=dataset_id,
            physical_column=name,
            # Not in any source file: derived in the database by revision 0068.
            source_position=0,
            source_header="(derived in the database, revisions 0068-0069)",
            sap_field_name=None,
            status=MappingStatus.APPROVED,
            provenance=(
                "owner 2026-12-09: '1885 Totals use Item Net Value - Approve'; '6400 "
                "calculated Item Net Value - Approve with conditions'; 'Prevent duplicate "
                "item counting - Mandatory' (revision 0068); 'split two columns vendor "
                "and suppling plant' (revision 0069)"
            ),
        )
        for dataset_id in PURCHASING_TABLE_OF_DATASET
        for name in DERIVED_COLUMNS
    ]
    return [*approved, *source_only, *derived]


def purchasing_resolver() -> RegistryResolver:
    """ME2K's columns, approved for ME2K only."""
    return RegistryResolver(
        columns=_concepts(),
        mappings=_mappings(),
        # "Profiled" gates fiscal and column selection (R-48). ME2K has no
        # fiscal column; selection is by date only.
        profiled_datasets=EXECUTABLE_PURCHASING_DATASETS,
        source=ResolutionSource.REAL_APPROVED,
    )


PURCHASING_RESOLVER: Final = purchasing_resolver()


def is_purchasing_report(dataset_id: str) -> bool:
    """True for a purchasing dataset that is approved AND wired to a table."""
    return (
        dataset_id in EXECUTABLE_PURCHASING_DATASETS
        and dataset_id in PURCHASING_TABLE_OF_DATASET
    )


def _display_type(f: FieldDescriptor) -> str:
    # A numeric with no currency basis would otherwise be typed `amount`
    # and rendered to 2 decimal places: 1.125 would show as 1.12.
    if f.field in QUANTITY_COLUMNS:
        return "quantity"
    if f.field in DECIMAL_COLUMNS:
        return "decimal"
    return f.display_type


def purchasing_field_set(dataset_id: str) -> FieldSet:
    """121 of 122 columns: the default layout first, every other one
    switchable. The ALV icon column is omitted WITH its reason."""
    # The 1885-only columns exist in no other company's extract, so they are
    # not offered there at all (rather than listed as omitted).
    shown_names = tuple(
        n for n in BUSINESS_COLUMN_ORDER
        if n not in PRESENTATION_ONLY
        and (dataset_id == "ME2K_1885" or n not in SOURCE_ONLY_COLUMNS)
    )
    fs = build_field_set(
        resolver=PURCHASING_RESOLVER,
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


def reporting_currency_totals(totals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per-currency totals re-keyed to the REPORTING code (Q19).

    `RMB` and `CNY` are one currency under two codes, so adding them is a
    sum within one currency, exact in `Decimal`; no rate is applied. A
    group with no non-NULL amount keeps a NULL total, never `0`. Each
    total whose rows carried any other source code lists those codes in
    `source_currencies`, so the re-keying is visible, never silent. A NULL
    currency stays its own group, last.
    """
    merged: dict[str | None, dict[str, Any]] = {}
    for t in totals:
        source = t["currency"]
        code = NON_ISO_ALIASES.get(source, source) if source is not None else None
        slot = merged.setdefault(
            code, {"currency": code, "row_count": 0, "total": None, "sources": set()}
        )
        slot["row_count"] += t["row_count"]
        if t["total"] is not None:
            # NULL stays NULL unless some row had a value: a group whose
            # every amount is empty has no total, and "0" would claim one.
            slot["total"] = (slot["total"] or Decimal("0")) + Decimal(t["total"])
        if source is not None:
            slot["sources"].add(source)
    out: list[dict[str, Any]] = []
    for code in sorted(merged, key=lambda c: (c is None, c or "")):
        slot = merged[code]
        row: dict[str, Any] = {
            "currency": code,
            "row_count": slot["row_count"],
            "total": None if slot["total"] is None else str(slot["total"]),
        }
        if slot["sources"] - {code}:
            row["source_currencies"] = sorted(slot["sources"])
        out.append(row)
    return out
