"""Report projections for the archived datasets with new selection screens."""

from dataclasses import dataclass, field, replace
from typing import Final

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)
from app.contract.fields import FieldSet, build_field_set


@dataclass(frozen=True)
class Report:
    t_code: str
    title: str
    table: str
    companies: tuple[tuple[str, str], ...]
    fields: tuple[str, ...]
    column_base: int
    module: str = "Materials Management"
    physical_names: dict[str, str] = field(default_factory=dict)
    amount_column: str | None = None
    currency_column: str | None = None
    quantity_column: str | None = None
    unit_column: str | None = None
    order_column: str | None = None

    def column_id(self, name: str) -> int:
        if name in self.fields:
            return self.column_base + self.fields.index(name)
        return _EXTRA_IDS[self.t_code][name]

    @property
    def column_names(self) -> tuple[str, ...]:
        return (*self.fields, *_EXTRA_IDS.get(self.t_code, {}))

    def physical(self, name: str) -> str:
        return self.physical_names.get(name, name)


REPORTS = (
    Report(
        "KE5Z", "Profit Center Line Items", "profit_center_accounting.ke5z",
        (("KE5Z_1885", "1885"), ("KE5Z_6400", "6400")),
        ("posting_date", "document_date", "fiscal_year", "fiscal_period", "company_code",
         "gl_account_code", "account_short_text", "profit_center_code", "cost_center",
         "profit_center_document_number", "line_item_number", "material_code", "plant_code",
         "amount_company_currency", "company_currency_code", "line_item_text"), 19000,
        module="Controlling", physical_names={"cost_center": "cost_center_code"},
        amount_column="amount_company_currency", currency_column="company_currency_code",
        order_column="posting_date",
    ),
    Report(
        "ZMM67", "Serial Number Material Movements", "custom_reports.zmm67", (("ZMM67_6400", "6400"),),
        ("posting_date", "plant_code", "material_code", "serial_number", "delivery_note_number",
         "purchasing_document_number", "material_document_number", "movement_type_code",
         "storage_location_code", "movement_quantity", "base_unit_of_measure"), 19100,
        physical_names={"material_code": "material_number", "purchasing_document_number": "purchase_order_number"},
        quantity_column="movement_quantity", unit_column="base_unit_of_measure",
    ),
    Report(
        "ZMM173", "Plant and Purchasing Organization Assignments", "custom_reports.zmm173",
        (("ZMM173_1885", "1885"), ("ZMM173_6400", "6400")),
        ("plant_code", "plant_name", "purchasing_organization_code", "purchasing_organization_name",
         "company_code", "company_name", "sales_organization_code", "sales_organization_name"), 19200,
    ),
    Report(
        "ME80FN", "Purchasing Document Analysis", "materials_management.me80fn_report", (("ME80FN_6400", "6400"),),
        ("purchasing_document_number", "purchasing_document_item_number", "document_date",
         "document_status_code", "vendor_code", "material_code", "item_short_text", "plant_code",
         "order_quantity", "net_order_value", "currency_code"), 19300,
        amount_column="net_order_value", currency_column="currency_code",
    ),
    Report(
        "ZFI111", "Billing and Sales Tax Register", "custom_reports.zfi111", (("ZFI111_6400", "6400"),),
        ("invoice_number", "invoice_item_number", "invoice_date", "sold_to_customer_code", "sold_to_customer_name",
         "material_code", "plant_code", "amount_local_currency", "local_currency_code"), 19400,
        module="Financial Accounting", physical_names={"material_code": "material_number"},
        amount_column="amount_local_currency", currency_column="local_currency_code",
    ),
    Report(
        "ZLO04", "Purchasing Info Records for Organizations 9004 and 9009", "custom_reports.zlo04",
        (("ZLO04_9004_9009", "MULTI"),),
        ("purchasing_info_record_number", "vendor_code", "vendor_name", "material_code", "material_description",
         "plant_code", "purchasing_organization_code", "gross_price_amount", "condition_currency_code",
         "valid_from_date", "valid_to_date"), 19500,
        physical_names={"vendor_code": "vendor_account_number", "material_code": "material_number"},
    ),
    Report(
        "ZMM198", "Storage Locations and MRP Areas", "custom_reports.zmm198", (("ZMM198_6400", "6400"),),
        ("storage_location_code", "storage_location_name", "plant_code", "plant_description",
         "mrp_area_code", "mrp_area_description", "freeze_book_inventory_flag"), 19600,
    ),
    Report(
        "ZQM36", "Production Order Traceability", "custom_reports.zqm36",
        (("ZQM36_6400", "6400"),),
        ("top_order_number", "tree_sequence_id", "tree_line_number", "hierarchy_level",
         "level_display", "component_material_number", "component_material_description",
         "final_material_number", "final_serial_number", "component_serial_number", "batch_number",
         "component_status", "issued_quantity", "issued_base_unit_code", "goods_issue_date",
         "goods_receipt_date", "shipping_date", "traceability_type", "vendor_name", "vendor_number",
         "structure_element_code", "structure_element_description", "functional_location",
         "stock_plant_code", "stock_storage_location_code", "goods_issue_movement_type_code",
         "issuing_plant_code", "issuing_plant_name", "sales_order_number", "sales_order_item_number",
         "windfarm_code", "windfarm_name", "receiving_plant_code", "receiving_plant_name",
         "receiving_order_number", "purchasing_document_number", "purchasing_document_item_number",
         "receiving_base_unit_code", "remarks", "line_plant_company_codes", "top_order_company_code"),
        19700, module="Quality Management", order_column="top_order_number",
    ),
)
REPORT_OF = {dataset: report for report in REPORTS for dataset, _ in report.companies}

#: Fixed serial-number format filter keys for ZMM67 (never raw user regex).
ZMM67_SERIAL_FORMAT_FIELD: Final = "serial_number_format"
ZMM67_SERIAL_FORMAT_CONDITIONS: Final[
    dict[str, tuple[tuple[tuple[str, str, str], ...], ...]]
] = {
    "nine_digit_only": ((("serial_number", "~", "^[0-9]{9}$"),),),
}

# Business columns of the cleared report tables, in addition to the default
# layouts above. Keep internal import and repair metadata out of the report.
_EXTRA_GROUPS = {
    "KE5Z": (
        ("text", """
         order_number source_reference_document_number base_unit_of_measure
         document_reversed_flag functional_area_code created_by_user
         reference_business_activity reference_organizational_unit reference_transaction_type
         movement_type_code trading_partner_company_id reference_document_category
         profit_center_document_category business_activity activity_type controlling_area
         profit_center_currency_code debit_credit_indicator document_type profit_center_document_type
         elimination_profit_center key_figure_category ledger_code logical_system_code object_class
         partner_functional_area partner_profit_center purchasing_document_number
         results_analysis_version sender_company_code entry_time vendor_code
         billing_reference_sales_document sales_document_number wbs_element customer_code
         asset_number asset_transaction_type automatic_posting_indicator billing_type business_area_code
         business_process_number cost_object_number transaction_currency_code depreciation_area
         distribution_channel_code division_code is_reversal_document_flag movement_transaction_type
         valuation_area_code valuation_type_code representative_material_code routing_number
         sales_group_code sales_office_code sales_order_number sales_organization_code
         statistical_key_figure asset_subnumber real_estate_object_key real_estate_object_type_name
         receiver_object_type record_type_code operating_concern_code origin_group_code
         origin_object_type plan_version
        """),
        ("date", "entry_date value_date"),
        ("integer", """
         reference_document_line_number reference_fiscal_year purchasing_document_item
         billing_reference_sales_document_item sales_order_item sd_document_item
        """),
        ("numeric", "amount_profit_center_currency amount_transaction_currency"),
        ("quantity", "quantity"),
    ),
    "ZMM67": (
        ("text", """
         company_code material_description wbs_element_code production_order_number entry_time
         transfer_requirement_number partner_profit_center_code purchase_order_item_number
         vendor_account_number wm_relevant_flag warehouse_number storage_type_code storage_bin_code
         wm_movement_type_code entered_by_user stock_type_code special_stock_indicator vendor_name
         item_wbs_element_code debit_credit_indicator sales_order_number sales_order_item_number
         reference_document_number cancelled_material_document sap_transaction_code
         structural_element_code supplying_plant_code order_type_code
        """),
        ("date", "entry_date"),
        ("integer", "material_document_item reference_document_item cancelled_material_doc_item"),
    ),
    "ZMM173": (("text", """
        is_standard_purchasing_org street_address postal_code city_name region_name country_code
        plant_vendor_account_number plant_customer_account_number factory_calendar_code valuation_grouping_code
    """),),
    "ME80FN": (("text", "company_code"),),
    "ZFI111": (
        ("text", """
         billing_company_code sales_organization_code distribution_channel_code distribution_channel_group
         sales_order_number sales_order_item_number delivery_note_number ship_to_plant_code
         delivery_created_by_user material_description assignment_number nacelle_identifier billing_month_year
         accounting_document_number ship_to_customer_code ship_to_customer_name vat_registration_number
         tax_number_2 ship_to_gst_number sold_to_gst_number windturbine_model_code project_definition_code
         wbs_element_code regional_office_name regional_office_state unit_of_measure document_currency_code
         revenue_gl_account vat_tax_code cst_tax_code service_tax_code education_cess_tax_code
         higher_education_cess_tax_code swachh_bharat_tax_code krishi_kalyan_tax_code tcs_tax_code
         sgst_tax_code cgst_tax_code igst_tax_code ship_to_region_code ship_to_region_name
         regional_office_region_code billing_type_code billing_type_description original_invoice_number
         hsn_sac_code cancelled_indicator_flag created_by_user cancelled_invoice_number cancelled_accounting_doc_number
        """),
        ("date", "invoice_period_from_date invoice_period_to_date guarantee_start_date"),
        ("integer", "fiscal_year"),
        ("numeric", """
         amount_document_currency basic_revenue_amount vat_amount cst_amount service_tax_amount
         education_cess_st_amount higher_education_cess_amount swachh_bharat_cess_amount
         krishi_kalyan_cess_amount tcs_amount sgst_amount cgst_amount igst_amount ugst_amount
         total_gst_amount total_tax_amount gross_revenue_amount
        """),
        ("quantity", """
         billed_quantity vat_rate_pct cst_rate_pct service_tax_rate_pct education_cess_rate_pct
         higher_education_cess_rate_pct swachh_bharat_rate_pct krishi_kalyan_rate_pct
         tcs_rate_pct sgst_rate_pct cgst_rate_pct igst_rate_pct ugst_rate_pct total_gst_rate_pct
        """),
    ),
    "ZLO04": (
        ("text", """
         vendor_material_number purchasing_group_code order_unit_of_measure condition_unit_of_measure
         complete_info_rec_deleted_flag rounding_profile_code material_group_code material_group_description
         incoterms_location incoterms_code tax_code info_record_category_code pricing_date_control_code
         condition_record_number vendor_material_group purch_org_data_deleted_flag quotation_number
         buyer_description unlimited_overdelivery_flag variable_order_unit_code base_unit_of_measure
         conversion_unit_of_measure country_of_origin_code region_code region_name
         supplier_awarding_id_text industry_standard_description condition_type_code
        """),
        ("date", "created_on_date quotation_valid_from_date pir_last_changed_date"),
        ("integer", "planned_delivery_days condition_pricing_unit"),
        ("quantity", "minimum_order_quantity standard_order_quantity overdelivery_tolerance_pct conversion_quantity"),
    ),
    "ZMM198": (("text", """
        company_code street_address postal_code city_name country_code region_name telephone_number
        mrp_indicator_code mrp_indicator_description planning_scope_code planning_scope_description language_code
    """),),
}
_EXTRA_TYPES = {
    t_code: {name: data_type for data_type, names in groups for name in names.split()}
    for t_code, groups in _EXTRA_GROUPS.items()
}
# Separate ID ranges retain the original concept IDs and avoid collisions when
# a report has more than 100 business columns.
_EXTRA_IDS = {
    report.t_code: {
        name: 36000 + 200 * index + ordinal
        for ordinal, name in enumerate(_EXTRA_TYPES.get(report.t_code, {}))
    }
    for index, report in enumerate(REPORTS)
}
_CURRENCY_BASIS = {
    ("KE5Z", "amount_profit_center_currency"): "profit_center_currency_code",
    ("KE5Z", "amount_transaction_currency"): "transaction_currency_code",
    ("ZFI111", "amount_document_currency"): "document_currency_code",
}
_QUANTITY_BASIS = {
    ("KE5Z", "quantity"): "base_unit_of_measure",
    ("ZFI111", "billed_quantity"): "unit_of_measure",
    ("ZLO04", "minimum_order_quantity"): "order_unit_of_measure",
    ("ZLO04", "standard_order_quantity"): "order_unit_of_measure",
    ("ZLO04", "conversion_quantity"): "conversion_unit_of_measure",
}
_INTEGER = {"fiscal_year", "fiscal_period", "line_item_number", "invoice_item_number",
            "tree_sequence_id", "tree_line_number", "hierarchy_level"}
_QUANTITIES = {"order_quantity", "gross_price_amount", "issued_quantity"}
_LABELS = {
    "gl_account_code": "G/L account", "vendor_code": "Supplier code",
    "document_status_code": "Document status", "mrp_area_code": "MRP area code",
    "mrp_area_description": "MRP area description",
}


def _concept(report: Report, name: str) -> BusinessColumn:
    currency = (
        report.currency_column if name == report.amount_column
        else _CURRENCY_BASIS.get((report.t_code, name))
    )
    unit = (
        report.unit_column if name == report.quantity_column
        else _QUANTITY_BASIS.get((report.t_code, name))
    )
    extra_type = _EXTRA_TYPES.get(report.t_code, {}).get(name)
    if extra_type is not None:
        data_type = extra_type
    elif name.endswith("_date"):
        data_type = "date"
    elif name in _INTEGER:
        data_type = "integer"
    elif name in _QUANTITIES:
        data_type = "quantity"
    elif currency or unit:
        data_type = "numeric"
    elif name.endswith("_flag"):
        data_type = "boolean"
    else:
        data_type = "text"
    return BusinessColumn(
        business_column_id=report.column_id(name), canonical_name=name,
        display_label=_LABELS.get(name, name.replace("_", " ").capitalize()), data_type=data_type,
        currency_basis_column=currency, quantity_basis_column=unit,
    )


RESOLVER = RegistryResolver(
    columns={r.column_id(name): _concept(r, name) for r in REPORTS for name in r.column_names},
    mappings=[
        ColumnMapping(
            business_column_id=report.column_id(name), dataset_id=dataset,
            physical_column=report.physical(name), source_position=position, source_header=name,
            sap_field_name=None, status=MappingStatus.APPROVED, provenance="Verified archive report layout",
        )
        for dataset, report in REPORT_OF.items()
        for position, name in enumerate(report.column_names, 1)
    ],
    profiled_datasets=frozenset(REPORT_OF), source=ResolutionSource.REAL_APPROVED,
)


def field_set(dataset_id: str) -> FieldSet:
    report = REPORT_OF[dataset_id]
    unfilterable = {
        "KE5Z_1885": frozenset({"fiscal_period"}),
        "ZFI111_6400": frozenset({"fiscal_year"}),
    }
    resolved = build_field_set(
        resolver=RESOLVER, dataset_id=dataset_id,
        concept_ids=tuple(report.column_id(name) for name in report.column_names),
        unfilterable=unfilterable.get(dataset_id, frozenset()),
    )
    return replace(
        resolved,
        fields=tuple(
            descriptor if descriptor.field in report.fields else replace(descriptor, default_visible=False)
            for descriptor in resolved.fields
        ),
    )
