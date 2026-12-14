"""Create the Sales and Distribution schema and typed VCUST archive tables.

Revision ID: 0075
Revises: 0074

Frozen layout from the verified VCUST handover. The report list preserves
repeated customer and sales-area keys in SAP order. Downgrade requires
all tables created by this revision to be empty.
"""
from alembic import op

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None

_COLUMNS = {
    "vcust": """
    package_row_id bigint not null,
    customer_account_number varchar(20) not null,
    sales_organization_code varchar(10) not null,
    distribution_channel_code varchar(10) not null,
    division_code varchar(10) not null,
    customer_search_name varchar(40),
    customer_search_city varchar(40),
    search_term varchar(20),
    customer_name text,
    street_address text,
    house_number varchar(20),
    postal_code varchar(20),
    city_name text,
    country_code varchar(10),
    region_code varchar(10),
    telephone_number varchar(30),
    central_order_block_code varchar(10),
    central_deletion_flag boolean,
    central_deletion_block_flag boolean,
    customer_name_line2 text,
    sales_district_code varchar(20),
    price_group_code varchar(10),
    shipping_condition_code varchar(10),
    incoterms_code varchar(10),
    incoterms_location text,
    payment_terms_code varchar(10),
    customer_classification_code varchar(10),
    email_address text,
    package_created_at timestamptz not null
""",
    "vcust_kna1_general": """
    package_row_id bigint not null,
    customer_account_number varchar(20) not null,
    country_code varchar(10),
    customer_name text,
    customer_name_line2 text,
    city_name text,
    postal_code varchar(20),
    region_code varchar(10),
    search_term varchar(20),
    street_address text,
    telephone_number varchar(30),
    fax_number varchar(30),
    address_number varchar(20),
    matchcode_name1 varchar(40),
    matchcode_name2 varchar(40),
    matchcode_city varchar(40),
    salutation_title varchar(30),
    central_order_block_code varchar(10),
    express_train_station varchar(20),
    train_station varchar(20),
    international_location_part1 varchar(10),
    international_location_part2 varchar(10),
    check_digit_ean varchar(5),
    data_communication_line varchar(20),
    created_on_date date,
    created_by_user varchar(40),
    unloading_points_exist_flag boolean,
    central_billing_block_code varchar(10),
    account_group_code varchar(10),
    customer_classification_code varchar(10),
    linked_vendor_number varchar(20),
    central_delivery_block_code varchar(10),
    central_deletion_flag boolean,
    customer_name_line3 text,
    customer_name_line4 text,
    district_name text,
    po_box_number varchar(20),
    po_box_postal_code varchar(20),
    regional_market_code varchar(10),
    central_posting_block_flag boolean,
    language_code varchar(10),
    tax_number_1 varchar(30),
    tax_number_2 varchar(30),
    telebox_number varchar(30),
    telephone_number_2 varchar(30),
    telex_number varchar(30),
    transportation_zone_code varchar(20),
    trading_partner_code varchar(15),
    vat_registration_number varchar(30),
    annual_sales_amount numeric(18,2),
    annual_sales_year integer,
    employee_count integer,
    employee_count_year integer,
    attribute1_code varchar(10),
    business_type_code varchar(10),
    annual_sales_secondary numeric(18,2),
    tax_jurisdiction_code varchar(20),
    plant_code varchar(10),
    data_transfer_status_flag boolean,
    hierarchy_assignment_code varchar(10),
    tax_number_3 varchar(30),
    tax_number_4 varchar(30),
    tax_number_5 varchar(30),
    sub_trib_group_flag boolean,
    customer_cfop_category varchar(10),
    central_sales_block_flag boolean,
    website_url text,
    industry_type_description text,
    confirmation_time time,
    central_deletion_block_flag boolean,
    ric_number varchar(20),
    cnae_code varchar(20),
    legal_nature_code varchar(10),
    crtn_number varchar(10),
    icms_taxpayer_code varchar(10),
    industry_main_type_code varchar(10),
    company_size_code varchar(10),
    vso_max_stacking_height numeric(12,3),
    vso_pallet_layer_count integer,
    vso_side_preference varchar(10),
    vso_front_back_preference varchar(10),
    hours_per_month numeric(10,2),
    hours_per_day numeric(10,2),
    days_per_month numeric(10,2),
    complete_month_code varchar(10),
    min_usage_period_code varchar(10),
    release_notif_unrestricted_code varchar(10),
    surcharge_unrestricted_code varchar(10),
    cmd_reserved_12 varchar(20),
    cmd_reserved_13 varchar(20),
    cmd_reserved_valid_from_date date,
    cmd_reserved_valid_to_date date,
    gst_india_cin_number varchar(30),
    gst_india_arn_number varchar(30),
    gst_supply_type varchar(20),
    customer_turnover_tier varchar(10),
    income_tax_status_code varchar(10),
    tcs_tds_recovery_code varchar(10),
    package_created_at timestamptz not null
""",
    "vcust_knb1_company": """
    package_row_id bigint not null,
    customer_account_number varchar(20) not null,
    company_code varchar(10) not null,
    personnel_number varchar(20),
    created_on_date date,
    created_by_user varchar(40),
    company_posting_block_flag boolean,
    reconciliation_gl_account varchar(20),
    authorization_group_code varchar(10),
    payment_methods_list varchar(20),
    payment_terms_code varchar(10),
    interest_calc_frequency_months integer,
    planning_group_code varchar(20),
    insured_amount numeric(18,2),
    insurance_lead_months integer,
    deductible_percentage numeric(8,2),
    bill_of_exchange_limit numeric(18,2),
    check_cashing_days integer,
    confirmation_time time,
    ciiu_economic_activity_code varchar(10),
    package_created_at timestamptz not null
""",
    "vcust_knvv_sales_area": """
    package_row_id bigint not null,
    customer_account_number varchar(20) not null,
    sales_organization_code varchar(10) not null,
    distribution_channel_code varchar(10) not null,
    division_code varchar(10) not null,
    created_by_user varchar(40),
    created_on_date date,
    sales_area_deletion_flag boolean,
    customer_statistics_group varchar(10),
    customer_pricing_procedure varchar(10),
    customer_group_code varchar(10),
    sales_district_code varchar(20),
    price_group_code varchar(10),
    order_probability_pct integer,
    incoterms_code varchar(10),
    incoterms_location text,
    max_partial_deliveries integer,
    order_combination_flag boolean,
    delivery_priority_code varchar(10),
    shipping_condition_code varchar(10),
    manual_invoice_maint_flag boolean,
    max_cost_estimate_limit numeric(18,2),
    currency_code varchar(10),
    account_assignment_group_cust varchar(10),
    payment_terms_code varchar(10),
    delivering_plant_code varchar(10),
    rebate_eligible_flag boolean,
    rebate_index_start_date date,
    price_determination_flag boolean,
    sales_area_block_flag boolean,
    overdelivery_tolerance_pct numeric(8,2),
    underdelivery_tolerance_pct numeric(8,2),
    pod_relevant_flag boolean,
    source_currency_code varchar(10),
    package_created_at timestamptz not null
""",
    "vcust_adr6_email": """
    package_row_id bigint not null,
    address_number varchar(20) not null,
    person_number varchar(20),
    valid_from_date date not null,
    sequence_number integer not null,
    default_address_flag boolean,
    home_address_flag boolean,
    email_address text,
    email_search_key varchar(40),
    package_created_at timestamptz not null
""",
    "vcust_attachment": """
    package_row_id bigint not null,
    sap_object_type varchar(20) not null,
    sap_object_key varchar(40) not null,
    customer_account_number varchar(20) not null,
    attachment_kind varchar(60),
    attachment_title text,
    created_by_user varchar(60),
    created_on_date date,
    download_status varchar(30),
    attachment_file_name text,
    relative_file_path text,
    file_size_bytes bigint,
    file_sha256 char(64),
    unavailable_reason text,
    package_created_at timestamptz not null
""",
}

_SPINE = """
    fact_id bigserial PRIMARY KEY,
    t_code varchar(20) NOT NULL CHECK (t_code = 'VCUST'),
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
    op.execute("CREATE SCHEMA sales_distribution AUTHORIZATION sap_migration")
    op.execute("REVOKE ALL ON SCHEMA sales_distribution FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA sales_distribution TO sap_app, sap_reporting, sap_worker")
    for name, columns in _COLUMNS.items():
        table = f"sales_distribution.{name}"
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
        ALTER TABLE sales_distribution.vcust
            ADD COLUMN company_code varchar(4) NOT NULL CHECK (company_code = '6400')
    """)
    op.execute("""
        COMMENT ON COLUMN sales_distribution.vcust.company_code IS
        'Extraction scope for VCUST. The list source contains sales organization, rather than a company field.'
    """)
    op.execute("""
        CREATE INDEX vcust_customer_scope ON sales_distribution.vcust
            (dataset_version_id, customer_account_number, fact_id)
    """)
    op.execute("""
        CREATE UNIQUE INDEX vcust_general_customer ON sales_distribution.vcust_kna1_general
            (dataset_version_id, customer_account_number)
    """)
    op.execute("""
        CREATE UNIQUE INDEX vcust_customer_company ON sales_distribution.vcust_knb1_company
            (dataset_version_id, customer_account_number, company_code)
    """)
    op.execute("""
        CREATE UNIQUE INDEX vcust_customer_sales_area ON sales_distribution.vcust_knvv_sales_area
            (dataset_version_id, customer_account_number, sales_organization_code, distribution_channel_code, division_code)
    """)
    op.execute("""
        CREATE UNIQUE INDEX vcust_address_email ON sales_distribution.vcust_adr6_email
            (dataset_version_id, address_number, coalesce(person_number, ''), valid_from_date, sequence_number)
    """)
    op.execute("""
        CREATE INDEX vcust_customer_attachment ON sales_distribution.vcust_attachment
            (dataset_version_id, customer_account_number)
    """)


def downgrade() -> None:
    conn = op.get_bind()
    for name in _COLUMNS:
        if conn.exec_driver_sql(f"SELECT EXISTS (SELECT 1 FROM sales_distribution.{name})").scalar_one():  # noqa: S608
            raise RuntimeError(f"VCUST archive table {name} contains imported records")
    for name in reversed(_COLUMNS):
        op.execute(f"DROP TABLE sales_distribution.{name}")
    op.execute("DROP SCHEMA sales_distribution")
