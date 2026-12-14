"""NC number lookup across the delivered SAP GEP notifications."""
from dataclasses import replace

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)
from app.contract.fields import FieldSet, build_field_set
from app.datasets.qm03_columns import NOTIFICATION_COLUMNS
from app.datasets.qm03_package import DATASET_ID, SCHEMA, TABLE

REPORT_TABLE = f"{SCHEMA}.{TABLE}"
NC_NUMBER_ID = 8700
AMOUNT_COLUMN = "defect_cost_amount"
CURRENCY_COLUMN = "defect_cost_currency"
_VISIBLE = (
    "notification_number", "notification_type", "notification_date", "system_status",
    "plant_code", "material_number", "material_description", "defect_summary_text",
)
_COST_CURRENCIES = {
    AMOUNT_COLUMN: CURRENCY_COLUMN,
    "planned_cost_amount": "planned_cost_currency",
    "nocash_cost_amount": "nocash_cost_currency",
}
_COLUMNS = {
    column_id: BusinessColumn(
        business_column_id=column_id,
        canonical_name=name,
        display_label="NC Number" if name == "notification_number" else name.replace("_", " ").capitalize(),
        data_type=data_type,
        currency_basis_column=_COST_CURRENCIES.get(name),
    )
    for column_id, (name, data_type) in enumerate(NOTIFICATION_COLUMNS, NC_NUMBER_ID)
}
_IDS = {column.canonical_name: cid for cid, column in _COLUMNS.items()}
QM03_RESOLVER = RegistryResolver(
    columns=_COLUMNS,
    mappings=[
        ColumnMapping(
            business_column_id=cid, dataset_id=DATASET_ID,
            physical_column=column.canonical_name, source_position=position,
            source_header=column.canonical_name, sap_field_name=None,
            status=MappingStatus.APPROVED,
            provenance="Verified SAP GEP QM03 package column catalogue",
        )
        for position, (cid, column) in enumerate(_COLUMNS.items(), 2)
    ],
    profiled_datasets=frozenset({DATASET_ID}),
    source=ResolutionSource.REAL_APPROVED,
)


def is_qm03_report(dataset_id: str) -> bool:
    return dataset_id == DATASET_ID


def qm03_field_set(dataset_id: str) -> FieldSet:
    order = (*_VISIBLE, *(name for name in _IDS if name not in _VISIBLE))
    fields = build_field_set(
        resolver=QM03_RESOLVER, dataset_id=dataset_id,
        concept_ids=tuple(_IDS[name] for name in order),
        identifier_ids=(NC_NUMBER_ID,),
    )
    return replace(fields, fields=tuple(
        replace(
            field, default_visible=field.field in _VISIBLE,
            display_type=(
                "decimal" if field.display_type == "amount" and field.basis_field is None
                else field.display_type
            ),
        )
        for field in fields.fields
    ))
