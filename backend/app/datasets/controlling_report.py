"""The report over `controlling.cost_center_line_item`: KSB1's columns.

Owner, 2026-12-08: *"wire MB51_6400 and KSB1_1885 properly"*, then
*"fix all three"*.

A SIBLING OF `logistics_report.py`, `purchasing_report.py`,
`production_order_report.py` and `material_document_report.py`.

⚠ REBUILT AFTER I DELETED IT. See
`material_document_report.py`'s docstring for the full account: the
caller is `retrieval_routes._prepare`, which selects a resolver by
predicate, and a dataset matching no predicate falls through to the FI
resolver and raises `ResolutionError [DATASET_NOT_PROFILED]`, served as
a 500.

⚠ KSB1 HAS THREE RECONCILED AMOUNT COLUMNS, NOT ONE, and the choice of
a default is recorded here rather than assumed. From
`controlling_sources`, each dataset's `expected_amounts` reconciles:

  * `amount_controlling_area_currency` / `controlling_area_currency_code`
    (`WKGBTR`/`KWAER`) - EUR for both companies, area 1000 by SAP `TKA01`
  * `amount_object_currency` / `object_currency_code`
    (`WOGBTR`/`OWAER`) - INR for 6400, LKR for 1885
  * `amount_transaction_currency` / `transaction_currency_code`
    (`WTGBTR`/`TWAER`) - 15 currencies for 6400, 4 for 1885

The controlling-area pair is the DEFAULT because it is the figure KSB1's
own report totals on, and it has ONE currency per company, so a totals
panel over it is a single valid financial figure. The other two are
served as ordinary columns and remain selectable; **none is dropped**.

⚠ DO NOT INTERCHANGE THEM. This is `dmshb`-vs-`wrshb` (R-68) in a second
T-Code: the three columns are three different financial meanings of the
same line item, and the transaction-currency column spans 15 currencies,
so an unscoped `SUM` over it adds INR to JPY. `DatabaseTotals` refuses a
cross-currency aggregate and `totals_by_currency` breaks it down, which
is what protects the two non-default pairs.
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
from app.datasets.controlling_sources import (
    DERIVED_COLUMNS,
    EXECUTABLE_CONTROLLING_DATASETS,
    KSB1_1885,
    KSB1_6400,
)

#: The table the report reads.
CONTROLLING_TABLE: Final = (
    f"{KSB1_1885.target_schema}.{KSB1_1885.target_table}"
)

#: Registry ids for KSB1's 139 business columns: 7950-8088.
CONTROLLING_ID_BASE: Final = 7950

#: Dataset id -> report table. Both companies share one table.
#:
#: ⚠ CJI3 ALSO USES `controlling_sources` AND IS DELIBERATELY ABSENT.
#: `ControllingDataset`'s later fields exist so CJI3 can reuse the
#: loader, but CJI3_6400 is still `BLOCKED` (its per-T-Code table ruling
#: is an open owner decision) and holds 5,218 other-company rows whose
#: visibility is Q3. Adding it here would wire a blocked dataset.
CONTROLLING_TABLE_OF_DATASET: Final[dict[str, str]] = {
    KSB1_1885.dataset_id: CONTROLLING_TABLE,
    KSB1_6400.dataset_id: CONTROLLING_TABLE,
}

#: The delivered business columns, in package order. `DERIVED_COLUMNS`
#: (10) names what the package derived rather than sourced.
BUSINESS_COLUMN_ORDER: Final[tuple[str, ...]] = tuple(
    name
    for name in KSB1_1885.column_map.values()
    if name is not None and name not in DERIVED_COLUMNS
)

#: The selection screen's base date: `Posting Date` (`BUDAT`), the
#: owner-prescribed English name (Q17).
BUSINESS_DATE_COLUMN: Final = "posting_date"

#: The default amount/currency pair - see the module docstring for why
#: this pair and not the other two.
AMOUNT_COLUMN: Final = "amount_controlling_area_currency"
CURRENCY_COLUMN: Final = "controlling_area_currency_code"

#: Shown first; every other served column is returned too, hidden until
#: switched on.
DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "posting_date",
    "cost_center",
    "cost_element_code",
    "cost_element_description",
    AMOUNT_COLUMN,
    CURRENCY_COLUMN,
    "controlling_document_number",
    "line_item_text",
)


def is_controlling_report(dataset_id: str) -> bool:
    """True for a KSB1 dataset that is approved AND wired to a table."""
    return (
        dataset_id in EXECUTABLE_CONTROLLING_DATASETS
        and dataset_id in CONTROLLING_TABLE_OF_DATASET
    )


def column_id(name: str) -> int:
    """The stable id of one KSB1 business column."""
    if name not in BUSINESS_COLUMN_ORDER:
        raise KeyError(f"{name!r} is not a delivered KSB1 business column")
    return CONTROLLING_ID_BASE + BUSINESS_COLUMN_ORDER.index(name)


_UPPER: Final = frozenset({"id", "gl", "po", "wbs", "uom"})


def label_of(name: str) -> str:
    """The display label: the approved English name, as words."""
    words = [w.upper() if w in _UPPER else w for w in name.split("_")]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def _data_type(name: str) -> str:
    if name.endswith("_date"):
        return "date"
    if name in ("fiscal_year", "fiscal_period"):
        return "integer"
    # Amounts and quantities are numeric; everything else is served as
    # text. The amount columns are `numeric(23,2)` in the table and are
    # carried as `Decimal`, never `float`.
    if name.startswith(("amount_", "fixed_amount_", "variable_amount_")):
        return "amount"
    return "text"


def _concepts() -> dict[int, BusinessColumn]:
    return {
        column_id(name): BusinessColumn(
            business_column_id=column_id(name),
            canonical_name=name,
            display_label=label_of(name),
            data_type=_data_type(name),
        )
        for name in BUSINESS_COLUMN_ORDER
    }


def _mappings() -> list[ColumnMapping]:
    out: list[ColumnMapping] = []
    for dataset_id in CONTROLLING_TABLE_OF_DATASET:
        for position, (header_cell, name) in enumerate(
            KSB1_1885.column_map.items(), start=1
        ):
            if name is None or name in DERIVED_COLUMNS:
                continue
            out.append(ColumnMapping(
                business_column_id=column_id(name),
                dataset_id=dataset_id,
                physical_column=name,
                source_position=position,
                source_header=header_cell,
                # The package resolves by header cell; no SAP technical
                # name is claimed as the application-facing name (Q17).
                sap_field_name=None,
                status=MappingStatus.APPROVED,
                provenance=(
                    "owner approval 2026-12-08: 'wire MB51_6400 and "
                    "KSB1_1885 properly' "
                    "(controlling_sources."
                    "EXECUTABLE_CONTROLLING_DATASETS)"
                ),
            ))
    return out


def controlling_resolver() -> RegistryResolver:
    """KSB1's columns, approved for the KSB1 datasets only."""
    return RegistryResolver(
        columns=_concepts(),
        mappings=_mappings(),
        profiled_datasets=frozenset(CONTROLLING_TABLE_OF_DATASET),
        source=ResolutionSource.REAL_APPROVED,
    )


#: Built once at import: the column set is static, so a per-request
#: rebuild would be pure waste. Mirrors LOGISTICS_RESOLVER.
CONTROLLING_RESOLVER: Final = controlling_resolver()


def controlling_field_set(dataset_id: str) -> FieldSet:
    """All 139 columns: the default layout first, every other one switchable.

    Every delivered business column is RETURNED; `default_visible` only
    chooses what the grid shows before the user switches more on. Nothing
    is dropped (owner: never silently discard a field).
    """
    fs = build_field_set(
        resolver=controlling_resolver(),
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
