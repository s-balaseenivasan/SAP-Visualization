"""Create the dedicated CJI3 project cost archive.

Revision ID: 0076
Revises: 0075

The table records posting company and project selection company independently.
The verified package already contains the TAB-shift and document-date repairs.
Downgrade requires both new tables to be empty.
"""
from alembic import op

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None

_TABLE = "project_system.cji3"
_EVIDENCE = "project_system.cji3_import_evidence"

# Frozen column types from the cleared package's 123-column layout.
_DDL = """
CREATE TABLE project_system.cji3 (
    fact_id bigserial PRIMARY KEY,
    source_system varchar(20) NOT NULL,
    dataset_version_id varchar(64) NOT NULL,
    import_run_id varchar(64) NOT NULL,
    source_file_id varchar(128) NOT NULL,
    mapping_version varchar(64) NOT NULL,
    source_record_number bigint NOT NULL CHECK (source_record_number > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    document_date date,
    cost_object_type_code varchar(10) NOT NULL,
    cost_object_id text NOT NULL,
    cost_element_code varchar(20) NOT NULL,
    amount_controlling_area_currency numeric(23,2) NOT NULL,
    controlling_area_currency_code varchar(3) NOT NULL,
    amount_transaction_currency numeric(23,2) NOT NULL,
    transaction_currency_code varchar(3) NOT NULL,
    controlling_document_number varchar(20) NOT NULL,
    line_item_number integer NOT NULL,
    reference_transaction_code varchar(10) NOT NULL,
    source_logical_system text,
    fiscal_year smallint NOT NULL,
    partner_object_type_code text,
    partner_object_id text,
    version_code varchar(10) NOT NULL,
    business_transaction_code varchar(10) NOT NULL,
    sap_created_timestamp bigint NOT NULL,
    from_period smallint NOT NULL,
    to_period smallint NOT NULL,
    posting_date date NOT NULL,
    entry_date date NOT NULL,
    created_by_username text NOT NULL,
    document_header_text text,
    reversal_document_indicator text,
    reversed_indicator text,
    reference_document_type varchar(10),
    originating_document_number text,
    reference_company_code varchar(10),
    reference_fiscal_year smallint,
    document_type_code varchar(10),
    original_business_transaction_code varchar(10),
    value_date date NOT NULL,
    exchange_rate_type varchar(10) NOT NULL,
    reference_org_unit text,
    logical_system text,
    entry_time time NOT NULL,
    reversal_reference_number text,
    reversal_organization text,
    value_type_code varchar(4) NOT NULL,
    debit_credit_indicator varchar(4) NOT NULL,
    fiscal_period smallint NOT NULL,
    line_item_text text,
    reference_posting_row integer,
    purchasing_document_number text,
    purchasing_document_item text,
    purchase_order_text text,
    debit_type_code text,
    ledger_code text,
    business_area varchar(10),
    trading_partner_code text,
    trading_partner_business_area varchar(10),
    company_code varchar(10) NOT NULL,
    functional_area text,
    partner_company_code varchar(10),
    partner_functional_area text,
    operating_version_posting_row integer NOT NULL,
    partner_object_class text,
    cost_object_name text,
    cost_object_type_name text NOT NULL,
    order_number text,
    wbs_element_code text,
    fi_posting_item_number integer,
    project_definition_code text,
    reposting_partner_object_id text,
    reposting_partner_object_name text,
    reposting_partner_object_type_code text,
    reposting_partner_object_type_name text,
    partner_object_name text,
    partner_object_type_name text,
    partner_cost_center text,
    partner_wbs_element_code text,
    partner_activity_type_code text,
    source_object_id text,
    source_object_type_code text,
    source_object_type_name text,
    auxiliary_account_assignment_1 text,
    cost_element_short_name text,
    cost_element_description text,
    offsetting_account_code text,
    offsetting_account_type_code varchar(4),
    offsetting_account_short_name text,
    offsetting_account_long_name text,
    material_description text,
    object_currency_code varchar(3) NOT NULL,
    unit_of_measure text,
    posted_unit_of_measure varchar(10),
    amount_object_currency numeric(23,2) NOT NULL,
    fixed_amount_controlling_area_currency numeric(23,2),
    report_currency_code varchar(3) NOT NULL,
    amount_report_currency numeric(23,2) NOT NULL,
    fixed_amount_transaction_currency numeric(23,2),
    total_quantity numeric(15,3),
    fixed_amount_object_currency numeric(23,2),
    fixed_amount_report_currency numeric(23,2),
    posted_total_quantity numeric(15,3),
    variable_amount_controlling_area_currency numeric(23,2),
    variable_amount_transaction_currency numeric(23,2),
    plant_code varchar(10),
    variable_amount_object_currency numeric(23,2),
    material_code text,
    variable_amount_report_currency numeric(23,2),
    wbs_user_field_1 text,
    personnel_number text,
    employee_full_name text,
    partner_order_number text,
    source_object_name text,
    partner_project_definition text,
    price_variance_controlling_area_currency numeric(23,2),
    fixed_price_variance_controlling_area_currency numeric(23,2),
    auxiliary_account_assignment_2 text,
    source_transaction_currency_code varchar(5) NOT NULL,
    document_date_quarantined boolean NOT NULL,
    document_date_quarantine_reason varchar(32),
    document_date_source_value text,
    selection_company_code varchar(10) NOT NULL,
    extraction_system varchar(32) NOT NULL,
    t_code varchar(16) NOT NULL,
    dataset_id varchar(32) NOT NULL,
    extraction_run_id varchar(32) NOT NULL,
    original_source_unit varchar(64),
    original_source_file text NOT NULL,
    original_source_row_number integer NOT NULL,
    CONSTRAINT cji3_dataset_source_row UNIQUE (dataset_version_id, source_record_number),
    CONSTRAINT cji3_t_code CHECK (t_code = 'CJI3'),
    CONSTRAINT cji3_selection_scope CHECK (
        selection_company_code IN ('1885', '6400')
        AND dataset_id = 'CJI3_' || selection_company_code
    ),
    CONSTRAINT cji3_fiscal_period CHECK (fiscal_period BETWEEN 1 AND 16),
    CONSTRAINT cji3_original_record CHECK (original_source_row_number > 0),
    CONSTRAINT cji3_quarantined_date CHECK (
        NOT document_date_quarantined OR (
            document_date IS NULL AND document_date_source_value IS NOT NULL
            AND document_date_quarantine_reason IS NOT NULL
        )
    ),
    CONSTRAINT cji3_currency_codes CHECK (
        controlling_area_currency_code ~ '^[A-Z]{3}$'
        AND transaction_currency_code ~ '^[A-Z]{3}$'
        AND object_currency_code ~ '^[A-Z]{3}$'
        AND report_currency_code ~ '^[A-Z]{3}$'
    )
)
"""

_EVIDENCE_DDL = """
CREATE TABLE project_system.cji3_import_evidence (
    fact_id bigserial PRIMARY KEY,
    dataset_version_id varchar(64) NOT NULL,
    import_run_id varchar(64) NOT NULL,
    evidence_type text NOT NULL CHECK (evidence_type IN ('tab_shift_cell', 'document_date_review')),
    original_source_row_number integer NOT NULL CHECK (original_source_row_number > 0),
    source_file_id varchar(128) NOT NULL,
    source_record_number bigint NOT NULL CHECK (source_record_number > 0),
    source_fields jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (dataset_version_id, evidence_type, source_record_number)
)
"""


def upgrade() -> None:
    op.execute(_DDL)
    op.execute(_EVIDENCE_DDL)
    for table in (_TABLE, _EVIDENCE):
        name = table.split(".")[1]
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {name}_insert ON {table} FOR INSERT WITH CHECK (true)")
        op.execute(
            f"CREATE POLICY {name}_published ON {table} FOR SELECT USING (dataset_version_id IN ("  # noqa: S608
            "SELECT dataset_version.dataset_version_id FROM sap_config.dataset_version WHERE state = 'PUBLISHED'))"
        )
        op.execute(f"GRANT SELECT, INSERT ON {table} TO sap_worker")
        op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {table}_fact_id_seq TO sap_worker")
        op.execute(
            f"CREATE TRIGGER trg_fence_{name} BEFORE INSERT OR UPDATE ON {table} FOR EACH ROW "
            "EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')"
        )
    op.execute("GRANT SELECT ON project_system.cji3 TO sap_app, sap_reporting")
    op.execute("""
        CREATE INDEX cji3_project_posting_scope ON project_system.cji3
            (selection_company_code, posting_date, fact_id)
    """)
    op.execute("""
        COMMENT ON COLUMN project_system.cji3.selection_company_code IS
        'The company of the selected project. Posting company is retained separately in company_code.'
    """)
    op.execute("""
        COMMENT ON TABLE project_system.cji3_import_evidence IS
        'Verified per-cell TAB-shift repairs and document-date reviews, keyed to original source row numbers.'
    """)


def downgrade() -> None:
    for table in (_TABLE, _EVIDENCE):
        if op.get_bind().exec_driver_sql(f"SELECT EXISTS (SELECT 1 FROM {table})").scalar_one():  # noqa: S608
            raise RuntimeError(f"{table} contains imported CJI3 records")
    op.execute("DROP TABLE project_system.cji3_import_evidence")
    op.execute("DROP TABLE project_system.cji3")
