"""Create materials_management.me2m from the ME2M processed package.

Revision ID: 0071
Revises: 0070

Owner 2026-12-09: *"next me2m"* (selection criteria as ME2N's). Plan D1: one typed
table per T-Code, named after the T-Code, in its module schema.

ME2M's 68 layout columns take ME2N's / ME2K's English name and type for the same SAP
field; 49 EKKO/EKPO columns take the names approved for ME2K; the other 495
EKKO/EKPO fields (no approved name) are stored verbatim in
`unnamed_source_fields_json`, never as columns (Q17). Package evidence columns, the
package's per-item schedule-line summary and `record_source` (ME2M item, or contract
item SAP's ME2M did not list) are kept. The vendor / supplying-plant split of
revision 0069 exists from the start with the same CHECK. See
`app.datasets.me2m_package`.

`purchasing.me2m_*` were never created here; nothing else changes.

RLS ENABLED and FORCED, the published-only SELECT policy, the INSERT policy, the
fence trigger, the grants and a t_code CHECK, exactly as `me2j`.

Reversibility: REVERSIBLE while empty. The downgrade drops the table and REFUSES if
it holds a row.

Large-table impact: NONE. The table is new.
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None

SCHEMA: Final = "materials_management"
TABLE: Final = "me2m"
Q: Final = f"{SCHEMA}.{TABLE}"

#: ⚠ The same literal is in app/datasets/me2m_package.py; a test asserts equality.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int, int], ...]] = (
    ('purchase_order_date', 'date', 'purchase_order_date', 'BEDAT', 'Document Date', 1965021, 8719),
    ('purchasing_document_number', 'varchar(10)', 'purchasing_document_number', 'EBELN', 'Purchasing Doc.', 1965021, 8719),
    ('purchasing_document_item', 'integer', 'purchasing_document_item', 'EBELP', 'Item', 1965021, 8719),
    ('material_code', 'varchar(18)', 'material_code', 'EMATN', 'Material', 1257115, 5013),
    ('item_short_text', 'varchar(64)', 'item_short_text', 'TXZ01', 'Short Text', 1964231, 8719),
    ('order_quantity', 'numeric(15,3)', 'order_quantity', 'MENGE', 'PO Quantity', 1920461, 8719),
    ('quantity_still_to_deliver', 'numeric(15,3)', 'quantity_still_to_deliver', 'MGLIEF', 'Still to deliv.', 1920450, 8719),
    ('quantity_still_to_invoice', 'numeric(15,3)', 'quantity_still_to_invoice', 'MGINV', 'Still to be invoiced', 1920450, 8719),
    ('order_unit_of_measure', 'varchar(4)', 'order_unit_of_measure', 'MEINS', 'Order Unit', 1920448, 8719),
    ('plant_code', 'varchar(4)', 'plant_code', 'WERKS', 'Plant', 1926331, 8719),
    ('material_group_code', 'varchar(10)', 'material_group_code', 'MATKL', 'Material Group', 1920448, 8719),
    ('outline_agreement_number', 'varchar(10)', 'outline_agreement_number', 'KONNR', 'Agreement', 59027, 0),
    ('vendor_name', 'varchar(64)', 'vendor_account_name', 'VENDOR_NAME', 'Vendor', 1920454, 8719),
    ('storage_location_code', 'varchar(4)', 'storage_location_code', 'LGORT', 'Stor. Location', 1166473, 4981),
    ('purchasing_group_code', 'varchar(4)', 'purchasing_group_code', 'EKGRP', 'Purch. Group', 1920523, 8719),
    ('net_price_amount', 'numeric(23,2)', 'net_price_amount', 'NETPR', 'Net price', 1920502, 8719),
    ('document_currency_code', 'varchar(3)', 'document_currency_code', 'WAERS', 'Currency', 1965000, 8719),
    ('price_unit', 'integer', 'price_unit', 'PEINH', 'Price Unit', 1920523, 8719),
    ('purchasing_document_type', 'varchar(4)', 'purchasing_document_type', 'BSART', 'Document Type', 1920523, 8719),
    ('purchasing_document_category', 'varchar(2)', 'purchasing_document_category', 'BSTYP', 'Doc. Category', 1920523, 8719),
    ('vendor_or_supplying_plant', 'varchar(64)', 'vendor_or_supplying_plant', 'SUPERFIELD', 'Vendor/suppl. plant', 1920454, 8719),
    ('purchasing_organization_code', 'varchar(4)', 'purchasing_organization_code', 'EKORG', 'Purchasing Org.', 1920523, 8719),
    ('purchase_order_history_icon', 'varchar(20)', 'purchase_order_history_icon', 'ICON_PO_HIST', 'POH/release docu.', 0, 0),
    ('deletion_indicator_item', 'varchar(2)', 'deletion_indicator_item', 'LOEKZ', 'Deletion Ind.', 359175, 1659),
    ('item_category_purchasing', 'varchar(2)', 'item_category_purchasing', 'PSTYP', 'Item Category (PSTYP)', 1920523, 8719),
    ('item_category_external', 'varchar(2)', 'item_category_external', 'EPSTP', 'Item Category (EPSTP)', 1013440, 793),
    ('account_assignment_category', 'varchar(2)', 'account_assignment_category', 'KNTTP', 'Acct Assgt Cat.', 728430, 3705),
    ('requirement_tracking_number', 'varchar(16)', 'requirement_tracking_number', 'BEDNR', 'Tracking Number', 44221, 0),
    ('quantity_in_stockkeeping_unit', 'numeric(15,3)', 'quantity_in_stockkeeping_unit', 'LAGMG', 'Quantity in SKU', 1272676, 5013),
    ('stockkeeping_unit', 'varchar(4)', 'stockkeeping_unit', 'LMEIN', 'SKU', 1212611, 5013),
    ('principal_agreement_item', 'integer', 'principal_agreement_item', 'KTPNR', 'Agreement Item', 230302, 0),
    ('target_value_header_amount', 'numeric(23,2)', 'target_value_header_amount', 'KTWRT', 'Target Value', 1920502, 8719),
    ('total_open_value_amount', 'numeric(23,2)', 'total_open_value_amount', 'OFZWT', 'Total open value', 1920502, 8719),
    ('open_value_amount', 'numeric(23,2)', 'open_value_amount', 'KTWTO', 'Open value', 1920502, 8719),
    ('released_value_amount', 'numeric(23,2)', 'released_value_amount', 'KTWTR', 'Released value', 1920502, 8719),
    ('target_quantity', 'numeric(15,3)', 'target_quantity', 'KTMNG', 'Target Quantity', 1920450, 8719),
    ('open_target_quantity', 'numeric(15,3)', 'open_target_quantity', 'OFZMG', 'Open Target Qty', 1920450, 8719),
    ('quantity_released_to_date', 'numeric(15,3)', 'quantity_released_to_date', 'KTMGR', 'Release Qty', 1920450, 8719),
    ('validity_period_start_date', 'date', 'validity_period_start_date', 'KDATB', 'Validity Start', 47726, 0),
    ('validity_period_end_date', 'date', 'validity_period_end_date', 'KDATE', 'Validity End', 47723, 0),
    ('value_still_to_deliver', 'numeric(23,2)', 'value_still_to_deliver', 'WTLIEF', 'Still to be deliv.', 1920502, 8719),
    ('value_still_to_invoice', 'numeric(23,2)', 'value_still_to_invoice', 'WTINV', 'Still to be inv.', 1920502, 8719),
    ('quotation_deadline_date', 'date', 'quotation_deadline_date', 'AGDAT', 'Quot. Deadline', 0, 0),
    ('rfq_status', 'varchar(4)', 'rfq_status', 'STATU', 'RFQ status', 0, 0),
    ('collective_number', 'varchar(12)', 'collective_number', 'SUBMI', 'Collective No.', 228229, 14),
    ('number_of_positions', 'integer', 'number_of_positions', 'AZPOS', 'Number', 1920523, 8719),
    ('control_indicator', 'varchar(2)', 'control_indicator', 'BSAKZ', 'Control', 983579, 793),
    ('purchasing_info_record', 'varchar(10)', 'purchasing_info_record', 'INFNR', 'Info Record', 840879, 3160),
    ('package_number', 'integer', 'package_number', 'PACKNO', 'Package number', 182943, 0),
    ('release_group', 'varchar(4)', 'release_group', 'FRGGR', 'Release group', 63790, 0),
    ('release_strategy', 'varchar(4)', 'release_strategy', 'FRGSX', 'Rel. Strategy', 63790, 0),
    ('release_status', 'varchar(8)', 'release_status', 'FRGZU', 'Release status', 62330, 0),
    ('release_indicator', 'varchar(2)', 'release_indicator', 'FRGKE', 'Release ind.', 63790, 0),
    ('issuing_storage_location', 'varchar(4)', 'issuing_storage_location', 'RESLO', 'Iss. Stor. Loc.', 952915, 4862),
    ('order_price_unit', 'varchar(4)', 'order_price_unit', 'BPRME', 'Order Price Un.', 1920459, 8719),
    ('tax_code', 'varchar(2)', 'tax_code', 'MWSKZ', 'Tax code', 1439836, 1420),
    ('tax_jurisdiction_code', 'varchar(16)', 'tax_jurisdiction_code', 'TXJCD', 'Tax Jur.', 138137, 0),
    ('net_order_value_amount', 'numeric(23,2)', 'net_order_value_amount', 'NETWR', 'Net Value', 1920502, 8719),
    ('incomplete_indicator', 'varchar(2)', 'incomplete_indicator', 'MEMORY', 'Incomplete', 6050, 0),
    ('notified_quantity', 'numeric(15,3)', 'notified_quantity', 'LAMNG', 'Notified Qty', 1920450, 8719),
    ('stock_segment', 'varchar(16)', 'stock_segment', 'SGT_SCAT', 'Stock Segment', 0, 0),
    ('requirement_segment', 'varchar(16)', 'requirement_segment', 'SGT_RCAT', 'Reqmnt Segment', 0, 0),
    ('configurable_item_number', 'varchar(10)', 'configurable_item_number', 'EXLIN', 'Configurable ItemNo.', 0, 0),
    ('external_sort_number', 'integer', 'external_sort_number', 'EXSNR', 'External Sort No.', 177075, 0),
    ('external_hierarchy_category', 'varchar(4)', 'external_hierarchy_category', 'EHTYP', 'Ext.Hierarchy Cat.', 0, 0),
    ('requirement_urgency', 'integer', 'requirement_urgency', 'PRIO_URG', 'Requirement Urgency', 177075, 0),
    ('requirement_priority', 'integer', 'requirement_priority', 'PRIO_REQ', 'Reqmt Prio.', 177075, 0),
    ('smart_number', 'varchar(40)', 'smart_number', 'LONGNUM', 'Smart Number', 0, 0),
    ('item_changed_on_date', 'date', 'ekpo_aedat', 'EKPO-AEDAT', 'EKPO-AEDAT', 1964529, 8719),
    ('item_table_short_text', 'varchar(40)', 'ekpo_txz01', 'EKPO-TXZ01', 'EKPO-TXZ01', 1964231, 8719),
    ('vendor_material_number', 'varchar(35)', 'ekpo_idnlf', 'EKPO-IDNLF', 'EKPO-IDNLF', 54472, 21),
    ('item_net_order_value_amount', 'numeric(23,2)', 'ekpo_netwr', 'EKPO-NETWR', 'EKPO-NETWR', 1965021, 8719),
    ('gross_order_value', 'numeric(23,2)', 'ekpo_brtwr', 'EKPO-BRTWR', 'EKPO-BRTWR', 1965021, 8719),
    ('print_price_indicator', 'varchar(1)', 'ekpo_prsdr', 'EKPO-PRSDR', 'EKPO-PRSDR', 980904, 7926),
    ('overdelivery_tolerance_percent', 'numeric(5,1)', 'ekpo_uebto', 'EKPO-UEBTO', 'EKPO-UEBTO', 1965021, 8719),
    ('delivery_completed_indicator', 'varchar(1)', 'ekpo_elikz', 'EKPO-ELIKZ', 'EKPO-ELIKZ', 1474971, 6465),
    ('final_invoice_indicator', 'varchar(1)', 'ekpo_erekz', 'EKPO-EREKZ', 'EKPO-EREKZ', 20659, 90),
    ('consumption_posting_indicator', 'varchar(1)', 'ekpo_kzvbr', 'EKPO-KZVBR', 'EKPO-KZVBR', 716218, 3705),
    ('goods_receipt_indicator', 'varchar(1)', 'ekpo_wepos', 'EKPO-WEPOS', 'EKPO-WEPOS', 1964927, 8719),
    ('invoice_receipt_indicator', 'varchar(1)', 'ekpo_repos', 'EKPO-REPOS', 'EKPO-REPOS', 979974, 7926),
    ('gr_based_invoice_verification_indicator', 'varchar(1)', 'ekpo_webre', 'EKPO-WEBRE', 'EKPO-WEBRE', 969722, 7926),
    ('item_non_deductible_amount', 'numeric(23,2)', 'ekpo_navnw', 'EKPO-NAVNW', 'EKPO-NAVNW', 1965021, 8719),
    ('price_determination_date', 'date', 'ekpo_prdat', 'EKPO-PRDAT', 'EKPO-PRDAT', 1960300, 8719),
    ('effective_value', 'numeric(23,2)', 'ekpo_effwr', 'EKPO-EFFWR', 'EKPO-EFFWR', 1965021, 8719),
    ('affects_commitments_indicator', 'varchar(1)', 'ekpo_xoblr', 'EKPO-XOBLR', 'EKPO-XOBLR', 392781, 3415),
    ('manual_delivery_address_number', 'varchar(10)', 'ekpo_adrnr', 'EKPO-ADRNR', 'EKPO-ADRNR', 415671, 2513),
    ('statistics_update_group', 'varchar(6)', 'ekpo_stafo', 'EKPO-STAFO', 'EKPO-STAFO', 1965021, 8719),
    ('pricing_date_control', 'varchar(1)', 'ekpo_meprf', 'EKPO-MEPRF', 'EKPO-MEPRF', 950922, 7926),
    ('statistical_item_indicator', 'varchar(1)', 'ekpo_stapo', 'EKPO-STAPO', 'EKPO-STAPO', 315649, 1524),
    ('last_transmission_time', 'time', 'ekpo_druhr', 'EKPO-DRUHR', 'EKPO-DRUHR', 1965021, 8719),
    ('subsequent_settlement_relevant_indicator', 'varchar(1)', 'ekpo_ebonf', 'EKPO-EBONF', 'EKPO-EBONF', 972900, 7926),
    ('pricing_subtotal_6', 'numeric(23,2)', 'ekpo_kzwi6', 'EKPO-KZWI6', 'EKPO-KZWI6', 1965021, 8719),
    ('material_usage_code', 'varchar(1)', 'ekpo_j_1bmatuse', 'EKPO-J_1BMATUSE', 'EKPO-J_1BMATUSE', 456430, 2267),
    ('material_origin_code', 'varchar(1)', 'ekpo_j_1bmatorg', 'EKPO-J_1BMATORG', 'EKPO-J_1BMATORG', 456430, 2267),
    ('material_cfop_category_code', 'varchar(2)', 'ekpo_j_1bindust', 'EKPO-J_1BINDUST', 'EKPO-J_1BINDUST', 456430, 2267),
    ('rebate_basis_1', 'numeric(23,2)', 'ekpo_bonba', 'EKPO-BONBA', 'EKPO-BONBA', 1965021, 8719),
    ('requisitioner_name', 'varchar(12)', 'ekpo_afnam', 'EKPO-AFNAM', 'EKPO-AFNAM', 1302731, 3808),
    ('delivery_time_zone', 'varchar(6)', 'ekpo_tzonrc', 'EKPO-TZONRC', 'EKPO-TZONRC', 1926331, 8719),
    ('shelf_life_period_indicator', 'varchar(1)', 'ekpo_iprkz', 'EKPO-IPRKZ', 'EKPO-IPRKZ', 1965021, 8719),
    ('stock_transfer_posting_logic', 'varchar(1)', 'ekpo_ccomp', 'EKPO-CCOMP', 'EKPO-CCOMP', 1048873, 4917),
    ('created_by_username', 'varchar(12)', 'ekko_ernam', 'EKKO-ERNAM', 'EKKO-ERNAM', 1947511, 8719),
    ('item_number_interval', 'varchar(5)', 'ekko_pincr', 'EKKO-PINCR', 'EKKO-PINCR', 1965021, 8719),
    ('last_item_number', 'varchar(5)', 'ekko_lponr', 'EKKO-LPONR', 'EKKO-LPONR', 1965021, 8719),
    ('vendor_code', 'varchar(10)', 'ekko_lifnr', 'EKKO-LIFNR', 'EKKO-LIFNR', 1903617, 8719),
    ('language_code', 'varchar(2)', 'ekko_spras', 'EKKO-SPRAS', 'EKKO-SPRAS', 1965021, 8719),
    ('payment_terms_code', 'varchar(4)', 'ekko_zterm', 'EKKO-ZTERM', 'EKKO-ZTERM', 1884960, 8715),
    ('cash_discount_days_1', 'numeric(5,0)', 'ekko_zbd1t', 'EKKO-ZBD1T', 'EKKO-ZBD1T', 1965021, 8719),
    ('vendor_reference', 'varchar(12)', 'ekko_ihrez', 'EKKO-IHREZ', 'EKKO-IHREZ', 689682, 3705),
    ('vendor_salesperson', 'varchar(30)', 'ekko_verkf', 'EKKO-VERKF', 'EKKO-VERKF', 162021, 55),
    ('vendor_telephone', 'varchar(16)', 'ekko_telf1', 'EKKO-TELF1', 'EKKO-TELF1', 146307, 46),
    ('supplying_plant_code', 'varchar(4)', 'ekko_reswk', 'EKKO-RESWK', 'EKKO-RESWK', 1048931, 4917),
    ('pricing_condition_record_number', 'varchar(10)', 'ekko_knumv', 'EKKO-KNUMV', 'EKKO-KNUMV', 895942, 7926),
    ('costing_sheet', 'varchar(6)', 'ekko_kalsm', 'EKKO-KALSM', 'EKKO-KALSM', 981392, 7926),
    ('invoicing_party_code', 'varchar(10)', 'ekko_lifre', 'EKKO-LIFRE', 'EKKO-LIFRE', 905807, 3796),
    ('tax_return_country_code', 'varchar(3)', 'ekko_lands', 'EKKO-LANDS', 'EKKO-LANDS', 1927659, 8719),
    ('vat_registration_country_code', 'varchar(3)', 'ekko_stceg_l', 'EKKO-STCEG_L', 'EKKO-STCEG_L', 1855944, 8719),
    ('processing_status_code', 'varchar(2)', 'ekko_procstat', 'EKKO-PROCSTAT', 'EKKO-PROCSTAT', 1965021, 8719),
    ('schedule_line_count', 'integer', 'eket_schedule_line_count', 'EKET', 'EKET schedule lines', 1920523, 8719),
    ('first_delivery_date', 'date', 'eket_first_delivery_date', 'EKET', 'EKET first delivery date (EINDT)', 1907924, 8719),
    ('last_delivery_date', 'date', 'eket_last_delivery_date', 'EKET', 'EKET last delivery date (EINDT)', 1907924, 8719),
    ('source_document_currency_code', 'varchar(3)', 'source_document_currency_code', '-', '', -1, -1),
    ('record_source', 'varchar(32)', 'record_source', '-', '', -1, -1),
    ('source_file_name', 'text', 'source_file', '-', '', -1, -1),
    ('source_row_number', 'integer', 'source_row_no', '-', '', -1, -1),
    ('unnamed_source_fields_json', 'text', 'source:held', '-', '', -1, -1),
)

_SPINE: Final = """
    fact_id               bigserial PRIMARY KEY,
    t_code                varchar(20)  NOT NULL CHECK (t_code = 'ME2M'),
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
    "record_source": (
        "PACKAGE EVIDENCE: 'me2m_item' = a line SAP's ME2M listed; "
        "'contract_item_not_in_me2m' = a contract item (category K) ME2M did not list, "
        "supplied by the package from EKKO/EKPO. The ME2M report shows me2m_item only."
    ),
    "source_file_name": "PACKAGE EVIDENCE, not SAP data: the original extract file this row came from.",
    "source_row_number": "PACKAGE EVIDENCE, not SAP data: the 1-based data row in that file.",
    "unnamed_source_fields_json": (
        "PROVENANCE, not application-facing: the EKKO/EKPO fields with no approved English "
        "name, verbatim as delivered, keyed by SAP table-field, only where non-empty (Q17)."
    ),
}

DERIVED_COMMENT: Final[dict[str, str]] = {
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
    op.execute(
        f"CREATE TABLE {Q} (\n{_SPINE},\n{body},\n"
        "    vendor_code_and_name varchar(64),\n"
        "    supplying_plant_code_and_name varchar(64),\n"
        "    CONSTRAINT me2m_currency_iso CHECK (document_currency_code IS NULL "
        "OR document_currency_code ~ '^[A-Z]{3}$'),\n"
        "    CONSTRAINT me2m_record_source_domain CHECK (record_source IN "
        "('me2m_item', 'contract_item_not_in_me2m')),\n"
        "    CONSTRAINT me2m_vendor_or_plant_not_both CHECK ("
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
               "(t_code, company_code, record_source, purchase_order_date, fact_id)")
    op.execute(f"CREATE INDEX {TABLE}_document ON {Q} "
               "(t_code, company_code, purchasing_document_number)")
    op.execute(f"CREATE INDEX {TABLE}_run ON {Q} (import_run_id)")
    op.execute(f"CREATE INDEX {TABLE}_version ON {Q} (dataset_version_id)")
    business = sum(1 for c in COLUMNS if c[3] not in ("-", "EKET"))
    op.execute(f"COMMENT ON TABLE {Q} IS " + _literal(
        f"SAP T-Code ME2M - purchasing documents by material, companies 6400 and 1885. "
        f"Built by revision 0071 from the ME2M processed package (Data/ME2M): {business} "
        "SAP business columns, the package's schedule-line summary, evidence columns, the "
        "held EKKO/EKPO fields as JSON and 2 derived columns. Read-only historical data."
    ))
    op.execute(f"COMMENT ON COLUMN {Q}.company_code IS " + _literal(
        "The ME2M package's company_code (6400 or 1885). The dataset scope filters on it."
    ))
    for name, _type, _pkg, sap, heading, p64, p18 in COLUMNS:
        if sap == "-":
            text = EVIDENCE_COMMENT[name]
        elif sap == "EKET":
            text = (f"PACKAGE-DERIVED from the EKET schedule lines of the item: {heading}. "
                    f"Populated rows: 6400 {p64:,}, 1885 {p18:,}.")
        else:
            text = (f"SAP field {sap}. {heading}. Populated rows in the package: "
                    f"6400 {p64:,} (incl. contract items), 1885 {p18:,}.")
        op.execute(f"COMMENT ON COLUMN {Q}.{name} IS {_literal(text)}")
    for name, text in DERIVED_COMMENT.items():
        op.execute(f"COMMENT ON COLUMN {Q}.{name} IS {_literal(text)}")


def downgrade() -> None:
    _refuse_if_any_rows()
    op.execute(f"DROP TABLE {Q}")
