"""Create sales_distribution.va05 from the VA05 processed package (report list).

Revision ID: 0078
Revises: 0077

Owner 2026-12-09: *"start import VA05 and selection screen Sale order no, customer
no"*; "Report list first"; names "Approve as proposed" from
`docs/reports/va05-name-proposal-2026-12-09.csv`; totals "Count each item once".
Plan D1: one typed table per T-Code, named after the T-Code, in its module schema
(`sales_distribution`, created by revision 0075).

The table holds VA05's own list only: one row per sales order schedule line
(343,173 rows). The package's VBAK / VBAP / ZAGT tables and its attachments are NOT
created here. The package's `schema/va05_schema.sql` (schema `logistics`) is
evidence for the column types only and is never run.

`counted_item_net_value_amount` is DERIVED, NOT SOURCED: the item net value on one
schedule line per item (lowest schedule line number, then source order), NULL on
the item's other lines, so a per-currency sum counts each item once. Filled by the
importer, in the run's fenced transaction.

`company_code` is the EXTRACTION SCOPE (VA05_6400); the list carries the sales
organization (6400 in every row), not a company code. The column comment says so.

RLS ENABLED and FORCED, the published-only SELECT policy, the INSERT policy, the
fence trigger, the grants and a t_code CHECK, exactly as `mkvz` (0072), plus a
unique (order, item, schedule line) per dataset version - measured unique in all
343,173 rows; NULLS NOT DISTINCT because 7,594 items have no schedule line number.

Reversibility: REVERSIBLE while empty. The downgrade drops the table and REFUSES if
it holds a row.

Large-table impact: NONE. The table is new.
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0078"
down_revision = "0077"
branch_labels = None
depends_on = None

SCHEMA: Final = "sales_distribution"
TABLE: Final = "va05"
Q: Final = f"{SCHEMA}.{TABLE}"

#: ⚠ The same literal is in app/datasets/va05_package.py; a test asserts equality.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int], ...]] = (
    ("sales_document_number", "varchar(10)", "sales_document_number", "VBELN",
     "Sales document number", 343173),
    ("sales_document_item", "integer", "sales_document_item", "POSNR",
     "Sales document item number", 343173),
    ("schedule_line_number", "integer", "schedule_line_number", "ETENR",
     "Schedule line number", 335579),
    ("item_short_text", "varchar(40)", "item_description", "ARKTX",
     "Short text for sales order item", 343157),
    ("sales_document_type", "varchar(4)", "sales_document_type", "AUART",
     "Sales document type", 343173),
    ("document_date", "date", "document_date", "AUDAT",
     "Document date", 343173),
    ("confirmed_quantity", "numeric(15,3)", "confirmed_quantity", "BMENG",
     "Confirmed quantity", 343173),
    ("customer_po_number", "varchar(35)", "customer_po_number", "BSTNK",
     "Customer purchase order number", 341963),
    ("customer_po_reference_number", "varchar(35)", "po_reference_number", "BSTKD",
     "Customer purchase order reference", 342810),
    ("batch_number", "varchar(10)", "batch_number", "CHARG",
     "Batch number", 444),
    ("schedule_line_delivery_date", "date", "schedule_line_delivery_date", "EDATU",
     "Schedule line delivery date", 335579),
    ("created_by_user", "varchar(12)", "created_by_user", "ERNAM",
     "User who created record", 343173),
    ("billing_block_code", "varchar(2)", "billing_block_code", "FAKSK",
     "Billing block", 71),
    ("customer_code", "varchar(10)", "sold_to_customer_number", "KUNNR",
     "Sold-to party", 343173),
    ("exchange_rate", "numeric(14,5)", "exchange_rate", "KURSK",
     "Exchange rate for price determination", 343173),
    ("cumulative_order_quantity", "numeric(15,3)", "cumulative_order_quantity", "KWMENG",
     "Cumulative order quantity in sales units", 343173),
    ("storage_location_code", "varchar(4)", "storage_location_code", "LGORT",
     "Storage location", 31894),
    ("delivery_block_code", "varchar(2)", "delivery_block_code", "LIFSK",
     "Delivery block", 34),
    ("material_code", "varchar(18)", "material_number", "MATNR",
     "Material number", 343173),
    ("base_unit_of_measure", "varchar(3)", "base_unit_of_measure", "MEINS",
     "Base unit of measure", 343173),
    ("customer_name", "varchar(40)", "customer_name", "NAME1",
     "Sold-to party name", 343173),
    ("customer_price_unit", "integer", "cp_price_unit", "CSEIN",
     "Customer price unit", 343173),
    ("net_price_amount", "numeric(23,2)", "net_price_amount", "NETPR",
     "Net price", 343173),
    ("condition_pricing_unit", "integer", "condition_pricing_unit", "KPEIN",
     "Condition pricing unit", 343173),
    ("condition_unit_of_measure", "varchar(3)", "condition_unit_of_measure", "KMEIN",
     "Condition unit", 333509),
    ("order_net_value_amount", "numeric(23,2)", "order_net_value_amount", "NETWR_AK",
     "Net value from header/order summary", 343173),
    ("item_net_value_amount", "numeric(23,2)", "item_net_value_amount", "NETWR",
     "Net value of sales document item", 343173),
    ("division_code", "varchar(2)", "division_code", "SPART",
     "Division", 343173),
    ("item_status_code", "varchar(1)", "item_status_code", "STATUS",
     "Short document status code", 281985),
    ("processing_status_text", "varchar(40)", "processing_status_text", "STATU",
     "Overall processing status label", 343173),
    ("sales_organization_code", "varchar(4)", "sales_organization_code", "VKORG",
     "Sales organization", 343173),
    ("sales_unit_of_measure", "varchar(3)", "sales_unit_of_measure", "VRKME",
     "Sales unit", 343173),
    ("shipping_point_code", "varchar(4)", "shipping_point_code", "VSTEL",
     "Shipping point", 342928),
    ("distribution_channel_code", "varchar(2)", "distribution_channel_code", "VTWEG",
     "Distribution channel", 343173),
    ("goods_issue_date", "date", "goods_issue_date", "WADAT",
     "Planned goods issue date", 335013),
    ("document_currency_code", "varchar(3)", "document_currency_code", "WAERK",
     "Normalized ISO currency code (RMB->CNY)", 343173),
    ("plant_code", "varchar(4)", "plant_code", "WERKS",
     "Plant", 343035),
    ("schedule_line_order_quantity", "numeric(15,3)", "schedule_order_quantity", "WMENG",
     "Schedule line order quantity in sales units", 343173),
    ("order_reason_code", "varchar(3)", "order_reason_code", "AUGRU",
     "Order reason", 9861),
    ("rejection_reason_code", "varchar(2)", "rejection_reason_code", "ABGRU",
     "Reason for rejection", 23108),
    ("order_probability_percent", "integer", "order_probability_pct", "AWAHR",
     "Order probability", 343173),
    ("customer_address_number", "varchar(10)", "sold_to_address_number", "ADRNR",
     "Sold-to address number", 343173),
    ("sales_document_category_code", "varchar(1)", "sd_document_category_code", "VBTYP",
     "SD document category", 343173),
    ("returns_item_flag", "boolean", "returns_item_flag", "SHKZG",
     "Returns / debit-credit indicator", 1836),
    ("pricing_date", "date", "pricing_date", "PRSDT",
     "Date for pricing and exchange rate", 343154),
    ("functional_location_code", "varchar(40)", "functional_location_code", "ZZTPLNR",
     "Functional location", 112812),
    ("functional_location_description", "varchar(40)", "functional_location_desc", "ZZPLTXT",
     "Functional location description", 112812),
    ("created_on_date", "date", "created_on_date", "ERDAT",
     "Created on date", 343173),
    ("created_on_time", "time", "created_at_time", "ERZET",
     "Entry time", 343173),
    ("source_document_currency_code", "varchar(3)", "source_document_currency_code", "-",
     "Original SAP currency code prior to RMB->CNY normalization", 343173),
)

_SPINE: Final = """
    fact_id               bigserial PRIMARY KEY,
    t_code                varchar(20)  NOT NULL CHECK (t_code = 'VA05'),
    source_system         varchar(20)  NOT NULL,
    company_code          varchar(4)   NOT NULL,
    dataset_version_id    varchar(64)  NOT NULL,
    import_run_id         varchar(64)  NOT NULL,
    source_file_id        varchar(128) NOT NULL,
    mapping_version       varchar(64)  NOT NULL,
    source_record_number  bigint       NOT NULL CHECK (source_record_number > 0),
    created_at            timestamptz  NOT NULL DEFAULT now()
"""

COUNTED_COMMENT: Final = (
    "DERIVED, NOT SOURCED: the item net value (item_net_value_amount) on ONE schedule "
    "line per item - its lowest schedule line number, then source order - and NULL on "
    "the item's other lines, so a per-currency sum counts each item once (owner "
    "2026-12-09). Revision 0078."
)
EVIDENCE_COMMENT: Final = (
    "PACKAGE EVIDENCE, not SAP data: the currency code as SAP delivered it (RMB kept "
    "where document_currency_code holds CNY, Q19)."
)


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _refuse_if_any_rows() -> None:
    op.execute(
        f"""
        DO $$
        DECLARE n bigint;
        BEGIN
            IF to_regclass('{Q}') IS NULL THEN RETURN; END IF;
            EXECUTE 'SELECT count(*) FROM {Q}' INTO n;
            IF n > 0 THEN
                RAISE EXCEPTION 'refusing to drop {Q}: it holds % rows of '
                    'archived SAP records', n USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """  # noqa: S608 - fixed constants only
    )


def upgrade() -> None:
    _refuse_if_any_rows()
    body = ",\n".join(f"    {c[0]} {c[1]}" for c in COLUMNS)
    op.execute(
        f"CREATE TABLE {Q} (\n{_SPINE},\n{body},\n"
        "    counted_item_net_value_amount numeric(23,2),\n"
        "    CONSTRAINT va05_document_currency_iso CHECK (document_currency_code IS NULL "
        "OR document_currency_code ~ '^[A-Z]{3}$'),\n"
        "    CONSTRAINT va05_schedule_line_unique UNIQUE NULLS NOT DISTINCT "
        "(dataset_version_id, sales_document_number, sales_document_item, "
        "schedule_line_number)\n)"
    )
    op.execute(f"ALTER TABLE {Q} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {Q} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {TABLE}_insert ON {Q} FOR INSERT WITH CHECK (true)")
    op.execute(
        f"CREATE POLICY {TABLE}_published ON {Q} FOR SELECT USING (dataset_version_id IN ("  # noqa: S608 - fixed constant names only
        "SELECT dataset_version.dataset_version_id FROM sap_config.dataset_version "
        "WHERE dataset_version.state = 'PUBLISHED'))"
    )
    op.execute(f"GRANT SELECT ON {Q} TO sap_app, sap_reporting")
    op.execute(f"GRANT SELECT, INSERT ON {Q} TO sap_worker")
    op.execute(f"GRANT SELECT, USAGE ON SEQUENCE {Q}_fact_id_seq TO sap_worker")
    op.execute(
        f"CREATE TRIGGER trg_fence_{TABLE} BEFORE INSERT OR UPDATE ON {Q} FOR EACH ROW "
        "EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')"
    )
    op.execute(f"CREATE INDEX {TABLE}_scope ON {Q} "
               "(t_code, company_code, sales_document_number, fact_id)")
    op.execute(f"CREATE INDEX {TABLE}_customer ON {Q} "
               "(t_code, company_code, customer_code, fact_id)")
    op.execute(f"CREATE INDEX {TABLE}_run ON {Q} (import_run_id)")
    op.execute(f"CREATE INDEX {TABLE}_version ON {Q} (dataset_version_id)")
    business = sum(1 for c in COLUMNS if c[3] != "-")
    op.execute(f"COMMENT ON TABLE {Q} IS " + _literal(
        f"SAP T-Code VA05 - list of sales orders, one row per schedule line, extracted "
        f"for company 6400. Built by revision 0078 from the VA05 processed package "
        f"(Data/VA05, report list only): {business} SAP business columns, 1 package "
        "evidence column and 1 derived column. Read-only historical data."
    ))
    op.execute(f"COMMENT ON COLUMN {Q}.company_code IS " + _literal(
        "EXTRACTION SCOPE, not a field of the row: VA05 was extracted for company 6400 "
        "(dataset VA05_6400). The list carries the sales organization, not a company "
        "code. The dataset scope filters on it."
    ))
    op.execute(f"COMMENT ON COLUMN {Q}.counted_item_net_value_amount IS "
               + _literal(COUNTED_COMMENT))
    for name, _type, _pkg, sap, heading, populated in COLUMNS:
        if sap == "-":
            text = EVIDENCE_COMMENT
        else:
            text = f"SAP field {sap}. {heading}. Populated rows in the package: {populated:,}."
        op.execute(f"COMMENT ON COLUMN {Q}.{name} IS {_literal(text)}")


def downgrade() -> None:
    _refuse_if_any_rows()
    op.execute(f"DROP TABLE {Q}")
