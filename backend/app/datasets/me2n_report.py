"""The report over `materials_management.me2n`, rebuilt from the cleared package.

Owner, 2026-12-09: *"me2n start import"*, choosing **rebuild like FI** and
**one date column**. Revision `0066` rebuilt the table from the verified
package `Data/ME2N/` (`app/datasets/me2n_package.py` is its catalogue), so
this module now describes the package's 67 business columns, not the old
chain's 69-position layout.

⚠ IDS ARE KEPT BY NAME. A stored column id must keep meaning the same
column, so ids come from `_LEGACY_ID_ORDER` - the old 69-position order,
frozen as a literal - and never from the package's own order. Two old ids
are RETIRED, never reused:

- `document_date` (8207, BLDAT): the package delivers ONE date per row,
  BEDAT, stored as `purchase_order_date` (8228) for BOTH companies. In the
  old 6400 file BLDAT equalled BEDAT in all 1,198,981 rows; Q27's
  semantics ruling is still pending, and the owner chose one column.
- `item_category` (8214, old position 16): measured 2026-12-09 BYTE-
  IDENTICAL to PSTYP (old position 44, `item_category_purchasing`) in all
  1,198,981 rows of `ME2N_6400_2009-07-01_2024-03-31.csv` (0 -> 690,642,
  7 -> 485,566, 3 -> 16,306, 9 -> 6,467), so storing PSTYP once loses no
  value.

The base date is therefore `purchase_order_date` for both datasets; the
package populates it in all 1,198,981 + 8,719 rows.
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
from app.datasets import me2n_package as P

#: The table the report reads. Schema-qualified; passed through the query
#: builder's identifier check like every other table.
ME2N_TABLE: Final = f"{P.SCHEMA}.{P.TABLE}"

#: Registry ids for ME2N's 69 columns: 8200-8268. Clear of the FI registry
#: (max 1022), ZFI114 (7000-7052), ME2K (7200-7321), COOIS (7400-7645),
#: MB51 (7700-7915), KSB1 (7950-8088) and per-T-Code (9000+). A test pins
#: every range pairwise disjoint.
ME2N_ID_BASE: Final = 8200

#: Dataset id -> report table. One entry per wired ME2N dataset. Both
#: companies share one table; RLS and the dataset scope separate them.
ME2N_TABLE_OF_DATASET: Final[dict[str, str]] = {
    "ME2N_6400": ME2N_TABLE,
    "ME2N_1885": ME2N_TABLE,
}

#: The id order, FROZEN: the pre-0066 69-position layout. Ids are
#: `ME2N_ID_BASE + index` here, so a column keeps its id across the rebuild.
#: Never reorder or edit; append only.
_LEGACY_ID_ORDER: Final[tuple[str, ...]] = (
    "release_indicator", "release_state", "purchasing_document_number",
    "purchasing_document_item", "purchasing_document_type",
    "purchasing_document_category", "purchasing_group_code", "document_date",
    "vendor_or_supplying_plant", "purchasing_organization_code", "material_code",
    "item_short_text", "material_group_code", "deletion_indicator_item",
    "item_category", "account_assignment_category", "plant_code",
    "storage_location_code", "order_quantity", "order_unit_of_measure",
    "quantity_in_stockkeeping_unit", "stockkeeping_unit", "net_price_amount",
    "document_currency_code", "quantity_still_to_invoice", "value_still_to_invoice",
    "quantity_still_to_deliver", "value_still_to_deliver", "purchase_order_date",
    "net_order_value_amount", "stock_segment", "item_category_purchasing",
    "item_category_external", "requirement_tracking_number", "price_unit",
    "outline_agreement_number", "principal_agreement_item",
    "target_value_header_amount", "total_open_value_amount", "open_value_amount",
    "released_value_amount", "target_quantity", "open_target_quantity",
    "quantity_released_to_date", "validity_period_start_date",
    "validity_period_end_date", "quotation_deadline_date", "rfq_status",
    "collective_number", "number_of_positions", "control_indicator",
    "purchasing_info_record", "package_number", "release_group",
    "release_strategy", "issuing_storage_location", "vendor_name",
    "order_price_unit", "tax_code", "tax_jurisdiction_code",
    "incomplete_indicator", "notified_quantity", "requirement_segment",
    "configurable_item_number", "external_sort_number",
    "external_hierarchy_category", "requirement_urgency", "requirement_priority",
    "smart_number",
)

#: Retired ids: see the module docstring. Never served, never reused.
RETIRED_COLUMNS: Final[frozenset[str]] = frozenset({"document_date", "item_category"})

#: The served business columns, in the PACKAGE's delivered order.
BUSINESS_COLUMN_ORDER: Final[tuple[str, ...]] = tuple(
    c[0] for c in P.COLUMNS if c[0] in P.BUSINESS_COLUMNS
)

#: The catalogue type of each served column.
_TYPE_OF: Final[dict[str, str]] = {c[0]: c[1] for c in P.COLUMNS}

#: The package column each served column was read from (its own name).
_PACKAGE_COLUMN_OF: Final[dict[str, str]] = {c[0]: c[2] for c in P.COLUMNS}

#: The package populates `purchase_order_date` (BEDAT) in every row of both
#: companies, so one base date serves both. Kept per dataset so a future
#: ME2N dataset must state its own.
BUSINESS_DATE_OF_DATASET: Final[dict[str, str]] = {
    "ME2N_6400": "purchase_order_date",
    "ME2N_1885": "purchase_order_date",
}

#: The amount the totals sum and the column that scopes it (R-68). ME2N
#: spans 11 document currencies, so a single aggregate is invalid and the
#: totals are always per currency.
AMOUNT_COLUMN: Final = "net_order_value_amount"
CURRENCY_COLUMN: Final = "document_currency_code"

#: Shown first; every other served column is returned too, hidden until
#: switched on. ⚠ Checked against `BUSINESS_COLUMN_ORDER` by a test -
#: my draft wrote `short_text` and the real name is `item_short_text`.
#: A guessed name is silently dropped from the default layout.
DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "purchasing_document_number",
    "purchasing_document_item",
    "material_code",
    "item_short_text",
    "vendor_or_supplying_plant",
    "net_order_value_amount",
    "document_currency_code",
)



def is_me2n_report(dataset_id: str) -> bool:
    """True for an ME2N dataset that is approved AND wired to a table."""
    from app.datasets.purchasing_sources import EXECUTABLE_PURCHASING_DATASETS

    return (
        dataset_id in EXECUTABLE_PURCHASING_DATASETS
        and dataset_id in ME2N_TABLE_OF_DATASET
    )


def business_date_column(dataset_id: str) -> str:
    """The base date for one ME2N dataset, or a refusal.

    Refuses rather than defaulting: a wrong base date on a MANDATORY date
    filter returns zero rows and looks like an empty archive.
    """
    try:
        return BUSINESS_DATE_OF_DATASET[dataset_id]
    except KeyError as exc:
        raise KeyError(
            f"{dataset_id!r} has no measured ME2N base date; a default "
            f"would risk a column that is empty for this dataset"
        ) from exc


def column_id(name: str) -> int:
    """The stable id of one ME2N business column."""
    if name not in BUSINESS_COLUMN_ORDER:
        raise KeyError(f"{name!r} is not a served ME2N column")
    return ME2N_ID_BASE + _LEGACY_ID_ORDER.index(name)


_UPPER: Final = frozenset({"id", "gl", "po", "gst", "uom", "mrp"})


def label_of(name: str) -> str:
    """The display label: the approved English name, as words."""
    words = [w.upper() if w in _UPPER else w for w in name.split("_")]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def _data_type(name: str) -> str:
    """The catalogue's own type; character types display as text."""
    t = _TYPE_OF[name]
    return "text" if t.startswith("varchar") else t


def _concepts() -> dict[int, BusinessColumn]:
    out: dict[int, BusinessColumn] = {}
    for name in BUSINESS_COLUMN_ORDER:
        cid = column_id(name)
        out[cid] = BusinessColumn(
            business_column_id=cid,
            canonical_name=name,
            display_label=label_of(name),
            data_type=_data_type(name),
        )
    return out


def _mappings() -> list[ColumnMapping]:
    out: list[ColumnMapping] = []
    for dataset_id in ME2N_TABLE_OF_DATASET:
        for position, name in enumerate(BUSINESS_COLUMN_ORDER, start=1):
            out.append(ColumnMapping(
                business_column_id=column_id(name),
                dataset_id=dataset_id,
                physical_column=name,
                source_position=position,
                source_header=_PACKAGE_COLUMN_OF[name],
                # No SAP technical name is exposed application-facing (Q17);
                # the package catalogue keeps it as provenance.
                sap_field_name=None,
                status=MappingStatus.APPROVED,
                provenance=(
                    "owner approval 2026-12-07 (ME2N business column names); "
                    "package rebuild 0066, owner 2026-12-09 ('me2n start "
                    "import', one date column)"
                ),
            ))
    return out


def me2n_resolver() -> RegistryResolver:
    """ME2N's columns, approved for the ME2N datasets only."""
    return RegistryResolver(
        columns=_concepts(),
        mappings=_mappings(),
        # "Profiled" gates fiscal and column selection (R-48). ME2N has no
        # fiscal year or period column, so no period selection is offered
        # and none is derived.
        profiled_datasets=frozenset(ME2N_TABLE_OF_DATASET),
        source=ResolutionSource.REAL_APPROVED,
    )


#: Built once at import: the column set is static, so a per-request
#: rebuild would be pure waste. Mirrors LOGISTICS_RESOLVER.
ME2N_RESOLVER: Final = me2n_resolver()


def me2n_field_set(dataset_id: str) -> FieldSet:
    """All 67 served columns: the default layout first, every other one switchable.

    Every delivered business column is RETURNED; `default_visible` only
    chooses what the grid shows before the user switches more on. Nothing
    is dropped (owner: never silently discard a field).
    """
    fs = build_field_set(
        resolver=me2n_resolver(),
        dataset_id=dataset_id,
        concept_ids=tuple(column_id(n) for n in BUSINESS_COLUMN_ORDER),
    )

    def dressed(f: FieldDescriptor, visible: bool) -> FieldDescriptor:
        return FieldDescriptor(
            field=f.field, label=f.label, display_type=f.display_type,
            business_column_id=f.business_column_id,
            is_identifier=f.is_identifier, basis_field=f.basis_field,
            sortable=f.sortable, filterable=f.filterable,
            default_visible=visible,
        )

    by_name = {f.field: f for f in fs.fields}
    shown = [dressed(by_name[n], True) for n in DEFAULT_VISIBLE if n in by_name]
    rest = [dressed(f, False) for f in fs.fields if f.field not in DEFAULT_VISIBLE]
    return FieldSet(
        dataset_id=fs.dataset_id, fields=(*shown, *rest), omitted=fs.omitted,
    )


# --- Selection criteria (owner 2026-12-09) ------------------------------
#
# "PO status" is NOT a stored ME2N column: the package has no status field
# (RFQ status STATU is empty in every row). The owner chose 2026-12-09 to
# DERIVE it from the two open quantities, the way SAP's own ME2N selection
# parameters select open goods receipts and open invoices. Measured over all
# 1,207,700 rows: 0 NULL in either quantity; 11 rows (6400) carry a negative
# one, which counts as nothing open.
#
#   open_for_delivery  quantity_still_to_deliver > 0   1885: 230   6400: 41,611
#   open_for_invoice   quantity_still_to_invoice > 0   1885: 235   6400: 23,791
#   closed             both <= 0
#
# A PO line can be open for delivery AND for invoice; ticking several
# statuses matches a line in ANY of them. The definitions are code, never
# user text: the route maps a status key to these fixed conditions and binds
# every constant.

#: The filter field the selection screen sends for PO status. Virtual: it is
#: no column of the table and appears in no grid.
PO_STATUS_FIELD: Final = "purchase_order_status"

#: Status key -> condition groups (OR of AND-groups) on served columns.
PO_STATUS_CONDITIONS: Final[
    dict[str, tuple[tuple[tuple[str, str, int], ...], ...]]
] = {
    "open_for_delivery": ((("quantity_still_to_deliver", ">", 0),),),
    "open_for_invoice": ((("quantity_still_to_invoice", ">", 0),),),
    "closed": (
        (
            ("quantity_still_to_deliver", "<=", 0),
            ("quantity_still_to_invoice", "<=", 0),
        ),
    ),
}

#: Columns the selection screen offers as a tick-list of the values present
#: in the published data (owner 2026-12-09). Measured distinct values:
#: plant 40 (6400) / 1 (1885); purchasing group 38 / 8.
PICKLIST_FIELDS: Final[tuple[str, ...]] = ("plant_code", "purchasing_group_code")
