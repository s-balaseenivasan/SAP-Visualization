"""The report over `materials_management.me2j`: ME2J@6400 and ME2J@1885 on screen.

Revision 0070 (2026-12-09) built `materials_management.me2j` from the ME2J
processed package (`app.datasets.me2j_package`). ME2J is ME2K's report (the
same SAP layout), so its 122 SAP fields carry ME2K's APPROVED English names and
its four derived columns follow ME2K's rules (revisions 0068/0069).

Its ids are its OWN (8300-8425), not ME2K's 7200+: one name per SAP field
across T-Codes (Q17), but a registry id here belongs to one report, so a
column note that states a measured ME2J fact can never appear on ME2K.

Selection criteria (owner 2026-12-09): company code, supplier code, PO date
from/to, PO status (multi-select, DERIVED exactly as for ME2N/ME2K), material
code (optional), plant (tick-list), WBS element (tick-list, optional), PO group
(tick-list).

MONEY, PER DOCUMENT CURRENCY
----------------------------
Totals are the per-currency sum of `counted_item_net_value_amount`: the item's
value on ONE row per item (quantity x net price / price unit; ME2J carries no
SAP item net value), so a split item is never counted twice. The package
stores CNY (345 rows of 6400 delivered as RMB, kept in
`source_document_currency_code`), so the totals need no re-keying.

QUANTITIES ARE SHOWN, NOT TOTALLED - as for ME2K.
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
from app.datasets import me2j_package as _J
from app.datasets.purchasing_report import label_of
from app.datasets.purchasing_sources import EXECUTABLE_PURCHASING_DATASETS

ME2J_TABLE: Final = f"{_J.SCHEMA}.{_J.TABLE}"

#: Registry ids for ME2J's 126 columns: 8300-8425. Clear of the FI registry
#: (max 1022), ZFI114 (7000-7052), ME2K (7200-7376), COOIS (7400-7645), MB51
#: (7700-7915), KSB1 (7950-8088), ME2N (8200-8268) and the per-T-Code range
#: (9000+). A test asserts the range is disjoint from every other report's.
ME2J_ID_BASE: Final = 8300

#: Dataset id -> report table.
ME2J_TABLE_OF_DATASET: Final[dict[str, str]] = {
    d.dataset_id: ME2J_TABLE for d in _J.ME2J_DATASETS
}

#: The amount the totals sum and the column that scopes it (R-68).
AMOUNT_COLUMN: Final = _J.COUNTED_AMOUNT_COLUMN
CURRENCY_COLUMN: Final = "document_currency_code"

#: The base date: `Document Date` (BEDAT), populated in every row of both
#: companies and leading the `me2j_scope` index after (t_code, company_code).
BUSINESS_DATE_COLUMN: Final = "purchase_order_date"

#: Tick-list fields (owner 2026-12-09). Measured distinct values in production:
#: plant 47 (6400) / 1 (1885); purchasing group 25 / 2; WBS element 8,977 / 33.
PICKLIST_FIELDS: Final[tuple[str, ...]] = (
    "plant_code", "purchasing_group_code", "wbs_element_code",
)

_SAP_OF: Final[dict[str, str]] = {c[0]: c[3] for c in _J.COLUMNS}
_HEADING_OF: Final[dict[str, str]] = {c[0]: c[4] for c in _J.COLUMNS}
_POSITION_OF: Final[dict[str, int]] = {
    c[0]: i for i, c in enumerate(_J.COLUMNS, start=1)
}

#: The business columns, in the package's delivered order, then the derived ones.
BUSINESS_COLUMN_ORDER: Final[tuple[str, ...]] = (
    *_J.BUSINESS_COLUMNS, *_J.DERIVED_COLUMNS,
)

DATE_COLUMNS: Final = frozenset(
    n for n in _J.BUSINESS_COLUMNS if _J.TYPE_OF[n] == "date")
AMOUNT_COLUMNS: Final = frozenset(
    n for n in _J.BUSINESS_COLUMNS if _J.TYPE_OF[n] == "numeric(23,2)") | {AMOUNT_COLUMN}
QUANTITY_COLUMNS: Final = frozenset(
    n for n in _J.BUSINESS_COLUMNS if _J.TYPE_OF[n] == "numeric(15,3)")
DECIMAL_COLUMNS: Final = frozenset(
    n for n in _J.BUSINESS_COLUMNS
    if _J.TYPE_OF[n].startswith("numeric(")
    and _J.TYPE_OF[n] not in ("numeric(23,2)", "numeric(15,3)")
)

#: ALV presentation markup (`ICON_PO_HIST`), empty in every source row.
PRESENTATION_ONLY: Final[dict[str, str]] = {
    "purchase_order_history_icon": "PRESENTATION_MARKUP_NOT_BUSINESS_DATA",
}

#: Shown beside the header and in row detail. Every figure measured in
#: production 2026-12-09.
NOTES: Final[dict[str, str]] = {
    CURRENCY_COLUMN: (
        "ISO 4217. 345 rows of 6400 were delivered as 'RMB' and are stored as "
        "CNY (Q19); the delivered code is kept as evidence. No amount is converted."
    ),
    AMOUNT_COLUMN: (
        "Calculated by the archive, not an SAP field. The item's net value (order "
        "quantity x net price / price unit), shown on ONE row per item (its first "
        "account-assignment row) so totals never count a split item twice; empty on "
        "the item's other rows, and where SAP gave no price unit or priced in another "
        "unit - see 'Item net value basis'."
    ),
    _J.COUNTED_BASIS_COLUMN: (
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
        "The account assignment's net value as SAP's ME2J report delivered it - not the "
        "item's order value. 0.00 in all 2,066 rows of 1885 and 364,754 of 372,099 of 6400."
    ),
    "purchasing_document_number": (
        "Every row of this extract is purchasing document category F "
        "(purchase order): measured over all 374,165 imported rows."
    ),
}

#: Shown first, in this order, when the user has no saved layout.
DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "purchase_order_date",
    "purchasing_document_number",
    "purchasing_document_item",
    "purchasing_document_type",
    "vendor_code_and_name",
    "supplying_plant_code_and_name",
    "wbs_element_code",
    "material_code",
    "item_short_text",
    "plant_code",
    "purchasing_group_code",
    "order_quantity",
    "order_unit_of_measure",
    "net_price_amount",
    AMOUNT_COLUMN,
    "account_assignment_net_value_amount",
    "document_currency_code",
)


def column_id(name: str) -> int:
    """The stable id of one ME2J column."""
    return ME2J_ID_BASE + BUSINESS_COLUMN_ORDER.index(name)


def _data_type(name: str) -> str:
    if name in DATE_COLUMNS:
        return "date"
    if name in AMOUNT_COLUMNS:
        return "numeric(23,2)"
    if name in QUANTITY_COLUMNS:
        return "numeric(15,3)"
    if name in DECIMAL_COLUMNS:
        return _J.TYPE_OF[name]
    return "text"


def _concepts() -> dict[int, BusinessColumn]:
    return {
        column_id(name): BusinessColumn(
            business_column_id=column_id(name),
            canonical_name=name,
            display_label=label_of(name),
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
            source_header=_HEADING_OF[name],
            # Provenance only; never application-facing (Q17).
            sap_field_name=None,
            status=MappingStatus.APPROVED,
            provenance=(
                "ME2K's approved names (owner 2026-12-07/2026-12-09) applied to ME2J's "
                "identical layout; owner 2026-12-09 'next start me2j' (revision 0070)"
            ),
        )
        for dataset_id in ME2J_TABLE_OF_DATASET
        for name in _J.BUSINESS_COLUMNS
    ]
    derived = [
        ColumnMapping(
            business_column_id=column_id(name),
            dataset_id=dataset_id,
            physical_column=name,
            source_position=0,
            source_header="(derived in the database, revision 0070 by ME2K's 0068-0069 rules)",
            sap_field_name=None,
            status=MappingStatus.APPROVED,
            provenance=(
                "owner 2026-12-09 rulings for ME2K (counted item net value, no duplicate "
                "item counting, vendor/supplying plant split), applied to ME2J"
            ),
        )
        for dataset_id in ME2J_TABLE_OF_DATASET
        for name in _J.DERIVED_COLUMNS
    ]
    return [*sourced, *derived]


def me2j_resolver() -> RegistryResolver:
    """ME2J's columns, approved for ME2J only."""
    return RegistryResolver(
        columns=_concepts(),
        mappings=_mappings(),
        profiled_datasets=frozenset(
            d for d in EXECUTABLE_PURCHASING_DATASETS if d in ME2J_TABLE_OF_DATASET
        ),
        source=ResolutionSource.REAL_APPROVED,
    )


ME2J_RESOLVER: Final = me2j_resolver()


def is_me2j_report(dataset_id: str) -> bool:
    """True for an ME2J dataset that is approved AND wired to its table."""
    return (
        dataset_id in EXECUTABLE_PURCHASING_DATASETS
        and dataset_id in ME2J_TABLE_OF_DATASET
    )


def _display_type(f: FieldDescriptor) -> str:
    if f.field in QUANTITY_COLUMNS:
        return "quantity"
    if f.field in DECIMAL_COLUMNS:
        return "decimal"
    return f.display_type


def me2j_field_set(dataset_id: str) -> FieldSet:
    """125 of 126 columns: the default layout first, every other one
    switchable. The ALV icon column is omitted WITH its reason."""
    shown_names = tuple(n for n in BUSINESS_COLUMN_ORDER if n not in PRESENTATION_ONLY)
    fs = build_field_set(
        resolver=ME2J_RESOLVER,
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
