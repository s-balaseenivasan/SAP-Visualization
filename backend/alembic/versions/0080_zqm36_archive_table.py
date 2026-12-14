"""Create the dedicated ZQM36 production traceability archive."""

from alembic import op

revision = "0080"
down_revision = "0079"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE custom_reports.zqm36 (
            fact_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            source_system varchar(20) NOT NULL,
            dataset_version_id varchar(64) NOT NULL,
            import_run_id varchar(64) NOT NULL,
            source_file_id varchar(128) NOT NULL,
            mapping_version varchar(64) NOT NULL,
            source_record_number bigint NOT NULL CHECK (source_record_number > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            tree_sequence_id integer NOT NULL CHECK (tree_sequence_id > 0),
            tree_line_number integer NOT NULL CHECK (tree_line_number > 0),
            hierarchy_level integer NOT NULL CHECK (hierarchy_level > 0),
            top_order_number varchar(16),
            level_display varchar(24) NOT NULL,
            component_material_number varchar(32),
            final_serial_number varchar(32),
            vendor_name varchar(64),
            component_material_description varchar(64),
            structure_element_code varchar(16),
            structure_element_description varchar(64),
            component_serial_number varchar(32),
            batch_number varchar(16),
            component_status varchar(32),
            functional_location varchar(64),
            stock_plant_code varchar(16),
            stock_storage_location_code varchar(16),
            goods_issue_movement_type_code varchar(8),
            issuing_plant_code varchar(16),
            issuing_plant_name varchar(64),
            sales_order_number varchar(16),
            sales_order_item_number varchar(8),
            windfarm_code varchar(16),
            windfarm_name varchar(64),
            issued_quantity numeric(15,3),
            issued_base_unit_code varchar(8),
            goods_issue_date date,
            receiving_plant_code varchar(16),
            receiving_plant_name varchar(64),
            receiving_order_number varchar(16),
            purchasing_document_number varchar(16),
            purchasing_document_item_number varchar(8),
            vendor_number varchar(16),
            receiving_base_unit_code varchar(8),
            goods_receipt_date date,
            shipping_date date,
            traceability_type varchar(32),
            remarks varchar(128),
            final_material_number varchar(32),
            line_plant_company_codes varchar(32),
            top_order_company_code varchar(32),
            extraction_system varchar(16) NOT NULL,
            t_code varchar(16) NOT NULL CHECK (t_code = 'ZQM36'),
            company_code varchar(8) NOT NULL CHECK (company_code = '6400'),
            original_dataset_id varchar(64) NOT NULL,
            extraction_run_id varchar(64) NOT NULL,
            original_source_file varchar(128) NOT NULL,
            original_source_row_number integer NOT NULL CHECK (original_source_row_number > 0),
            data_quality_notes varchar(512),
            package_created_at timestamptz NOT NULL,
            UNIQUE (dataset_version_id, source_record_number),
            UNIQUE (dataset_version_id, tree_sequence_id, tree_line_number)
        )
    """)
    op.execute("ALTER TABLE custom_reports.zqm36 ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE custom_reports.zqm36 FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY zqm36_insert ON custom_reports.zqm36 FOR INSERT TO sap_worker WITH CHECK (true)")
    op.execute("""
        CREATE POLICY zqm36_published ON custom_reports.zqm36 FOR SELECT USING (
            dataset_version_id IN (SELECT dataset_version_id FROM sap_config.dataset_version WHERE state='PUBLISHED')
        )
    """)
    op.execute("GRANT SELECT ON custom_reports.zqm36 TO sap_app, sap_reporting")
    op.execute("GRANT SELECT, INSERT ON custom_reports.zqm36 TO sap_worker")
    op.execute("GRANT SELECT, USAGE ON SEQUENCE custom_reports.zqm36_fact_id_seq TO sap_worker")
    op.execute("""
        CREATE TRIGGER trg_fence_zqm36 BEFORE INSERT OR UPDATE ON custom_reports.zqm36
        FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')
    """)
    op.execute("CREATE INDEX zqm36_top_order ON custom_reports.zqm36 (dataset_version_id, top_order_number)")
    op.execute("""
        CREATE INDEX zqm36_final_serial ON custom_reports.zqm36
        (dataset_version_id, final_serial_number, final_material_number)
    """)
    op.execute("""
        COMMENT ON COLUMN custom_reports.zqm36.company_code IS
        'Extraction company scope. Top order company and plant-derived company codes are preserved separately.'
    """)


def downgrade() -> None:
    if op.get_bind().exec_driver_sql("SELECT EXISTS (SELECT 1 FROM custom_reports.zqm36)").scalar_one():
        raise RuntimeError("custom_reports.zqm36 contains imported ZQM36 records")
    op.execute("DROP TABLE custom_reports.zqm36")
