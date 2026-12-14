"""The report over `materials_management.mkvz`: MKVZ@6400 on screen.

Revision 0072 built the table from the MKVZ processed package (the report list);
revision 0077 added the DERIVED `plant_code` (LFA1-WERKS of the vendor). Both
owner-approved 2026-12-09.

Selection criteria (owner 2026-12-09): plant, purchasing organization, company code,
supplier, account group. MKVZ is vendor MASTER DATA: there is no date, so the screen
has no base range (selection mode MASTER_DATA, as VCUST). Company code is the
extraction scope 6400 - the dataset choice, not a field of the vendor row.

Its ids are its OWN (8700-8725). The three package evidence columns (source file
name, row number, delivered currency code) are not served.

NO TOTALS: the only amount, the minimum order value, is 0.00 in all 11,712 rows
(measured), and the rows are vendors, not transactions.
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
from app.datasets import mkvz_package as _Z

MKVZ_TABLE: Final = f"{_Z.SCHEMA}.{_Z.TABLE}"

#: Registry ids for MKVZ's 26 columns: 8700-8725. Clear of every other report's
#: range (ME2N 8200-, ME2J 8300-, ME2M 8500-8621, VCUST 8850-, per-T-Code 9000+).
MKVZ_ID_BASE: Final = 8700

MKVZ_TABLE_OF_DATASET: Final[dict[str, str]] = {
    d.dataset_id: MKVZ_TABLE for d in _Z.MKVZ_DATASETS
}
EXECUTABLE_MKVZ_DATASETS: Final = frozenset(MKVZ_TABLE_OF_DATASET)

#: Tick-list fields (owner 2026-12-09). The supplier is a typed list.
PICKLIST_FIELDS: Final[tuple[str, ...]] = (
    "plant_code", "purchasing_organization_code", "vendor_account_group_code",
)

BUSINESS_COLUMN_ORDER: Final[tuple[str, ...]] = (*_Z.BUSINESS_COLUMNS, *_Z.DERIVED_COLUMNS)
AMOUNT_COLUMNS: Final = frozenset(
    n for n in _Z.BUSINESS_COLUMNS if _Z.TYPE_OF[n] == "numeric(23,2)")
CURRENCY_COLUMN: Final = "order_currency"
_SOURCE_OF: Final = {c[0]: c for c in _Z.COLUMNS}
_POSITION_OF: Final = {c[2]: i for i, c in enumerate(_Z.COLUMNS, start=2)}

DEFAULT_VISIBLE: Final[tuple[str, ...]] = (
    "vendor_code",
    "vendor_name",
    "purchasing_organization_code",
    "purchasing_organization_description",
    "vendor_account_group_code",
    "plant_code",
    "city",
    "country_code",
    "order_currency",
    "payment_terms_key",
    "incoterms_code",
    "central_purchasing_block",
    "purchasing_organization_purchasing_block",
)

_LABELS: Final[dict[str, str]] = {
    "vendor_code": "Supplier",
    "vendor_name": "Supplier name",
    "vendor_account_group_code": "Account group",
    "purchasing_organization_code": "Purchasing organization",
    "purchasing_organization_description": "Purchasing organization name",
    "plant_code": "Plant",
    "country_code": "Country",
    "payment_terms_key": "Payment terms",
    "incoterms_code": "Incoterms",
    "incoterms_part_2": "Incoterms (part 2)",
}

NOTES: Final[dict[str, str]] = {
    "plant_code": (
        "Calculated by the archive, not part of SAP's MKVZ list: the plant the "
        "supplier itself represents, from SAP's vendor master (set for 122 internal "
        "plant-suppliers only; empty for every other supplier)."
    ),
    "order_currency": (
        "ISO 4217. 27 rows were delivered as 'RMB' and are stored as CNY (Q19). "
        "556 rows carry no order currency."
    ),
    "minimum_order_value": "0.00 for every supplier in the archive, as SAP delivered it.",
}


def column_id(name: str) -> int:
    """The stable id of one MKVZ column."""
    return MKVZ_ID_BASE + BUSINESS_COLUMN_ORDER.index(name)


def _label(name: str) -> str:
    if name in _LABELS:
        return _LABELS[name]
    text = name.replace("_", " ")
    return text[:1].upper() + text[1:]


def _data_type(name: str) -> str:
    if name in AMOUNT_COLUMNS:
        return "numeric(23,2)"
    if name == "number_of_purchasing_organizations":
        return "integer"
    return "text"


def _mapping(dataset_id: str, name: str) -> ColumnMapping:
    if name in _Z.DERIVED_COLUMNS:
        return ColumnMapping(
            business_column_id=column_id(name), dataset_id=dataset_id,
            physical_column=name, source_position=0,
            source_header="(derived in the database, revision 0077, from LFA1-WERKS)",
            sap_field_name=None, status=MappingStatus.APPROVED,
            provenance="owner 2026-12-09: Plant 'Add from LFA1' (revision 0077)",
        )
    src = _SOURCE_OF[name]
    return ColumnMapping(
        business_column_id=column_id(name), dataset_id=dataset_id,
        physical_column=name, source_position=_POSITION_OF[src[2]],
        source_header=src[4],
        sap_field_name=None,  # provenance only; never application-facing (Q17)
        status=MappingStatus.APPROVED,
        provenance=(
            "owner 2026-12-09 approved docs/reports/mkvz-name-proposal-2026-12-09.csv "
            "('yes'; revision 0072)"
        ),
    )


MKVZ_RESOLVER: Final = RegistryResolver(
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
    mappings=[_mapping(d, n) for d in MKVZ_TABLE_OF_DATASET for n in BUSINESS_COLUMN_ORDER],
    profiled_datasets=EXECUTABLE_MKVZ_DATASETS,
    source=ResolutionSource.REAL_APPROVED,
)


def is_mkvz_report(dataset_id: str) -> bool:
    """True for an MKVZ dataset wired to its table."""
    return dataset_id in EXECUTABLE_MKVZ_DATASETS


def mkvz_field_set(dataset_id: str) -> FieldSet:
    """All 26 columns: the default layout first, every other one switchable."""
    order = (*DEFAULT_VISIBLE, *(n for n in BUSINESS_COLUMN_ORDER if n not in DEFAULT_VISIBLE))
    fs = build_field_set(
        resolver=MKVZ_RESOLVER, dataset_id=dataset_id,
        concept_ids=tuple(column_id(n) for n in order),
        identifier_ids=(column_id("vendor_code"), column_id("purchasing_organization_code")),
    )
    return replace(fs, fields=tuple(
        replace(f, default_visible=f.field in DEFAULT_VISIBLE, note=NOTES.get(f.field),
                basis_field=f.basis_field if f.field in AMOUNT_COLUMNS else None)
        for f in fs.fields
    ))
