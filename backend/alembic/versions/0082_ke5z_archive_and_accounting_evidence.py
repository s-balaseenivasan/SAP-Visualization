"""Add the verified KE5Z archive and accounting repair evidence."""

from alembic import op

revision = "0082"
down_revision = "0081"
branch_labels = None
depends_on = None

_REPAIRS = ("profit_center_accounting.ke5z_import_evidence", "controlling.ksb1_import_evidence")


def _protect(table: str, *, expose: bool = False) -> None:
    name = table.split(".")[1]
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {name}_insert ON {table} FOR INSERT TO sap_worker WITH CHECK (true)")
    op.execute(
        f"CREATE POLICY {name}_published ON {table} FOR SELECT USING (dataset_version_id IN ("  # noqa: S608
        "SELECT dataset_version_id FROM sap_config.dataset_version WHERE state='PUBLISHED'))"
    )
    op.execute(f"GRANT SELECT, INSERT ON {table} TO sap_worker")
    op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {table}_fact_id_seq TO sap_worker")
    if expose:
        op.execute(f"GRANT SELECT ON {table} TO sap_app, sap_reporting")
    op.execute(
        f"CREATE TRIGGER trg_fence_{name} BEFORE INSERT OR UPDATE ON {table} FOR EACH ROW "
        "EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')"
    )


def upgrade() -> None:
    op.execute("""
        CREATE TABLE profit_center_accounting.ke5z (
            fact_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            dataset_version_id varchar(64) NOT NULL,
            import_run_id varchar(64) NOT NULL,
            source_file_id varchar(128) NOT NULL,
            mapping_version varchar(64) NOT NULL,
            source_record_number bigint NOT NULL CHECK (source_record_number > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            document_date_quarantined boolean NOT NULL DEFAULT false,
            company_code varchar(10) NOT NULL,
            order_number text,
            source_reference_document_number text,
            material_code text,
            quantity numeric(18,3),
            base_unit_of_measure varchar(10),
            fiscal_year smallint NOT NULL,
            posting_date date NOT NULL,
            fiscal_period smallint NOT NULL,
            profit_center_document_number text NOT NULL,
            document_reversed_flag varchar(5),
            profit_center_code text NOT NULL,
            cost_center_code text,
            functional_area_code text,
            gl_account_code text NOT NULL,
            account_short_text text,
            amount_company_currency numeric(23,2) NOT NULL,
            company_currency_code varchar(3) NOT NULL,
            created_by_user text NOT NULL,
            reference_business_activity text,
            reference_document_line_number integer,
            reference_fiscal_year smallint,
            reference_organizational_unit text,
            reference_transaction_type text,
            movement_type_code varchar(10),
            trading_partner_company_id text,
            reference_document_category varchar(10),
            line_item_number integer NOT NULL,
            profit_center_document_category varchar(10) NOT NULL,
            business_activity text NOT NULL,
            plant_code varchar(10),
            activity_type text,
            controlling_area varchar(10) NOT NULL,
            profit_center_currency_code varchar(3) NOT NULL,
            debit_credit_indicator varchar(2) NOT NULL,
            document_date date,
            document_type varchar(10),
            profit_center_document_type varchar(10),
            elimination_profit_center text,
            entry_date date NOT NULL,
            amount_profit_center_currency numeric(23,2) NOT NULL,
            amount_transaction_currency numeric(23,2),
            key_figure_category text,
            ledger_code varchar(10) NOT NULL,
            logical_system_code text,
            object_class text,
            partner_functional_area text,
            partner_profit_center text,
            purchasing_document_number text,
            purchasing_document_item integer,
            results_analysis_version text,
            sender_company_code varchar(10),
            entry_time time NOT NULL,
            value_date date,
            vendor_code text,
            billing_reference_sales_document text,
            sales_document_number text,
            wbs_element text,
            line_item_text text,
            customer_code text,
            asset_number text,
            asset_transaction_type text,
            automatic_posting_indicator text,
            billing_type text,
            business_area_code varchar(10),
            business_process_number text,
            cost_object_number text,
            transaction_currency_code varchar(3),
            depreciation_area text,
            distribution_channel_code varchar(10),
            division_code varchar(10),
            is_reversal_document_flag varchar(5),
            movement_transaction_type varchar(10),
            valuation_area_code varchar(10),
            valuation_type_code text,
            representative_material_code text,
            routing_number text,
            billing_reference_sales_document_item integer,
            sales_group_code text,
            sales_office_code text,
            sales_order_number text,
            sales_order_item integer,
            sales_organization_code varchar(10),
            sd_document_item integer,
            statistical_key_figure text,
            asset_subnumber text,
            real_estate_object_key text,
            real_estate_object_type_name text,
            receiver_object_type text,
            record_type_code varchar(5) NOT NULL,
            operating_concern_code text,
            origin_group_code text,
            origin_object_type varchar(10) NOT NULL,
            plan_version varchar(10) NOT NULL,
            duplicate_status text NOT NULL,
            extraction_checks_status text NOT NULL,
            document_date_source_value text,
            document_date_quarantine_reason text,
            row_repair_reason text,
            source_company_currency_code varchar(10) NOT NULL,
            source_profit_center_currency_code varchar(10) NOT NULL,
            source_transaction_currency_code varchar(10),
            source_system varchar(20) NOT NULL,
            extraction_system varchar(20) NOT NULL,
            t_code varchar(10) NOT NULL,
            dataset_id varchar(30) NOT NULL,
            extraction_run_id varchar(40) NOT NULL,
            original_source_file text NOT NULL,
            original_source_row_number integer NOT NULL,
            UNIQUE (dataset_version_id, source_record_number),
            CHECK (company_code IN ('1885', '6400') AND t_code = 'KE5Z'),
            CHECK (NOT document_date_quarantined OR
                   (document_date IS NULL AND document_date_source_value IS NOT NULL))
        )
    """)
    _protect("profit_center_accounting.ke5z", expose=True)
    op.execute("""
        CREATE INDEX ke5z_scope ON profit_center_accounting.ke5z (company_code, posting_date, fact_id)
    """)
    op.execute("""
        ALTER TABLE controlling.ksb1 ADD CONSTRAINT ksb1_version_source_record
        UNIQUE (dataset_version_id, source_record_number)
    """)
    for table in _REPAIRS:
        op.execute(f"""
            CREATE TABLE {table} (
                fact_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                dataset_version_id varchar(64) NOT NULL,
                import_run_id varchar(64) NOT NULL,
                source_file_id varchar(128) NOT NULL,
                source_record_number bigint NOT NULL CHECK (source_record_number > 0),
                source_fields jsonb NOT NULL,
                created_at timestamptz NOT NULL DEFAULT now(),
                UNIQUE (dataset_version_id, source_record_number)
            )
        """)
        _protect(table)


def downgrade() -> None:
    for table in ("profit_center_accounting.ke5z", *_REPAIRS):
        if op.get_bind().exec_driver_sql(f"SELECT EXISTS (SELECT 1 FROM {table})").scalar_one():  # noqa: S608
            raise RuntimeError(f"{table} contains archived SAP records")
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE controlling.ksb1 DROP CONSTRAINT ksb1_version_source_record")
