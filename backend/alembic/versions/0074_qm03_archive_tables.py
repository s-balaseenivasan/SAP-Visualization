"""Create the typed QM03 tables from the verified GEP package.

Revision ID: 0074
Revises: 0073

The notification list is the QM03 report. Related and trace records share its
version and import claim. Downgrade refuses while any imported rows exist.
"""
from alembic import op

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None

# Frozen snapshot of Data/QM03/schema/qm03_schema.sql and the NCR census.
_COLUMNS = {
    "qm03": """
    package_row_id bigint not null,
    notification_number varchar(20) not null,
    source_dataset varchar(20) not null,
    notification_type varchar(10),
    production_type varchar(40),
    notification_version varchar(40),
    workflow_flag_text varchar(30),
    system_status varchar(80),
    notification_priority_type varchar(10),
    created_by_user varchar(40),
    created_on_date date,
    created_at_time time,
    notification_date date,
    notification_time time,
    changed_by_user varchar(40),
    changed_on_date date,
    changed_at_time time,
    author_username varchar(40),
    required_start_date date,
    required_start_time time,
    required_end_time time,
    completion_date date,
    completion_time time,
    reference_date date,
    reference_time time,
    sap_smoss_creation_time time,
    material_number varchar(40),
    material_description text,
    material_group varchar(30),
    machine_model varchar(60),
    affected_quantity numeric(18,3),
    external_quantity numeric(18,3),
    reference_quantity numeric(18,3),
    complaint_quantity numeric(18,3),
    returned_quantity numeric(18,3),
    unit_of_measure varchar(15),
    serial_number varchar(60),
    general_component_level1_code varchar(20),
    general_component_level1_desc text,
    general_component_level2_code varchar(20),
    general_component_level2_desc text,
    final_product_code varchar(40),
    final_product_desc text,
    severity_code varchar(10),
    severity_description text,
    subtype_code varchar(20),
    subtype_description text,
    vendor_account_number varchar(30),
    vendor_name text,
    esn_code varchar(30),
    catalog_profile varchar(20),
    origin_catalog_profile varchar(10),
    primary_language_key varchar(5),
    notification_origin_code varchar(10),
    catalog_type_coding varchar(10),
    step_process_group varchar(30),
    step_process_code varchar(30),
    step_process_description text,
    plant_code varchar(20),
    plant_name text,
    supplying_plant_code varchar(20),
    material_storage_location varchar(20),
    material_warehouse_name text,
    detected_by_role text,
    shift_team_code varchar(40),
    project_definition_code varchar(40),
    windfarm_description text,
    functional_location_code varchar(60),
    functional_location_desc text,
    finished_product_order varchar(30),
    object_number varchar(40),
    notification_handle varchar(60),
    time_zone_code varchar(20),
    has_defect_flag boolean,
    has_task_flag boolean,
    production_nc_flag boolean,
    internal_nc_flag boolean,
    other_costs_simplified_flag boolean,
    has_attached_data_flag boolean,
    has_cost_flag boolean,
    defect_count_header integer,
    defect_total_header integer,
    action_word_label text,
    action_code_group varchar(30),
    action_problem_code varchar(30),
    action_problem_text text,
    action_count_header integer,
    action_total_header integer,
    nc_responsible_text text,
    g4_notification_number varchar(30),
    eight_d_number varchar(30),
    eight_d_proposal_number varchar(30),
    eight_d_proposal_text text,
    purchasing_item_number varchar(20),
    nonconformity_rate_code varchar(20),
    nonconformity_rate_desc text,
    workflow_category_code varchar(20),
    urgency_code varchar(20),
    technical_assessment_code varchar(20),
    industrial_assessment_code varchar(20),
    final_assessment_code varchar(20),
    final_assessment_text text,
    final_decision_code varchar(20),
    final_decision_text text,
    decision_by_user varchar(40),
    decision_date date,
    decision_comments text,
    cost_order_number varchar(30),
    cost_order_description text,
    cost_type_level1_code varchar(20),
    cost_type_level2_code varchar(20),
    cost_type_description text,
    defect_cost_amount numeric(18,2),
    defect_cost_currency varchar(10),
    repairing_hours numeric(18,3),
    nocash_cost_amount numeric(18,2),
    nocash_cost_currency varchar(10),
    planned_cost_amount numeric(18,2),
    planned_cost_currency varchar(10),
    actual_cost_amount numeric(18,2),
    invoiced_to_text text,
    cost_comments text,
    defect_summary_text text,
    containment_summary_text text,
    fault_item1_long_text text,
    activities_summary_text text,
    department_responsible_text text,
    gep_screen_read_flag text,
    open_points_note text,
    package_created_at timestamptz not null
""",
    "qm03_defect": """
    package_row_id bigint not null,
    notification_number varchar(20) not null,
    source_dataset varchar(20) not null,
    defect_row_number integer not null,
    defect_item_number varchar(20),
    code_group_code varchar(30),
    defect_code varchar(30),
    defect_description text,
    secondary_code_group_code varchar(30),
    object_part_code varchar(30),
    object_part_text text,
    defect_valuation text,
    defect_count integer,
    assembly_material varchar(40),
    assembly_quantity numeric(18,3),
    unit_of_measure varchar(15),
    has_long_text_flag boolean,
    long_text_summary text,
    created_by_user varchar(40),
    created_on_date date,
    changed_by_user varchar(40),
    changed_on_date date,
    package_created_at timestamptz not null
""",
    "qm03_action_task": """
    package_row_id bigint not null,
    notification_number varchar(20) not null,
    source_dataset varchar(20) not null,
    action_row_number integer not null,
    task_item_number varchar(20),
    task_code_group varchar(30),
    task_code varchar(30),
    task_code_text text,
    task_text text,
    task_status_code varchar(20),
    partner_function_code varchar(20),
    task_processor_text text,
    responsible_partner varchar(40),
    responsible_list_name text,
    planned_start_date date,
    planned_finish_date date,
    actual_completion_date date,
    completed_by_user varchar(40),
    created_by_user varchar(40),
    created_on_date date,
    changed_by_user varchar(40),
    changed_on_date date,
    package_created_at timestamptz not null
""",
    "qm03_partner": """
    package_row_id bigint not null,
    notification_number varchar(20) not null,
    source_dataset varchar(20) not null,
    partner_row_number integer not null,
    partner_function_code varchar(20),
    partner_function_name text,
    partner_identifier varchar(60),
    partner_full_name text,
    partner_counter integer,
    package_created_at timestamptz not null
""",
    "qm03_long_text": """
    package_row_id bigint not null,
    notification_number varchar(20) not null,
    long_text_seq integer not null,
    text_subject varchar(80),
    long_text_content text,
    package_created_at timestamptz not null
""",
    "qm03_cost_order": """
    package_row_id bigint not null,
    cost_order_number varchar(30) not null,
    order_type_code varchar(10),
    order_description text,
    company_code varchar(10),
    plant_code varchar(10),
    planned_cost_amount numeric(18,2),
    actual_cost_amount numeric(18,2),
    currency_code varchar(10),
    created_by_user varchar(40),
    created_on_date date,
    package_created_at timestamptz not null
""",
    "qm03_workflow_log": """
    package_row_id bigint not null,
    notification_number varchar(20) not null,
    workflow_section varchar(30) not null,
    workflow_row_number integer not null,
    task_assigned_text text,
    destination_function text,
    petitioner_name text,
    assigned_responsible_name text,
    workflow_start_date date,
    workflow_end_date date,
    created_by_user varchar(40),
    created_on_date date,
    created_at_time time,
    changed_by_user varchar(40),
    changed_on_date date,
    changed_at_time time,
    package_created_at timestamptz not null
""",
    "qm03_attachment": """
    package_row_id bigint not null,
    notification_number varchar(20) not null,
    source_dataset varchar(20) not null,
    entry_number integer not null,
    attachment_kind varchar(80),
    attachment_title text,
    created_by_name text,
    created_on_date date,
    source_system_code varchar(40),
    download_status varchar(30) not null,
    attachment_file_name text,
    relative_file_path text,
    file_size_bytes bigint,
    file_sha256 char(64),
    unavailable_reason text,
    package_created_at timestamptz not null
""",
    "qm03_sg145_po_trace": """
    package_row_id bigint not null,
    trace_row_seq integer not null,
    source_file varchar(60) not null,
    source_row_number integer not null,
    root_production_order varchar(30),
    bom_level_number integer,
    material_number varchar(40),
    material_description text,
    serial_number varchar(60),
    batch_number varchar(40),
    receiving_plant_code varchar(20),
    receiving_plant_name text,
    receiving_production_order varchar(30),
    receiving_material_document varchar(30),
    receiving_material_doc_item integer,
    wbs_element_code varchar(40),
    wbs_description text,
    material_doc_quantity numeric(18,3),
    material_doc_unit varchar(15),
    consumed_posting_date date,
    supplying_plant_code varchar(20),
    supplying_plant_name text,
    supplying_production_order varchar(30),
    supplying_material_document varchar(30),
    supplying_material_doc_item integer,
    equipment_number varchar(30),
    purchase_order_number varchar(30),
    purchase_order_item integer,
    vendor_account_number varchar(30),
    vendor_name text,
    purchase_order_quantity numeric(18,3),
    purchase_order_unit varchar(15),
    purchasing_document_date date,
    material_doc_storage_loc varchar(20),
    trace_status_text text,
    trace_type_text text,
    movement_type_code varchar(10),
    procurement_type_code varchar(10),
    installed_base_number varchar(30),
    country_of_origin_code varchar(10),
    commodity_code varchar(30),
    component_deleted_flag boolean,
    operation_assignment_code varchar(20),
    superior_ibase_number varchar(30),
    order_type_code varchar(10),
    material_doc_item_ref integer,
    selection_marker varchar(10),
    selected_root_order varchar(30),
    tree_node_expanded_flag boolean,
    is_summary_row_flag boolean not null,
    package_created_at timestamptz not null
""",
    "qm03_attachment_census": """
    notification_number varchar(20) not null,
    reported_file_count integer not null,
    source_result_text text not null
""",
}

_NOTIFICATION_CHILDREN = (
    "qm03_defect", "qm03_action_task", "qm03_partner", "qm03_long_text",
    "qm03_workflow_log", "qm03_attachment", "qm03_attachment_census",
)
_SPINE = """
    fact_id bigserial PRIMARY KEY,
    t_code varchar(20) NOT NULL CHECK (t_code = 'QM03'),
    source_system varchar(20) NOT NULL,
    dataset_version_id varchar(64) NOT NULL,
    import_run_id varchar(64) NOT NULL,
    source_file_id varchar(128) NOT NULL,
    mapping_version varchar(64) NOT NULL,
    source_record_number bigint NOT NULL CHECK (source_record_number > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (dataset_version_id, source_record_number)
"""


def upgrade() -> None:
    for name, columns in _COLUMNS.items():
        table = f"quality_management.{name}"
        op.execute(f"CREATE TABLE {table} ({_SPINE}, {columns})")  # noqa: S608
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {name}_insert ON {table} FOR INSERT WITH CHECK (true)")
        op.execute(
            f"CREATE POLICY {name}_published ON {table} FOR SELECT USING (dataset_version_id IN ("  # noqa: S608
            "SELECT dataset_version_id FROM sap_config.dataset_version WHERE state = 'PUBLISHED'))"
        )
        op.execute(f"GRANT SELECT ON {table} TO sap_app, sap_reporting")
        op.execute(f"GRANT SELECT, INSERT ON {table} TO sap_worker")
        op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {table}_fact_id_seq TO sap_worker")
        op.execute(
            f"CREATE TRIGGER trg_fence_{name} BEFORE INSERT OR UPDATE ON {table} FOR EACH ROW "
            "EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')"
        )

    op.execute("""
        ALTER TABLE quality_management.qm03
            ADD COLUMN company_code varchar(4) NOT NULL CHECK (company_code = '6400'),
            ADD CONSTRAINT qm03_version_nc UNIQUE (dataset_version_id, notification_number),
            ADD CONSTRAINT qm03_verified_source CHECK (source_dataset IN ('DR509', 'NCR_DETAILS'))
    """)
    for name in _NOTIFICATION_CHILDREN:
        op.execute(
            f"ALTER TABLE quality_management.{name} ADD FOREIGN KEY "
            "(dataset_version_id, notification_number) "
            "REFERENCES quality_management.qm03 (dataset_version_id, notification_number)"
        )
        op.execute(
            f"CREATE INDEX {name}_nc ON quality_management.{name} "
            "(dataset_version_id, notification_number)"
        )
    op.execute("""
        ALTER TABLE quality_management.qm03_cost_order
            ADD UNIQUE (dataset_version_id, cost_order_number)
    """)
    op.execute("""
        CREATE INDEX qm03_sg145_trace_root ON quality_management.qm03_sg145_po_trace
            (dataset_version_id, root_production_order)
    """)
    op.execute("""
        COMMENT ON TABLE quality_management.qm03 IS
        'SAP GEP QM03 notification archive scoped to company 6400. The source carries plant codes but no notification company column.'
    """)
    op.execute("""
        COMMENT ON COLUMN quality_management.qm03.company_code IS
        'Extraction scope. The notification package does not carry a company code field.'
    """)


def downgrade() -> None:
    conn = op.get_bind()
    for name in _COLUMNS:
        if conn.exec_driver_sql(f"SELECT EXISTS (SELECT 1 FROM quality_management.{name})").scalar_one():  # noqa: S608
            raise RuntimeError(f"QM03 archive table {name} contains imported records")
    for name in reversed(_COLUMNS):
        op.execute(f"DROP TABLE quality_management.{name}")
