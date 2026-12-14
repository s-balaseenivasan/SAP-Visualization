"""The report over `production.production_order`: COOIS's delivered columns.

Owner, 2026-12-08: *"use GSTRP basic start date and add coois to allow
list"*, after *"add coois to catalogue"*. COOIS_6400 was PUBLISHED the
same day and was unreachable: the landing screen reads
`app.contract.catalogue.CATALOGUE`, and a catalogue entry additionally
requires a selection configuration, which requires a registry-backed
`business_column_id`. This module supplies those ids.

A SIBLING OF `logistics_report.py` AND `purchasing_report.py`, NOT A NEW
DESIGN. Same shape: an id base clear of every other range, one
`BusinessColumn` per delivered column, one APPROVED `ColumnMapping` per
column, and a resolver scoped to this dataset alone.

WHERE THE COLUMN LIST COMES FROM, AND WHY NOT FROM CODE
-------------------------------------------------------
ZFI114 and ME2K carry an in-code `column_map`. COOIS does not: its 246
columns live in `COOIS/metadata/coois_column_mapping.csv`, which the
importer treats as the authority on the delivered layout and checks the
package header against byte for byte (R-67). Re-declaring those 246
names in Python would create a second authority that can drift from the
one the importer enforces, so this module READS THE SAME FILE. A missing
or altered mapping file raises rather than falling back to a partial
list: a silently short column list would present a 246-column dataset as
a smaller one, and nothing downstream could tell.

⚠ `output_position` IS THE DELIVERED POSITION AND IS NOT ASSUMED TO BE
THE ROW ORDER. The ids are assigned over the file's rows sorted by
`output_position`, so a mapping file whose rows were ever reordered
yields the same id for the same column.

WHAT IS NOT OFFERED, AND WHY
----------------------------
* The 26 `*_quarantined` flags and `committed_date_source_value` are
  DERIVED, NOT SOURCED, and are not delivered columns; they are not
  registry concepts. The quarantine state reaches the UI as a field
  annotation, not as a business column.
* Provenance columns (`dataset_version_id`, `import_run_id`,
  `mapping_version`, `original_source_file`, `original_source_row_number`,
  `fact_id`, `created_at`, `extraction_system`) are infrastructure.
* No SAP technical name is application-facing (Q17). `sap_field_name`
  carries it as provenance only, which is what the column mapping is for.

⚠ THE 76,420 HIGH DATES. `committed_date` is NULL in 76,420 of 277,296
rows because the source held `9999-12-31`, SAP's high date, ruled
acceptable by the owner on 2026-12-08 with the storage decision
"keep NULL + flag". The delivered value is preserved in
`committed_date_source_value`. A blank `committed_date` here therefore
means EITHER "open-ended" (flag set, 76,420 rows) OR "the source held
nothing" (flag clear) - two different facts about the archive, which is
why the flag is not discarded.
"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import Final

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)
from app.contract.fields import FieldDescriptor, FieldSet, build_field_set
from app.datasets.production_order_sources import (
    COOIS_6400,
    EXECUTABLE_PRODUCTION_ORDER_DATASETS,
    LINEAGE_RENAMES,
)

#: The table the report reads. Schema-qualified; passed through the query
#: builder's identifier check like every other table.
PRODUCTION_ORDER_TABLE: Final = f"{COOIS_6400.target_schema}.{COOIS_6400.target_table}"

#: Registry ids for COOIS's 246 columns: 7400-7645. Clear of the FI
#: registry (max 1022), ZFI114 (7000-7052), ME2K (7200-7321), the
#: real-chain range (8000+) and the per-T-Code range (9000+).
PRODUCTION_ORDER_ID_BASE: Final = 7400

#: The selection screen's base date: `Basic start date` (GSTRP), chosen by
#: the owner 2026-12-08. MEASURED over all 277,296 published rows:
#: populated in every row, range 2009-07-21 .. 2024-03-29 - read from the
#: published table, not from the extraction run name's 20090701_20240331.
#:
#: ⚠ `created_on_date` (ERDAT) is equally 100% populated and was NOT
#: chosen: it records when the ROW was created, not when the production
#: order starts, so a date filter over it would answer a different
#: question. The owner named GSTRP explicitly.
BUSINESS_DATE_COLUMN: Final = "basic_start_date"

#: Columns the UI shows first, in this order. Every other delivered column
#: is served too, hidden until switched on.
#: ⚠ Every name here is CHECKED against the mapping file by
#: `test_default_visible_columns_are_delivered`. My first draft guessed
#: four (`material_number`, `order_type`, `plant`, `order_status`) and
#: none exists - the delivered names are `material_code`,
#: `order_type_code`, `plant_code` and `user_status`/`system_status`. A
#: guessed name would have been silently dropped from the default layout.
#: COOIS's amount/currency pair. MEASURED over all 277,296 published
#: rows 2026-12-08: `currency_code` is **INR** in every row and
#: `estimated_costs_amount` is populated in every row, so a totals panel
#: over the pair is a single valid financial figure.
#:
#: ⚠ NAMED EXPLICITLY BECAUSE THE DEFAULT IS WRONG HERE. `_Prepared`
#: defaults to `amount_transaction_currency`/`transaction_currency_code`,
#: which are FI column names COOIS does not have - measured on the live
#: request path as `psycopg.errors.UndefinedColumn: column
#: "transaction_currency_code" does not exist`, served as `500 GEN_500`.
AMOUNT_COLUMN: Final = "estimated_costs_amount"
CURRENCY_COLUMN: Final = "currency_code"


DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "basic_start_date",
    "order_number",
    "material_code",
    "material_description",
    "order_type_code",
    "plant_code",
    "order_quantity",
    "system_status",
)


class ProductionOrderMappingUnavailable(RuntimeError):
    """The mapping file could not be read, so no id can be assigned."""


#: Dataset id -> report table. One entry per wired COOIS dataset.
#: Written out rather than derived from the allow-list, so wiring a new
#: COOIS company is a DELIBERATE edit here and not an automatic
#: consequence of approving its import.
PRODUCTION_ORDER_TABLE_OF_DATASET: Final[dict[str, str]] = {
    COOIS_6400.dataset_id: PRODUCTION_ORDER_TABLE,
}


def is_production_order_report(dataset_id: str) -> bool:
    """True for a COOIS dataset that is approved AND wired to a table."""
    return (
        dataset_id in EXECUTABLE_PRODUCTION_ORDER_DATASETS
        and dataset_id in PRODUCTION_ORDER_TABLE_OF_DATASET
    )


def _mapping_path() -> Path:
    """Use a delivered mapping when present, or the bundled approved mapping."""
    from app.core.settings import get_settings

    root = get_settings().archive_data_root
    if root is not None:
        delivered_mapping = root / COOIS_6400.mapping_file
        if delivered_mapping.is_file():
            return delivered_mapping
    return Path(__file__).with_name("coois_column_mapping.csv")


@lru_cache(maxsize=1)
def delivered_columns() -> tuple[tuple[int, str, str, str, str], ...]:
    """`(output_position, name, postgres_type, sap_field, source_header)`.

    Sorted by `output_position`, so the ids do not depend on row order in
    the file. Cached: the file is read-only source data.
    """
    path = _mapping_path()
    if not path.is_file():
        raise ProductionOrderMappingUnavailable(
            f"COOIS column mapping not found at {path}. It is the authority on "
            f"the delivered layout (the importer checks the package header "
            f"against it), so no business column id can be assigned without "
            f"it. Set ARCHIVE_DATA_ROOT to the archive root."
        )
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ProductionOrderMappingUnavailable(f"{path} holds no rows")
    out: list[tuple[int, str, str, str, str]] = []
    for r in rows:
        out.append((
            int(r["output_position"]),
            # ⚠ THE LINEAGE RENAME MUST BE APPLIED HERE. The mapping file
            # carries the PACKAGE's own column name, and the importer
            # renames three lineage columns on the way in
            # (`LINEAGE_RENAMES`) so they cannot be confused with this
            # project's provenance. Taking the mapping's name verbatim
            # therefore selected `source_file` and `source_row_no`, which
            # do not exist on `production.production_order` - the real
            # columns are `original_source_file` and
            # `original_source_row_number`.
            #
            # Measured on the live request path 2026-12-08, the moment the
            # owner's grant made COOIS reachable:
            #   psycopg.errors.UndefinedColumn:
            #   column "source_file" does not exist
            #   HINT: Perhaps you meant ... "production_order.source_file_id"
            # served to the user as `500 GEN_500`.
            #
            # EXACTLY 2 of 246 columns were affected; the other 244 and all
            # five renamed columns are stored correctly, so this was a
            # defect in the REPORT's column list, never in the data.
            LINEAGE_RENAMES.get(
                r["english_column_name"], r["english_column_name"]
            ),
            r["postgres_type"],
            r["sap_technical_name"],
            r["source_header"],
        ))
    out.sort(key=lambda t: t[0])
    names = [t[1] for t in out]
    if len(set(names)) != len(names):
        raise ProductionOrderMappingUnavailable(
            f"{path}: english_column_name is not unique; an id keyed on it "
            f"would bind two columns to one concept."
        )
    return tuple(out)


def column_order() -> tuple[str, ...]:
    """The delivered column names, in delivered order."""
    return tuple(name for _, name, _, _, _ in delivered_columns())


def column_id(name: str) -> int:
    """The stable id of one COOIS column."""
    order = column_order()
    if name not in order:
        raise KeyError(f"{name!r} is not a delivered COOIS column")
    return PRODUCTION_ORDER_ID_BASE + order.index(name)


_UPPER: Final = frozenset({"id", "wo", "bom", "gst", "uom", "mrp", "po"})


def label_of(name: str) -> str:
    """The display label: the approved English name, as words.

    Presentation of an approved name, never a new name - the words are
    the name's own, in its own order.
    """
    words = [w.upper() if w in _UPPER else w for w in name.split("_")]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def _data_type(postgres_type: str) -> str:
    """The field-set type, derived from the mapping's own declared type.

    Derived rather than guessed from the NAME: a column called
    `*_date` that the mapping types `integer` is a day count, not a date
    (measured elsewhere in this archive), and typing it by its name would
    present a number as a calendar date.
    """
    t = postgres_type.strip().strip('"').lower()
    if t.startswith("numeric"):
        return postgres_type.strip().strip('"')
    if t in ("date", "time", "integer"):
        return t
    return "text"


def _concepts() -> dict[int, BusinessColumn]:
    out: dict[int, BusinessColumn] = {}
    for _, name, pg_type, _, _ in delivered_columns():
        cid = column_id(name)
        out[cid] = BusinessColumn(
            business_column_id=cid,
            canonical_name=name,
            display_label=label_of(name),
            data_type=_data_type(pg_type),
        )
    return out


def _mappings() -> list[ColumnMapping]:
    out: list[ColumnMapping] = []
    for position, name, _, sap_field, header in delivered_columns():
        out.append(ColumnMapping(
            business_column_id=column_id(name),
            dataset_id=COOIS_6400.dataset_id,
            physical_column=name,
            source_position=position,
            source_header=header,
            # Provenance ONLY, never application-facing (Q17). The mapping
            # file names it, so it is recorded rather than discarded.
            sap_field_name=sap_field or None,
            status=MappingStatus.APPROVED,
            provenance=(
                "owner approval 2026-12-08: 'use GSTRP basic start date and "
                "add coois to allow list' "
                "(production_order_sources.EXECUTABLE_PRODUCTION_ORDER_DATASETS)"
            ),
        ))
    return out


def production_order_resolver() -> RegistryResolver:
    """COOIS's columns, approved for COOIS only."""
    return RegistryResolver(
        columns=_concepts(),
        mappings=_mappings(),
        # "Profiled" gates fiscal and column selection (R-48). COOIS has no
        # fiscal year or period column at all, so no fiscal selection is
        # offered and none is derived - deriving one would invent a fact.
        profiled_datasets=EXECUTABLE_PRODUCTION_ORDER_DATASETS,
        source=ResolutionSource.REAL_APPROVED,
    )


@lru_cache(maxsize=1)
def production_order_resolver_cached() -> RegistryResolver:
    """The COOIS resolver, built once per process ON FIRST USE.

    ⚠ DELIBERATELY NOT A MODULE-LEVEL SINGLETON like
    `LOGISTICS_RESOLVER`. COOIS reads its 246 columns from the package
    mapping under `ARCHIVE_DATA_ROOT` at runtime, so building the
    resolver at import time would raise
    `ProductionOrderMappingUnavailable` whenever that setting is unset -
    and an import-time raise takes down the WHOLE application, including
    `/health/live` and every unrelated T-Code. Deferring it means a
    missing archive root fails only the COOIS request that needs it,
    with its own named error.
    """
    return production_order_resolver()


def production_order_field_set(dataset_id: str) -> FieldSet:
    """All 246 columns: the default layout first, every other one switchable.

    Every delivered business column is RETURNED; `default_visible` only
    chooses what the grid shows before the user switches more on. Nothing
    is dropped (owner: never silently discard a field).
    """
    fs = build_field_set(
        resolver=production_order_resolver_cached(),
        dataset_id=dataset_id,
        # COOIS reads its column list from the package mapping at
        # runtime, so the order comes from `column_order()`, not a
        # module-level constant.
        concept_ids=tuple(column_id(n) for n in column_order()),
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
