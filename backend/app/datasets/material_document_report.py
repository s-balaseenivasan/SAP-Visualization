"""The report over `logistics.material_document_item`: MB51's columns.

Owner, 2026-12-08: *"wire MB51_6400 and KSB1_1885 properly"*, then
*"fix all three"* after a UI check found MB51@6400 answering **`GEN_500`**
on execute.

⚠ THIS MODULE WAS WRITTEN, DELETED AND REBUILT, AND THE DELETION WAS THE
MISTAKE. I wrote it, found it had no caller, and deleted it rather than
commit dead code. The caller is `retrieval_routes._prepare`, which picks
a resolver by predicate - `is_logistics_report`, `is_purchasing_report`,
the wide per-T-Code table, else the FI resolver. MB51 matched none, fell
through to the FI resolver, and that resolver profiles only the four FBL
datasets, so `resolve()` raised
`ResolutionError [DATASET_NOT_PROFILED]` - served to the user as a 500.
Backend tests did not catch it because the integration suite SKIPS these
datasets (`archive_analyst` cannot execute them under §9 per-T-Code scope
narrowing), so the grid "is not observable here" - a skip in place of a
pass. Only driving the real request path found it.

A SIBLING OF `logistics_report.py`, `purchasing_report.py` and
`production_order_report.py`, NOT A NEW DESIGN.

WHERE THE COLUMN LIST COMES FROM
--------------------------------
`material_document_sources.COLUMN_MAP` (227 entries) is the package
layout the importer validates against; `DERIVED_COLUMNS` (12) names what
the package derived rather than sourced. The business columns are the
difference: **216**.

⚠ `DERIVED_COLUMNS` IS USED RATHER THAN A SUBSTRING TEST. My first
attempt filtered names containing `t_code`, which also matched
`plant_code`, `receiving_plant_code` and `gl_account_code` - three real
business columns silently dropped. The project already declares the
authoritative set.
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
from app.datasets.material_document_sources import (
    COLUMN_MAP,
    DERIVED_COLUMNS,
    EXECUTABLE_MATERIAL_DOCUMENT_DATASETS,
    MB51_1885,
    MB51_6400,
)

#: The table the report reads. Schema-qualified; passed through the query
#: builder's identifier check like every other table.
MATERIAL_DOCUMENT_TABLE: Final = (
    f"{MB51_6400.target_schema}.{MB51_6400.target_table}"
)

#: Registry ids for MB51's 216 business columns: 7700-7915. A test pins
#: every report module's range pairwise disjoint.
MATERIAL_DOCUMENT_ID_BASE: Final = 7700

#: Dataset id -> report table. Both companies share one table; RLS and
#: the dataset scope separate them.
MATERIAL_DOCUMENT_TABLE_OF_DATASET: Final[dict[str, str]] = {
    MB51_6400.dataset_id: MATERIAL_DOCUMENT_TABLE,
    MB51_1885.dataset_id: MATERIAL_DOCUMENT_TABLE,
}

#: The delivered business columns, in package order.
BUSINESS_COLUMN_ORDER: Final[tuple[str, ...]] = tuple(
    name for name in COLUMN_MAP.values() if name not in DERIVED_COLUMNS
)

#: The selection screen's base date: `Posting Date`. MEASURED over all
#: 25,395,902 published MB51@6400 rows (2026-12-08): populated in every
#: row, 2009-07-27 .. 2024-03-31.
#:
#: ⚠ `document_date` was REJECTED on the measurement: 25,395,790
#: populated - 112 short, the quarantined rows - over 1995-06-30 ..
#: 2025-03-05, outside the extraction window, because SAP document dates
#: carry data-entry slips. A MANDATORY filter over it would silently
#: exclude those 112 rows from every result. `entry_date` is 100%
#: populated but dates the data entry, not the goods movement.
BUSINESS_DATE_COLUMN: Final = "posting_date"
UNIT_COLUMN: Final = "base_unit_of_measure"
QUANTITY_COLUMN: Final = "quantity"

#: Shown first; every other served column is returned too, hidden until
#: switched on. Checked against `BUSINESS_COLUMN_ORDER` by a test.
DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "posting_date",
    "material_document_number",
    "material_document_item",
    "material_code",
    "material_description",
    "plant_code",
    "storage_location_code",
    "movement_type_code",
)


def is_material_document_report(dataset_id: str) -> bool:
    """True for an MB51 dataset that is approved AND wired to a table."""
    return (
        dataset_id in EXECUTABLE_MATERIAL_DOCUMENT_DATASETS
        and dataset_id in MATERIAL_DOCUMENT_TABLE_OF_DATASET
    )


def column_id(name: str) -> int:
    """The stable id of one MB51 business column."""
    if name not in BUSINESS_COLUMN_ORDER:
        raise KeyError(f"{name!r} is not a delivered MB51 business column")
    return MATERIAL_DOCUMENT_ID_BASE + BUSINESS_COLUMN_ORDER.index(name)


_UPPER: Final = frozenset({"id", "gl", "po", "gst", "uom", "wbs"})


def label_of(name: str) -> str:
    """The display label: the approved English name, as words."""
    words = [w.upper() if w in _UPPER else w for w in name.split("_")]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def _concepts() -> dict[int, BusinessColumn]:
    out: dict[int, BusinessColumn] = {}
    for name in BUSINESS_COLUMN_ORDER:
        cid = column_id(name)
        data_type = "date" if name.endswith("_date") else "text"
        if name == "material_document_year":
            data_type = "integer"
        out[cid] = BusinessColumn(
            business_column_id=cid,
            canonical_name=name,
            display_label=label_of(name),
            data_type=data_type,
            quantity_basis_column=UNIT_COLUMN if name == QUANTITY_COLUMN else None,
        )
    return out


def _mappings() -> list[ColumnMapping]:
    out: list[ColumnMapping] = []
    for dataset_id in MATERIAL_DOCUMENT_TABLE_OF_DATASET:
        for position, (package_col, name) in enumerate(
            COLUMN_MAP.items(), start=1
        ):
            if name in DERIVED_COLUMNS:
                continue
            out.append(ColumnMapping(
                business_column_id=column_id(name),
                dataset_id=dataset_id,
                physical_column=name,
                source_position=position,
                source_header=package_col,
                # The package resolves by column name, so no SAP
                # technical name is claimed here (Q17).
                sap_field_name=None,
                status=MappingStatus.APPROVED,
                provenance=(
                    "owner approval 2026-12-08: 'wire MB51_6400 and "
                    "KSB1_1885 properly' "
                    "(material_document_sources."
                    "EXECUTABLE_MATERIAL_DOCUMENT_DATASETS)"
                ),
            ))
    return out


def material_document_resolver() -> RegistryResolver:
    """MB51's columns, approved for the MB51 datasets only."""
    return RegistryResolver(
        columns=_concepts(),
        mappings=_mappings(),
        # "Profiled" gates fiscal and column selection (R-48). MB51 has a
        # document year but no posting PERIOD, so no period selection is
        # offered and none is derived.
        profiled_datasets=frozenset(MATERIAL_DOCUMENT_TABLE_OF_DATASET),
        source=ResolutionSource.REAL_APPROVED,
    )


#: Built once at import: the column set is static, so a per-request
#: rebuild would be pure waste. Mirrors LOGISTICS_RESOLVER.
MATERIAL_DOCUMENT_RESOLVER: Final = material_document_resolver()


def material_document_field_set(dataset_id: str) -> FieldSet:
    """All 216 columns: the default layout first, every other one switchable.

    Every delivered business column is RETURNED; `default_visible` only
    chooses what the grid shows before the user switches more on. Nothing
    is dropped (owner: never silently discard a field).
    """
    fs = build_field_set(
        resolver=material_document_resolver(),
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
