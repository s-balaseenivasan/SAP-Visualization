"""The SAP VCUST customer list and its business fields."""
from dataclasses import replace

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)
from app.contract.fields import FieldSet, build_field_set
from app.datasets.vcust_package import DATASET_ID, SCHEMA, TABLE

REPORT_TABLE = f"{SCHEMA}.{TABLE}"
_COLUMN_ORDER = (
    "customer_account_number", "sales_organization_code", "distribution_channel_code",
    "division_code", "customer_search_name", "customer_search_city", "search_term",
    "customer_name", "street_address", "house_number", "postal_code", "city_name",
    "country_code", "region_code", "telephone_number", "central_order_block_code",
    "central_deletion_flag", "central_deletion_block_flag", "customer_name_line2",
    "sales_district_code", "price_group_code", "shipping_condition_code", "incoterms_code",
    "incoterms_location", "payment_terms_code", "customer_classification_code", "email_address",
)
_LABELS = {"customer_account_number": "Customer", "customer_name": "Name"}
_VISIBLE = (
    "customer_account_number", "customer_name", "city_name", "country_code",
    "sales_organization_code", "distribution_channel_code", "division_code",
)
_IDS = {name: cid for cid, name in enumerate(_COLUMN_ORDER, 8850)}
VCUST_RESOLVER = RegistryResolver(
    columns={
        cid: BusinessColumn(
            business_column_id=cid, canonical_name=name,
            display_label=_LABELS.get(name, name.replace("_", " ").capitalize()),
            data_type="boolean" if name.endswith("_flag") else "text",
        )
        for name, cid in _IDS.items()
    },
    mappings=[
        ColumnMapping(
            business_column_id=cid, dataset_id=DATASET_ID, physical_column=name,
            source_position=position, source_header=name, sap_field_name=None,
            status=MappingStatus.APPROVED, provenance="Verified VCUST customer list column catalogue",
        )
        for position, (name, cid) in enumerate(_IDS.items(), 2)
    ],
    profiled_datasets=frozenset({DATASET_ID}),
    source=ResolutionSource.REAL_APPROVED,
)


def is_vcust_report(dataset_id: str) -> bool:
    return dataset_id == DATASET_ID


def vcust_field_set(dataset_id: str) -> FieldSet:
    order = (*_VISIBLE, *(name for name in _IDS if name not in _VISIBLE))
    fields = build_field_set(
        resolver=VCUST_RESOLVER, dataset_id=dataset_id,
        concept_ids=tuple(_IDS[name] for name in order),
        identifier_ids=(_IDS["customer_account_number"],),
    )
    return replace(fields, fields=tuple(
        replace(field, default_visible=field.field in _VISIBLE) for field in fields.fields
    ))
