"""Create materials_management.me2j from the ME2J processed package.

Revision ID: 0070
Revises: 0069

Owner 2026-12-09: *"next start me2j"*; *"all verfication is done by another session
now only import process data"*. Plan D1: one typed table per T-Code, named after the
T-Code, in its module schema (as `me2n` and `me2k`).

ME2J's 122 SAP fields are ME2K's layout fields; each keeps ME2K's English name and
type for that field (Q17, one name per field; every ME2J value fits, profiled over
both package files). Five package evidence columns are kept. The derived columns of
revisions 0068 and 0069 (item net value counted once per item, with its basis; the
vendor / supplying-plant split) exist from the start, with the same CHECKs; the
importer computes them with the SQL in `app.datasets.me2j_package`.

`purchasing.me2j` (empty, created by 0060) is left in place; dropping an unused
table is a separate decision.

RLS ENABLED and FORCED, the published-only SELECT policy, the INSERT policy, the
fence trigger, the grants and a t_code CHECK, exactly as `me2k`.

Reversibility: REVERSIBLE while empty. The downgrade drops the table and REFUSES if
it holds a row.

Large-table impact: NONE. The table is new.
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None

SCHEMA: Final = "materials_management"
TABLE: Final = "me2j"
Q: Final = f"{SCHEMA}.{TABLE}"

#: ⚠ The same literal is in app/datasets/me2j_package.py; a test asserts equality.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int, int], ...]] = (
    ('purchase_order_date', 'date', 'purchase_order_date', 'BEDAT', 'Document Date', 372099, 2066),
    ('purchasing_document_number', 'varchar(10)', 'purchasing_document_number', 'EBELN', 'Purchasing Document', 372099, 2066),
    ('created_on_date', 'date', 'created_on_date', 'AEDAT', 'Created on', 308994, 1864),
    ('vendor_or_supplying_plant', 'varchar(64)', 'vendor_or_supplying_plant', 'SUPERFIELD', 'Vendor/supplying plant', 372099, 2066),
    ('asset_number', 'varchar(12)', 'asset_number', 'ANLN1', 'Asset', 65433, 94),
    ('asset_subnumber', 'varchar(4)', 'asset_subnumber', 'ANLN2', 'Subnumber', 65433, 94),
    ('item_short_text', 'varchar(64)', 'item_short_text', 'TXZ01', 'Short Text', 372088, 2066),
    ('order_quantity', 'numeric(15,3)', 'order_quantity', 'MENGE', 'Order Quantity', 372099, 2066),
    ('order_unit_of_measure', 'varchar(4)', 'order_unit_of_measure', 'MEINS', 'Order Unit', 372099, 2066),
    ('order_price_unit', 'varchar(4)', 'order_price_unit', 'BPRME', 'Order Price Unit', 372099, 2066),
    ('price_unit', 'integer', 'price_unit', 'PEINH', 'Price Unit', 372099, 2066),
    ('net_price_amount', 'numeric(23,2)', 'net_price_amount', 'NETPR', 'Net price', 372099, 2066),
    ('account_assignment_net_value_amount', 'numeric(23,2)', 'net_order_value_amount', 'NETWR', 'Net Order Value', 372099, 2066),
    ('document_currency_code', 'varchar(3)', 'document_currency_code', 'WAERS', 'Currency (ISO 4217; RMB normalized to CNY per Q19)', 372099, 2066),
    ('total_open_value_amount', 'numeric(23,2)', 'total_open_value_amount', 'OFZWT', 'Total open value', 372099, 2066),
    ('quantity_still_to_deliver', 'numeric(15,3)', 'quantity_still_to_deliver', 'MGLIEF', 'Still to be delivered (qty)', 372099, 2066),
    ('value_still_to_deliver', 'numeric(23,2)', 'value_still_to_deliver', 'WTLIEF', 'Still to be delivered (value)', 372099, 2066),
    ('quantity_still_to_invoice', 'numeric(15,3)', 'quantity_still_to_invoice', 'MGINV', 'Still to be invoiced (qty)', 372099, 2066),
    ('value_still_to_invoice', 'numeric(23,2)', 'value_still_to_invoice', 'WTINV', 'Still to be invoiced (val.)', 372099, 2066),
    ('purchasing_document_item', 'integer', 'purchasing_document_item', 'EBELP', 'Item', 372099, 2066),
    ('order_number', 'varchar(12)', 'order_number', 'AUFNR', 'Order', 9182, 1),
    ('wbs_element_internal_id', 'varchar(24)', 'wbs_element_internal_id', 'PS_PSP_PNR', 'WBS Element (internal)', 362918, 2065),
    ('purchasing_organization_code', 'varchar(4)', 'purchasing_organization_code', 'EKORG', 'Purch. Organization', 372099, 2066),
    ('purchasing_group_code', 'varchar(4)', 'purchasing_group_code', 'EKGRP', 'Purchasing Group', 372099, 2066),
    ('material_code', 'varchar(18)', 'material_code', 'EMATN', 'Material', 7713, 0),
    ('material_group_code', 'varchar(10)', 'material_group_code', 'MATKL', 'Material Group', 372099, 2066),
    ('purchase_order_history_icon', 'varchar(20)', 'purchase_order_history_icon', 'ICON_PO_HIST', 'PO history/release documentation', 0, 0),
    ('deletion_indicator_item', 'varchar(2)', 'deletion_indicator_item', 'LOEKZ', 'Deletion Indicator (item)', 44335, 96),
    ('goods_recipient', 'varchar(24)', 'goods_recipient', 'WEMPF', 'Goods recipient', 1588, 0),
    ('unloading_point', 'varchar(32)', 'unloading_point', 'ABLAD', 'Unloading Point', 0, 0),
    ('profit_center', 'varchar(10)', 'profit_center', 'PRCTR', 'Profit Center', 366230, 2066),
    ('land', 'varchar(12)', 'land', 'SGRNR', 'Land', 0, 0),
    ('rental_unit', 'varchar(12)', 'rental_unit', 'SMENR', 'Rental Unit', 0, 0),
    ('cost_center', 'varchar(10)', 'cost_center', 'KOSTL', 'Cost Center', 3, 0),
    ('lease_out', 'varchar(20)', 'lease_out', 'SMIVE', 'Lease-Out', 0, 0),
    ('purchasing_document_type', 'varchar(4)', 'purchasing_document_type', 'BSART', 'Purchasing Doc. Type', 372099, 2066),
    ('purchasing_document_category', 'varchar(2)', 'purchasing_document_category', 'BSTYP', 'Purch. Doc. Category', 372099, 2066),
    ('item_category_purchasing', 'varchar(2)', 'item_category_purchasing', 'PSTYP', 'Item Category (PSTYP)', 372099, 2066),
    ('item_category_external', 'varchar(2)', 'item_category_external', 'EPSTP', 'Item Category (EPSTP)', 7374, 0),
    ('account_assignment_category', 'varchar(2)', 'account_assignment_category', 'KNTTP', 'Acct Assignment Cat.', 372099, 2066),
    ('requirement_tracking_number', 'varchar(16)', 'requirement_tracking_number', 'BEDNR', 'Req. Tracking Number', 2, 0),
    ('plant_code', 'varchar(4)', 'plant_code', 'WERKS', 'Plant', 372099, 2066),
    ('storage_location_code', 'varchar(4)', 'storage_location_code', 'LGORT', 'Storage Location', 2691, 0),
    ('quantity_in_stockkeeping_unit', 'numeric(15,3)', 'quantity_in_stockkeeping_unit', 'LAGMG', 'Quantity in SKU', 7713, 0),
    ('stockkeeping_unit', 'varchar(4)', 'stockkeeping_unit', 'LMEIN', 'Stockkeeping unit', 7713, 0),
    ('outline_agreement_number', 'varchar(10)', 'outline_agreement_number', 'KONNR', 'Outline Agreement', 11, 0),
    ('principal_agreement_item', 'integer', 'principal_agreement_item', 'KTPNR', 'Principal Agmt Item', 11, 0),
    ('target_value_header_amount', 'numeric(23,2)', 'target_value_header_amount', 'KTWRT', 'Target Val. (Header)', 372099, 2066),
    ('open_value_amount', 'numeric(23,2)', 'open_value_amount', 'KTWTO', 'Open value', 372099, 2066),
    ('released_value_amount', 'numeric(23,2)', 'released_value_amount', 'KTWTR', 'Released value', 372099, 2066),
    ('target_quantity', 'numeric(15,3)', 'target_quantity', 'KTMNG', 'Target Quantity', 372099, 2066),
    ('open_target_quantity', 'numeric(15,3)', 'open_target_quantity', 'OFZMG', 'Open Target Quantity', 372099, 2066),
    ('quantity_released_to_date', 'numeric(15,3)', 'quantity_released_to_date', 'KTMGR', 'Qty Released to Date', 372099, 2066),
    ('validity_period_start_date', 'date', 'validity_period_start_date', 'KDATB', 'Validity Per. Start', 0, 0),
    ('validity_period_end_date', 'date', 'validity_period_end_date', 'KDATE', 'Validity Period End', 0, 0),
    ('quotation_deadline_date', 'date', 'quotation_deadline_date', 'AGDAT', 'Quotation Deadline', 0, 0),
    ('rfq_status', 'varchar(4)', 'rfq_status', 'STATU', 'RFQ status', 0, 0),
    ('collective_number', 'varchar(12)', 'collective_number', 'SUBMI', 'Collective Number', 37847, 4),
    ('number_of_positions', 'integer', 'number_of_positions', 'AZPOS', 'No. of Positions', 372099, 2066),
    ('control_indicator', 'varchar(2)', 'control_indicator', 'BSAKZ', 'Control indicator', 24, 0),
    ('purchasing_info_record', 'varchar(10)', 'purchasing_info_record', 'INFNR', 'Purchasing Info Rec.', 2276, 0),
    ('account_assignment_sequence_number', 'integer', 'account_assignment_sequence_number', 'ZEKKN', 'Seq. No. of Account Assgt', 372099, 2066),
    ('package_number', 'integer', 'package_number', 'PACKNO', 'Package number', 7346, 0),
    ('release_group', 'varchar(4)', 'release_group', 'FRGGR', 'Release group', 171, 0),
    ('release_strategy', 'varchar(4)', 'release_strategy', 'FRGSX', 'Release Strategy', 171, 0),
    ('release_status', 'varchar(8)', 'release_status', 'FRGZU', 'Release status', 165, 0),
    ('release_indicator', 'varchar(2)', 'release_indicator', 'FRGKE', 'Release indicator', 171, 0),
    ('issuing_storage_location', 'varchar(4)', 'issuing_storage_location', 'RESLO', 'Issuing Storage Loc.', 11, 0),
    ('vendor_name', 'varchar(64)', 'vendor_account_name', 'VENDOR_NAME', 'Name of Vendor', 372099, 2066),
    ('tax_code', 'varchar(2)', 'tax_code', 'MWSKZ', 'Tax code', 342484, 587),
    ('tax_jurisdiction_code', 'varchar(16)', 'tax_jurisdiction_code', 'TXJCD', 'Tax Jurisdiction', 48834, 0),
    ('incomplete_indicator', 'varchar(2)', 'incomplete_indicator', 'MEMORY', 'Incomplete', 0, 0),
    ('notified_quantity', 'numeric(15,3)', 'notified_quantity', 'LAMNG', 'Notified Quantity', 372099, 2066),
    ('stock_segment', 'varchar(16)', 'stock_segment', 'SGT_SCAT', 'Stock Segment', 0, 0),
    ('requirement_segment', 'varchar(16)', 'requirement_segment', 'SGT_RCAT', 'Requirement Segment', 0, 0),
    ('configurable_item_number', 'varchar(10)', 'configurable_item_number', 'EXLIN', 'Configurable Item Number', 0, 0),
    ('external_sort_number', 'integer', 'external_sort_number', 'EXSNR', 'External Sort Number', 0, 0),
    ('external_hierarchy_category', 'varchar(4)', 'external_hierarchy_category', 'EHTYP', 'Ext.Hierarchy Category', 0, 0),
    ('requirement_urgency', 'integer', 'requirement_urgency', 'PRIO_URG', 'Requirement Urgency', 0, 0),
    ('requirement_priority', 'integer', 'requirement_priority', 'PRIO_REQ', 'Reqmt Priority', 0, 0),
    ('smart_number', 'varchar(40)', 'smart_number', 'LONGNUM', 'Smart Number', 0, 0),
    ('account_assignment_quantity', 'numeric(15,3)', 'account_assignment_quantity', 'KNTMG', 'Acc. assgt quantity', 372099, 2066),
    ('sales_document_number', 'varchar(10)', 'sales_document_number', 'VBELN', 'SD Document', 6, 0),
    ('sales_document_item', 'integer', 'sales_document_item', 'VBELP', 'Item (SD)', 6, 0),
    ('schedule_line_number', 'integer', 'schedule_line_number', 'VETEN', 'Schedule Line Number', 0, 0),
    ('network_number', 'varchar(12)', 'network_number', 'NPLNR', 'Network', 0, 0),
    ('operation_activity', 'varchar(8)', 'operation_activity', 'VORNR', 'Operation/Activity', 0, 0),
    ('deletion_indicator_account_assignment', 'varchar(2)', 'deletion_indicator_account_assignment', 'LOEKZ_K', 'Deletion Indicator (account assignment)', 0, 0),
    ('distribution_percentage', 'numeric(5,2)', 'distribution_percentage', 'VPROZ', 'Distribution (%)', 372099, 2066),
    ('gl_account_code', 'varchar(10)', 'gl_account_code', 'SAKTO', 'G/L Account', 372086, 2066),
    ('business_area_code', 'varchar(4)', 'business_area_code', 'GSBER', 'Business Area', 77923, 1515),
    ('controlling_area_code', 'varchar(4)', 'controlling_area_code', 'KOKRS', 'Controlling Area', 372099, 2066),
    ('profitability_segment_number', 'integer', 'profitability_segment_number', 'PAOBJNR', 'Profitab. Segmt No.', 0, 0),
    ('routing_number', 'integer', 'routing_number', 'AUFPL', 'Opertn task list no.', 0, 0),
    ('real_estate_key', 'varchar(12)', 'real_estate_key', 'IMKEY', 'Real Estate Key', 0, 0),
    ('counter_routing', 'integer', 'counter_routing', 'APLZL', 'Counter', 0, 0),
    ('partner', 'varchar(12)', 'partner', 'VPTNR', 'Partner', 0, 0),
    ('commitment_item', 'varchar(16)', 'commitment_item', 'FIPOS', 'Commitment Item', 0, 0),
    ('recovery_indicator', 'varchar(4)', 'recovery_indicator', 'RECID', 'Recovery Indicator', 0, 0),
    ('funds_center', 'varchar(16)', 'funds_center', 'FISTL', 'Funds Center', 0, 0),
    ('fund', 'varchar(12)', 'fund', 'GEBER', 'Fund', 0, 0),
    ('grant_number', 'varchar(20)', 'grant_number', 'GRANT_NBR', 'Grant', 0, 0),
    ('functional_area', 'varchar(16)', 'functional_area', 'FKBER', 'Functional Area', 0, 0),
    ('reference_date', 'date', 'reference_date', 'DABRZ', 'Reference Date', 0, 0),
    ('routing_number_order', 'integer', 'routing_number_order', 'AUFPL_ORD', 'Opertn task list no. (order)', 0, 0),
    ('counter_routing_order', 'integer', 'counter_routing_order', 'APLZL_ORD', 'Counter (order)', 0, 0),
    ('non_deductible_amount', 'numeric(23,2)', 'non_deductible_amount', 'NAVNW', 'Non-deductible', 372099, 2066),
    ('activity_type', 'varchar(8)', 'activity_type', 'LSTAR', 'Activity Type', 0, 0),
    ('business_process', 'varchar(12)', 'business_process', 'PRZNR', 'Business Process', 0, 0),
    ('earmarked_funds', 'varchar(12)', 'earmarked_funds', 'KBLNR', 'Earmarked Funds', 0, 0),
    ('document_item', 'integer', 'document_item', 'KBLPOS', 'Document item', 0, 0),
    ('business_entity', 'varchar(12)', 'business_entity', 'SWENR', 'Business Entity', 0, 0),
    ('building', 'varchar(12)', 'building', 'SGENR', 'Building', 0, 0),
    ('service_charge_key', 'varchar(8)', 'service_charge_key', 'SNKSL', 'Service Charge Key', 0, 0),
    ('settlement_unit', 'varchar(8)', 'settlement_unit', 'SEMPSL', 'Settlement Unit', 0, 0),
    ('management_contract', 'varchar(16)', 'management_contract', 'SVWNR', 'Management Contract', 0, 0),
    ('contract_number', 'varchar(16)', 'contract_number', 'RECNNR', 'Contract Number', 0, 0),
    ('correction_items', 'varchar(10)', 'correction_items', 'SBERI', 'Correction items', 0, 0),
    ('correction_object', 'varchar(16)', 'correction_object', 'TCNO', 'Correction Object', 0, 0),
    ('wbs_element_code', 'varchar(24)', 'wbs_element_code', 'PSP_PNR', 'WBS element (external)', 362918, 2065),
    ('change_id', 'varchar(2)', 'change_id', 'SRV_UPDKZ', 'Change ID', 0, 0),
    ('budget_period', 'varchar(10)', 'budget_period', 'BUDGET_PD', 'Budget Period', 0, 0),
    ('source_document_currency_code', 'varchar(3)', 'source_document_currency_code', '-', '', -1, -1),
    ('source_sap_system', 'varchar(16)', 'source_system', '-', '', -1, -1),
    ('source_project_group', 'varchar(16)', 'source_project_group', '-', '', -1, -1),
    ('source_file_name', 'varchar(64)', 'source_file', '-', '', -1, -1),
    ('source_row_number', 'integer', 'source_row_no', '-', '', -1, -1),
)

BASES: Final[tuple[str, ...]] = (
    "SAP_ITEM_NET_VALUE",
    "CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT",
    "NOT_CALCULATED_NO_PRICE_UNIT",
    "NOT_CALCULATED_PRICE_UNIT_DIFFERS",
    "NOT_CALCULATED_MISSING_INPUT",
    "COUNTED_ON_ANOTHER_ROW_OF_ITEM",
)

_SPINE: Final = """
    fact_id               bigserial PRIMARY KEY,
    t_code                varchar(20)  NOT NULL CHECK (t_code = 'ME2J'),
    source_system         varchar(20)  NOT NULL,
    company_code          varchar(4)   NOT NULL,
    dataset_version_id    varchar(64)  NOT NULL,
    import_run_id         varchar(64)  NOT NULL,
    source_file_id        varchar(128) NOT NULL,
    mapping_version       varchar(64)  NOT NULL,
    source_record_number  bigint       NOT NULL CHECK (source_record_number > 0),
    created_at            timestamptz  NOT NULL DEFAULT now()
"""

EVIDENCE_COMMENT: Final[dict[str, str]] = {
    "source_document_currency_code": (
        "PACKAGE EVIDENCE, not SAP data: the currency code as delivered (RMB kept where "
        "document_currency_code holds CNY, Q19)."
    ),
    "source_sap_system": "PACKAGE EVIDENCE, not SAP data: the package's SAP system label.",
    "source_project_group": "PACKAGE EVIDENCE, not SAP data: the 6400 extraction batch (project group).",
    "source_file_name": "PACKAGE EVIDENCE, not SAP data: the original extract file this row came from.",
    "source_row_number": "PACKAGE EVIDENCE, not SAP data: the 1-based data row in that file.",
}

DERIVED_COMMENT: Final[dict[str, str]] = {
    "counted_item_net_value_amount": (
        "DERIVED, NOT SOURCED (rule of revision 0068). The item's net value, stored on ONE "
        "row per item (its first account-assignment row) so a sum never counts a split item "
        "twice: round(order quantity x net price / price unit, 2); NULL where it cannot be "
        "calculated (see the basis). ME2J's totals sum it."
    ),
    "counted_item_net_value_basis": (
        "DERIVED, NOT SOURCED (rule of revision 0068): how counted_item_net_value_amount was "
        "obtained, or why it is NULL."
    ),
    "vendor_code_and_name": (
        "DERIVED, NOT SOURCED (rule of revision 0069): vendor_or_supplying_plant, verbatim, "
        "when it shows a vendor; NULL when it shows a supplying plant."
    ),
    "supplying_plant_code_and_name": (
        "DERIVED, NOT SOURCED (rule of revision 0069): vendor_or_supplying_plant, verbatim, "
        "when it shows a supplying plant (4-digit plant code then name); NULL otherwise."
    ),
}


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
    domain = ", ".join(_literal(b) for b in BASES)
    op.execute(
        f"CREATE TABLE {Q} (\n{_SPINE},\n{body},\n"
        "    counted_item_net_value_amount numeric(23,2),\n"
        "    counted_item_net_value_basis varchar(48),\n"
        "    vendor_code_and_name varchar(64),\n"
        "    supplying_plant_code_and_name varchar(64),\n"
        f"    CONSTRAINT me2j_currency_iso CHECK (document_currency_code IS NULL "
        "OR document_currency_code ~ '^[A-Z]{3}$'),\n"
        f"    CONSTRAINT me2j_counted_basis_domain CHECK (counted_item_net_value_basis IN ({domain})),\n"
        "    CONSTRAINT me2j_counted_value_matches_basis CHECK ("
        "(counted_item_net_value_amount IS NOT NULL) = (counted_item_net_value_basis IN "
        "('SAP_ITEM_NET_VALUE', 'CALCULATED_QUANTITY_X_PRICE_PER_PRICE_UNIT'))),\n"
        "    CONSTRAINT me2j_vendor_or_plant_not_both CHECK ("
        "num_nonnulls(vendor_code_and_name, supplying_plant_code_and_name) <= 1)\n)"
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
               "(t_code, company_code, purchase_order_date, fact_id)")
    op.execute(f"CREATE INDEX {TABLE}_document ON {Q} "
               "(t_code, company_code, purchasing_document_number)")
    op.execute(f"CREATE INDEX {TABLE}_run ON {Q} (import_run_id)")
    op.execute(f"CREATE INDEX {TABLE}_version ON {Q} (dataset_version_id)")
    business = sum(1 for c in COLUMNS if c[3] != "-")
    op.execute(f"COMMENT ON TABLE {Q} IS " + _literal(
        f"SAP T-Code ME2J - purchasing documents per project, companies 6400 and 1885. "
        f"Built by revision 0070 from the ME2J processed package (Data/ME2J): {business} "
        f"SAP business columns, {len(COLUMNS) - business} evidence columns and 4 derived "
        "columns. Read-only historical data."
    ))
    op.execute(f"COMMENT ON COLUMN {Q}.company_code IS " + _literal(
        "The ME2J package's company_code (6400 or 1885). The dataset scope filters on it."
    ))
    for name, _type, _pkg, sap, heading, p64, p18 in COLUMNS:
        if sap == "-":
            text = EVIDENCE_COMMENT[name]
        else:
            text = (f"SAP field {sap}. {heading}. Populated rows in the package: "
                    f"6400 {p64:,}, 1885 {p18:,}.")
        op.execute(f"COMMENT ON COLUMN {Q}.{name} IS {_literal(text)}")
    for name, text in DERIVED_COMMENT.items():
        op.execute(f"COMMENT ON COLUMN {Q}.{name} IS {_literal(text)}")


def downgrade() -> None:
    _refuse_if_any_rows()
    op.execute(f"DROP TABLE {Q}")
