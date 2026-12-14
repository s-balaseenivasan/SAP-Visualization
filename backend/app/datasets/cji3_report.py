"""The CJI3 actual-cost report, scoped by the selected project's company."""
from dataclasses import replace

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)
from app.contract.fields import FISCAL_FILTER_COLUMNS, FieldSet, build_field_set
from app.datasets.cji3_sources import (
    CJI3_HEADER,
    EXECUTABLE_CJI3_DATASETS,
    TARGET_SCHEMA,
    TARGET_TABLE,
)
from app.datasets.controlling_report import label_of

REPORT_TABLE = f"{TARGET_SCHEMA}.{TARGET_TABLE}"
AMOUNT_COLUMN = "amount_controlling_area_currency"
CURRENCY_COLUMN = "controlling_area_currency_code"
DATE_COLUMN = "posting_date"
_BUSINESS = CJI3_HEADER[:CJI3_HEADER.index("source_transaction_currency_code")]
_IDS = {name: cid for cid, name in enumerate((*_BUSINESS, "selection_company_code"), 18_000)}
_LABELS = {
    "company_code": "Posting company code",
    "selection_company_code": "Project company code",
    "wbs_element_code": "WBS element",
    "order_number": "Order number",
}
_CURRENCY_BY_SUFFIX = {
    "controlling_area_currency": CURRENCY_COLUMN,
    "transaction_currency": "transaction_currency_code",
    "object_currency": "object_currency_code",
    "report_currency": "report_currency_code",
}
_VISIBLE = (
    "posting_date", "document_date", "fiscal_year", "company_code", "wbs_element_code",
    "cost_element_code", "cost_element_description", AMOUNT_COLUMN, CURRENCY_COLUMN,
    "controlling_document_number", "line_item_text", "plant_code",
)


def column_id(name: str) -> int:
    return _IDS[name]


def _concept(name: str, cid: int) -> BusinessColumn:
    data_type = "text"
    currency = None
    unit = None
    if name.endswith("_date"):
        data_type = "date"
    elif name in ("fiscal_year", "fiscal_period"):
        data_type = "integer"
    elif name in ("total_quantity", "posted_total_quantity"):
        unit = "posted_unit_of_measure" if name == "posted_total_quantity" else "unit_of_measure"
    elif "amount_" in name or name.startswith(("price_variance_", "fixed_price_variance_")):
        currency = next((code for suffix, code in _CURRENCY_BY_SUFFIX.items() if name.endswith(suffix)), None)
    return BusinessColumn(
        business_column_id=cid, canonical_name=name, display_label=_LABELS.get(name, label_of(name)),
        data_type=data_type, currency_basis_column=currency, quantity_basis_column=unit,
    )


CJI3_RESOLVER = RegistryResolver(
    columns={cid: _concept(name, cid) for name, cid in _IDS.items()},
    mappings=[
        ColumnMapping(
            business_column_id=cid, dataset_id=dataset_id, physical_column=name,
            source_position=CJI3_HEADER.index(name) + 1, source_header=name,
            sap_field_name=None, status=MappingStatus.APPROVED,
            provenance="Cleared CJI3 package and owner-approved controlling field names",
        )
        for dataset_id in sorted(EXECUTABLE_CJI3_DATASETS)
        for name, cid in _IDS.items()
    ],
    profiled_datasets=EXECUTABLE_CJI3_DATASETS,
    source=ResolutionSource.REAL_APPROVED,
)


def is_cji3_report(dataset_id: str) -> bool:
    return dataset_id in EXECUTABLE_CJI3_DATASETS


def cji3_field_set(dataset_id: str) -> FieldSet:
    order = (*_VISIBLE, *(name for name in _IDS if name not in _VISIBLE))
    fields = build_field_set(
        resolver=CJI3_RESOLVER, dataset_id=dataset_id,
        concept_ids=tuple(_IDS[name] for name in order),
        unfilterable=FISCAL_FILTER_COLUMNS - {"fiscal_year"},
    )
    return replace(fields, fields=tuple(
        replace(field, default_visible=field.field in _VISIBLE) for field in fields.fields
    ))
