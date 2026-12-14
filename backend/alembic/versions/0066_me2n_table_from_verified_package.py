"""Rebuild materials_management.me2n from the CLEARED ME2N package dictionary.

Revision ID: 0066
Revises: 0065

Owner 2026-12-09: *"me2n start import"*, choosing **"Rebuild like FI"** and **"One
column"** for the date: the package delivers ONE document date per row (SAP field
BEDAT), stored here as `purchase_order_date`, the Q27-approved name for BEDAT.

WHY REBUILD
-----------
The table was created for the deleted old ME2N chain, from the raw 6400 layout:
BLDAT and BEDAT as two columns, rejected dates stored NULL with a flag, the RMB
source code in `document_currency_code`, and every code as text. The verified
package (`Data/ME2N`, cleared 2026-12-09, sha256 d1590f43...) has a different,
typed layout: no BLDAT (byte-identical to BEDAT in all 1,198,981 6400 rows), one
KDATE year corrected with the raw value kept, RMB stored as CNY with RMB kept as
evidence (Q19), and evidence columns the old table has no place for. This is the
same step revision 0061 took for FBL1N/FBL3N/FBL5N.

NAMES AND TYPES
---------------
Each SAP field keeps the English name the ME2N screen already used for it (Q17;
owner 2026-12-09: registry names apply to every T-Code, not the package's names).
Types are the package's, profiled over all 1,207,700 rows on 2026-12-09 (0 type
violations, 0 leading zeros, 0 stray whitespace), except that the eight monetary
columns are numeric(23,2), the application standard; widening is lossless.

NOT STORED: the package's `id` and `created_at`, and ICON_PO_HIST (ALV icon,
empty in every row). Package `source_company_code` fills the spine `company_code`
and is also kept as evidence.

The table keeps everything that protects it: RLS ENABLED and FORCED, the same
published-only SELECT policy and INSERT policy as 0063, the fence trigger, the
grants, and a t_code CHECK.

Reversibility: REVERSIBLE while empty. Both directions REFUSE if the table holds a
row. The downgrade recreates the table exactly as `pg_dump -s` printed it from
production immediately before this revision.

Large-table impact: NONE. The table is empty; the upgrade checks.
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0066"
down_revision = "0065"
branch_labels = None
depends_on = None

SCHEMA: Final = "materials_management"
TABLE: Final = "me2n"
Q: Final = f"{SCHEMA}.{TABLE}"

#: (table column, type, package column, SAP field or "-", 6400 heading,
#:  populated rows 6400, populated rows 1885). Evidence columns carry "-" and -1.
#: ⚠ The same literal is in app/datasets/me2n_package.py; a test asserts equality.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int, int], ...]] = (
    ('purchase_order_date', 'date', 'document_date', 'BEDAT', 'Document Date', 1198981, 8719),
    ('purchasing_document_number', 'varchar(10)', 'purchasing_document_number', 'EBELN', 'Purchasing Document', 1198981, 8719),
    ('purchasing_document_item', 'integer', 'purchasing_document_item_number', 'EBELP', 'Item', 1198981, 8719),
    ('plant_code', 'varchar(4)', 'plant_code', 'WERKS', 'Plant', 1198952, 8719),
    ('vendor_or_supplying_plant', 'varchar(64)', 'vendor_or_supplying_plant', 'SUPERFIELD', 'Vendor/supplying plant', 1198962, 8719),
    ('vendor_name', 'varchar(64)', 'vendor_display_name', 'VENDOR_NAME', 'Name of Vendor', 1198962, 8719),
    ('material_code', 'varchar(18)', 'material_number', 'EMATN', 'Material', 645142, 5013),
    ('item_short_text', 'varchar(64)', 'item_short_text', 'TXZ01', 'Short Text', 1198671, 8719),
    ('material_group_code', 'varchar(10)', 'material_group_code', 'MATKL', 'Material Group', 1198981, 8719),
    ('deletion_indicator_item', 'varchar(2)', 'deletion_indicator', 'LOEKZ', 'Deletion Indicator', 10029, 1659),
    ('purchasing_document_type', 'varchar(4)', 'purchasing_document_type_code', 'BSART', 'Purchasing Doc. Type', 1198981, 8719),
    ('purchasing_document_category', 'varchar(2)', 'purchasing_document_category_code', 'BSTYP', 'Purch. Doc. Category', 1198981, 8719),
    ('purchasing_organization_code', 'varchar(4)', 'purchasing_organization_code', 'EKORG', 'Purch. Organization', 1198981, 8719),
    ('purchasing_group_code', 'varchar(4)', 'purchasing_group_code', 'EKGRP', 'Purchasing Group', 1198981, 8719),
    ('account_assignment_category', 'varchar(2)', 'account_assignment_category_code', 'KNTTP', 'Acct Assignment Cat.', 569680, 3705),
    ('storage_location_code', 'varchar(4)', 'storage_location_code', 'LGORT', 'Storage Location', 612134, 4981),
    ('issuing_storage_location', 'varchar(4)', 'issuing_storage_location_code', 'RESLO', 'Issuing Storage Loc.', 467873, 4862),
    ('order_quantity', 'numeric(15,3)', 'order_quantity', 'MENGE', 'Order Quantity', 1198981, 8719),
    ('order_unit_of_measure', 'varchar(4)', 'order_unit_of_measure_code', 'MEINS', 'Order Unit', 1198981, 8719),
    ('quantity_in_stockkeeping_unit', 'numeric(15,3)', 'stockkeeping_unit_quantity', 'LAGMG', 'Quantity in SKU', 1198981, 5013),
    ('stockkeeping_unit', 'varchar(4)', 'stockkeeping_unit_code', 'LMEIN', 'Stockkeeping unit', 645142, 5013),
    ('net_price_amount', 'numeric(23,2)', 'net_unit_price', 'NETPR', 'Net Price', 1198981, 8719),
    ('price_unit', 'integer', 'price_unit_quantity', 'PEINH', 'Price Unit', 1198981, 8719),
    ('order_price_unit', 'varchar(4)', 'order_price_unit_code', 'BPRME', 'Order Price Unit', 1198981, 8719),
    ('net_order_value_amount', 'numeric(23,2)', 'net_order_value', 'NETWR', 'Net Order Value', 1198981, 8719),
    ('document_currency_code', 'varchar(3)', 'currency_code', 'WAERS', 'Currency', 1198962, 8719),
    ('quantity_still_to_deliver', 'numeric(15,3)', 'still_to_deliver_quantity', 'MGLIEF', 'Still to be delivered (qty)', 1198981, 8719),
    ('quantity_still_to_invoice', 'numeric(15,3)', 'still_to_invoice_quantity', 'MGINV', 'Still to be invoiced (qty)', 1198981, 8719),
    ('value_still_to_deliver', 'numeric(23,2)', 'still_to_deliver_value', 'WTLIEF', 'Still to be delivered (value)', 1198981, 8719),
    ('value_still_to_invoice', 'numeric(23,2)', 'still_to_invoice_value', 'WTINV', 'Still to be invoiced (val.)', 1198981, 8719),
    ('item_category_purchasing', 'varchar(2)', 'item_category_internal_code', 'PSTYP', 'Item Category', 1198981, 8719),
    ('item_category_external', 'varchar(2)', 'item_category_external_code', 'EPSTP', 'Item Category', 508339, 793),
    ('requirement_tracking_number', 'varchar(16)', 'requirement_tracking_number', 'BEDNR', 'Req. Tracking Number', 31923, 0),
    ('outline_agreement_number', 'varchar(10)', 'principal_agreement_number', 'KONNR', 'Outline Agreement', 24978, 0),
    ('principal_agreement_item', 'integer', 'principal_agreement_item_number', 'KTPNR', 'Principal Agmt Item', 1198981, 0),
    ('target_value_header_amount', 'numeric(23,2)', 'header_target_value', 'KTWRT', 'Target Val. (Header)', 1198981, 8719),
    ('total_open_value_amount', 'numeric(23,2)', 'total_open_value', 'OFZWT', 'Total open value', 1198981, 8719),
    ('open_value_amount', 'numeric(23,2)', 'open_target_value', 'KTWTO', 'Open value', 1198981, 8719),
    ('released_value_amount', 'numeric(23,2)', 'released_value', 'KTWTR', 'Released value', 1198981, 8719),
    ('target_quantity', 'numeric(15,3)', 'target_quantity', 'KTMNG', 'Target Quantity', 1198981, 8719),
    ('open_target_quantity', 'numeric(15,3)', 'open_target_quantity', 'OFZMG', 'Open Target Quantity', 1198981, 8719),
    ('quantity_released_to_date', 'numeric(15,3)', 'released_quantity', 'KTMGR', 'Qty Released to Date', 1198981, 8719),
    ('validity_period_start_date', 'date', 'validity_period_start_date', 'KDATB', 'Validity Per. Start', 25350, 0),
    ('validity_period_end_date', 'date', 'validity_period_end_date', 'KDATE', 'Validity Period End', 25347, 0),
    ('quotation_deadline_date', 'date', 'quotation_deadline_date', 'AGDAT', 'Quotation Deadline', 0, 0),
    ('rfq_status', 'varchar(4)', 'rfq_status_code', 'STATU', 'RFQ status', 0, 0),
    ('collective_number', 'varchar(12)', 'collective_number', 'SUBMI', 'Collective Number', 186294, 14),
    ('number_of_positions', 'integer', 'number_of_positions', 'AZPOS', 'No. of Positions', 1198981, 8719),
    ('control_indicator', 'varchar(2)', 'control_indicator', 'BSAKZ', 'Control indicator', 485566, 793),
    ('purchasing_info_record', 'varchar(10)', 'purchasing_info_record_number', 'INFNR', 'Purchasing Info Rec.', 420089, 3160),
    ('package_number', 'integer', 'service_package_number', 'PACKNO', 'Package number', 1198981, 0),
    ('release_group', 'varchar(4)', 'release_group_code', 'FRGGR', 'Release group', 53792, 0),
    ('release_strategy', 'varchar(4)', 'release_strategy_code', 'FRGSX', 'Release Strategy', 53792, 0),
    ('release_indicator', 'varchar(2)', 'release_indicator', 'FRGKE', 'Release indicator', 53792, 0),
    ('release_state', 'varchar(8)', 'release_status_code', 'FRGZU', 'Release State', 52733, 0),
    ('tax_code', 'varchar(2)', 'tax_code', 'MWSKZ', 'Tax code', 893441, 1420),
    ('tax_jurisdiction_code', 'varchar(16)', 'tax_jurisdiction_code', 'TXJCD', 'Tax Jurisdiction', 119271, 0),
    ('incomplete_indicator', 'varchar(2)', 'incomplete_document_indicator', 'MEMORY', 'Incomplete', 4790, 0),
    ('notified_quantity', 'numeric(15,3)', 'notified_quantity', 'LAMNG', 'Notified Quantity', 1198981, 8719),
    ('stock_segment', 'varchar(16)', 'stock_segment_code', 'SGT_SCAT', 'Stock Segment', 0, 0),
    ('requirement_segment', 'varchar(16)', 'requirement_segment_code', 'SGT_RCAT', 'Requirement Segment', 0, 0),
    ('configurable_item_number', 'varchar(10)', 'configurable_item_number', 'EXLIN', 'Configurable Item Number', 0, 0),
    ('external_sort_number', 'integer', 'external_sort_number', 'EXSNR', 'External Sort Number', 1198981, 0),
    ('external_hierarchy_category', 'varchar(4)', 'external_hierarchy_category', 'EHTYP', 'Ext.Hierarchy Category', 0, 0),
    ('requirement_urgency', 'integer', 'requirement_urgency_code', 'PRIO_URG', 'Requirement Urgency', 1198981, 0),
    ('requirement_priority', 'integer', 'requirement_priority_code', 'PRIO_REQ', 'Reqmt Priority', 1198981, 0),
    ('smart_number', 'varchar(40)', 'smart_item_number', 'LONGNUM', 'Smart Number', 0, 0),
    ('source_company_code', 'varchar(4)', 'source_company_code', '-', '', -1, -1),
    ('source_file_name', 'varchar(128)', 'source_file_name', '-', '', -1, -1),
    ('source_row_number', 'integer', 'source_row_number', '-', '', -1, -1),
    ('source_document_currency_code', 'varchar(3)', 'source_currency_code', '-', '', -1, -1),
    ('anomalous_date_fields_json', 'text', 'anomalous_date_fields_json', '-', '', -1, -1),
    ('data_quality_notes', 'varchar(256)', 'data_quality_notes', '-', '', -1, -1),
)

EVIDENCE_COMMENT: Final[dict[str, str]] = {
    "source_company_code": "PACKAGE EVIDENCE, not SAP data: the extract (company) this row came from.",
    "source_file_name": "PACKAGE EVIDENCE, not SAP data: the delivered extract file this row came from.",
    "source_row_number": (
        "PACKAGE EVIDENCE, not SAP data: for 1885, SAP's own ALV export line (Source_Line, "
        "8,719 of 8,719 verified); for 6400, the 1-based record number in the delivered file."
    ),
    "source_document_currency_code": (
        "PACKAGE EVIDENCE, not SAP data: the currency code as delivered, where it was "
        "normalised (RMB -> CNY, Q19; 367 rows)."
    ),
    "anomalous_date_fields_json": (
        "PACKAGE EVIDENCE, not SAP data: the verbatim source value of every anomalous date "
        "cell in this row, keyed by SAP field, whether year-corrected or kept (5 rows)."
    ),
    "data_quality_notes": "PACKAGE EVIDENCE, not SAP data: the package data-quality note for this row.",
}

_SPINE: Final = """
    fact_id               bigserial PRIMARY KEY,
    t_code                varchar(20)  NOT NULL CHECK (t_code = 'ME2N'),
    source_system         varchar(20)  NOT NULL,
    company_code          varchar(4)   NOT NULL,
    dataset_version_id    varchar(64)  NOT NULL,
    import_run_id         varchar(64)  NOT NULL,
    source_file_id        varchar(128) NOT NULL,
    mapping_version       varchar(64)  NOT NULL,
    source_record_number  bigint       NOT NULL CHECK (source_record_number > 0),
    created_at            timestamptz  NOT NULL DEFAULT now()
"""


def _refuse_if_any_rows() -> None:
    op.execute(
        """
        DO $$
        DECLARE n bigint;
        BEGIN
            SELECT count(*) INTO n FROM materials_management.me2n;
            IF n > 0 THEN
                RAISE EXCEPTION
                    'refusing to rebuild materials_management.me2n: it holds % rows of '
                    'archived SAP records', n USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """
    )


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def upgrade() -> None:
    _refuse_if_any_rows()
    op.execute(f"DROP TABLE {Q}")
    body = ",\n".join(f"    {c[0]} {c[1]}" for c in COLUMNS)
    op.execute(f"CREATE TABLE {Q} (\n{_SPINE},\n{body},\n"
               "    CONSTRAINT me2n_currency_iso CHECK (document_currency_code IS NULL "
               "OR document_currency_code ~ '^[A-Z]{3}$')\n)")
    op.execute(f"ALTER TABLE {Q} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {Q} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY me2n_insert ON {Q} FOR INSERT WITH CHECK (true)")
    op.execute(
        f"CREATE POLICY me2n_published ON {Q} FOR SELECT USING (dataset_version_id IN ("  # noqa: S608 - fixed constant names only
        "SELECT dataset_version.dataset_version_id FROM sap_config.dataset_version "
        "WHERE dataset_version.state = 'PUBLISHED'))"
    )
    op.execute(f"GRANT SELECT ON {Q} TO sap_app, sap_reporting")
    op.execute(f"GRANT SELECT, INSERT ON {Q} TO sap_worker")
    op.execute(f"GRANT SELECT, USAGE ON SEQUENCE {SCHEMA}.me2n_fact_id_seq TO sap_worker")
    op.execute(
        f"CREATE TRIGGER trg_fence_me2n BEFORE INSERT OR UPDATE ON {Q} FOR EACH ROW "
        "EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column')"
    )
    # The grid's keyset is (base date, fact_id) inside (t_code, company_code).
    op.execute(f"CREATE INDEX me2n_scope ON {Q} (t_code, company_code, purchase_order_date, fact_id)")
    op.execute(f"CREATE INDEX me2n_document ON {Q} (t_code, company_code, purchasing_document_number)")
    op.execute(f"CREATE INDEX me2n_material ON {Q} (t_code, company_code, material_code)")
    op.execute(f"CREATE INDEX me2n_vendor ON {Q} (t_code, company_code, vendor_or_supplying_plant)")
    op.execute(f"CREATE INDEX me2n_run ON {Q} (import_run_id)")
    op.execute(f"CREATE INDEX me2n_version ON {Q} (dataset_version_id)")
    business = sum(1 for c in COLUMNS if c[3] != "-")
    op.execute(
        f"COMMENT ON TABLE {Q} IS " + _literal(
            "SAP T-Code ME2N - one table per T-Code; companies 6400 and 1885 are rows. Built by "
            "revision 0066 from the verified package dictionary Data/ME2N/metadata/me2n_columns.csv: "
            f"{business} SAP business columns plus {len(COLUMNS) - business} package evidence columns. "
            "Read-only historical data."
        )
    )
    op.execute(
        f"COMMENT ON COLUMN {Q}.company_code IS "
        + _literal("The ME2N extract's company (6400 or 1885), from the package's source_company_code. "
                   "The dataset scope filters on it.")
    )
    for name, _type, _pkg, sap, heading, p64, p18 in COLUMNS:
        if sap == "-":
            text = EVIDENCE_COMMENT[name]
        else:
            text = (f"SAP field {sap}. {heading}. Populated rows in the verified package: "
                    f"6400 {p64:,}, 1885 {p18:,}.")
            if sap == "BEDAT":
                text += (" The package's one document date. BLDAT was byte-identical to it in "
                         "every 6400 row and is not delivered separately (owner 2026-12-09: one "
                         "column). For 1885 the extract carries one 'Doc. Date' column.")
            if sap == "KDATE":
                text += (" One year corrected by the package (3011 -> 2011, single evidence-"
                         "consistent candidate); raw values in anomalous_date_fields_json. "
                         "9999-12-31 and 2999-12-31 are stored as SAP holds them.")
        op.execute(f"COMMENT ON COLUMN {Q}.{name} IS {_literal(text)}")


def downgrade() -> None:
    _refuse_if_any_rows()
    op.execute(f"DROP TABLE {Q}")
    op.execute(_RESTORE_DDL)


#: `pg_dump -s -t materials_management.me2n` from production immediately before 0066,
#: with only psql meta-commands, SET lines and dump comments removed.
_RESTORE_DDL = r"""
CREATE TABLE materials_management.me2n (
    fact_id bigint NOT NULL,
    t_code character varying(20) NOT NULL,
    source_system character varying(20) NOT NULL,
    company_code character varying(4) NOT NULL,
    release_indicator text,
    release_state text,
    purchasing_document_number text,
    purchasing_document_item text,
    purchasing_document_type text,
    purchasing_document_category text,
    purchasing_group_code text,
    document_date date,
    vendor_or_supplying_plant text,
    purchasing_organization_code text,
    material_code text,
    item_short_text text,
    material_group_code text,
    deletion_indicator_item text,
    item_category text,
    account_assignment_category text,
    plant_code text,
    storage_location_code text,
    order_quantity numeric(15,3),
    order_unit_of_measure text,
    quantity_in_stockkeeping_unit numeric(15,3),
    stockkeeping_unit text,
    net_price_amount numeric(23,2),
    document_currency_code text,
    quantity_still_to_invoice numeric(15,3),
    value_still_to_invoice numeric(23,2),
    quantity_still_to_deliver numeric(15,3),
    value_still_to_deliver numeric(23,2),
    purchase_order_date date,
    net_order_value_amount numeric(23,2),
    stock_segment text,
    item_category_purchasing text,
    item_category_external text,
    requirement_tracking_number text,
    price_unit text,
    outline_agreement_number text,
    principal_agreement_item text,
    target_value_header_amount numeric(23,2),
    total_open_value_amount numeric(23,2),
    open_value_amount numeric(23,2),
    released_value_amount numeric(23,2),
    target_quantity numeric(15,3),
    open_target_quantity numeric(15,3),
    quantity_released_to_date numeric(15,3),
    validity_period_start_date date,
    validity_period_end_date date,
    quotation_deadline_date date,
    rfq_status text,
    collective_number text,
    number_of_positions text,
    control_indicator text,
    purchasing_info_record text,
    package_number text,
    release_group text,
    release_strategy text,
    issuing_storage_location text,
    vendor_name text,
    order_price_unit text,
    tax_code text,
    tax_jurisdiction_code text,
    incomplete_indicator text,
    notified_quantity numeric(15,3),
    requirement_segment text,
    configurable_item_number text,
    external_sort_number text,
    external_hierarchy_category text,
    requirement_urgency text,
    requirement_priority text,
    smart_number text,
    dataset_version_id character varying(64) NOT NULL,
    import_run_id character varying(64) NOT NULL,
    source_file_id character varying(128) NOT NULL,
    mapping_version character varying(64) NOT NULL,
    source_record_number bigint NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    document_date_quarantined boolean DEFAULT false NOT NULL,
    purchase_order_date_quarantined boolean DEFAULT false NOT NULL,
    validity_period_start_date_quarantined boolean DEFAULT false NOT NULL,
    validity_period_end_date_quarantined boolean DEFAULT false NOT NULL,
    quotation_deadline_date_quarantined boolean DEFAULT false NOT NULL,
    source_line_number text,
    CONSTRAINT me2n_currency_iso CHECK (((document_currency_code IS NULL) OR (document_currency_code ~ '^[A-Z]{3}$'::text))),
    CONSTRAINT me2n_document_date_quarantine_consistent CHECK ((NOT (document_date_quarantined AND (document_date IS NOT NULL)))),
    CONSTRAINT me2n_po_date_quarantine_consistent CHECK ((NOT (purchase_order_date_quarantined AND (purchase_order_date IS NOT NULL)))),
    CONSTRAINT me2n_quotation_deadline_date_quarantine_consistent CHECK ((NOT (quotation_deadline_date_quarantined AND (quotation_deadline_date IS NOT NULL)))),
    CONSTRAINT me2n_source_record_positive CHECK ((source_record_number > 0)),
    CONSTRAINT me2n_validity_period_end_date_quarantine_consistent CHECK ((NOT (validity_period_end_date_quarantined AND (validity_period_end_date IS NOT NULL)))),
    CONSTRAINT me2n_validity_period_start_date_quarantine_consistent CHECK ((NOT (validity_period_start_date_quarantined AND (validity_period_start_date IS NOT NULL))))
);

ALTER TABLE ONLY materials_management.me2n FORCE ROW LEVEL SECURITY;

ALTER TABLE materials_management.me2n OWNER TO postgres;

COMMENT ON TABLE materials_management.me2n IS 'SAP T-Code ME2N - one table per T-Code; companies are rows. Renamed from purchasing.me2n by revision 0060.';

COMMENT ON COLUMN materials_management.me2n.document_date IS 'SOURCED from BLDAT, delivered position 9. Equal to purchase_order_date in all 1,198,981 rows, which is evidence and NOT equivalence - Q27 semantics are PENDING, so the two are stored separately.';

COMMENT ON COLUMN materials_management.me2n.document_currency_code IS 'Source currency code as delivered. NULL in 19 rows whose eight monetary columns are all 0.00 - recorded as ABSENT, never defaulted. RMB appears in 367 rows and is not ISO 4217; Q19 makes CNY the reporting code with no monetary conversion.';

COMMENT ON COLUMN materials_management.me2n.purchase_order_date IS 'SOURCED from BEDAT, delivered position 30. See the comment on document_date: equal in every row, not proven equivalent.';

COMMENT ON COLUMN materials_management.me2n.item_category_purchasing IS 'SOURCED from PSTYP. A 1:1 encoding map with item_category_external (EPSTP) was measured with 0 exceptions, but they are distinct SAP fields with different population (1,198,981 vs 508,339) and are stored separately.';

COMMENT ON COLUMN materials_management.me2n.validity_period_start_date_quarantined IS 'True when the source held a value for validity_period_start_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED.';

COMMENT ON COLUMN materials_management.me2n.validity_period_end_date_quarantined IS 'True when the source held a value for validity_period_end_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED.';

COMMENT ON COLUMN materials_management.me2n.quotation_deadline_date_quarantined IS 'True when the source held a value for quotation_deadline_date that could not be stored as a date. The value is NOT stored; this flag is the record that the source was not empty. DERIVED, NOT SOURCED.';

COMMENT ON COLUMN materials_management.me2n.source_line_number IS 'The line number of this row in SAP''s own ALV export, as the extractor recorded it (ME2N_1885 column ''Source_Line''). SOURCED, NOT DERIVED. Not contiguous: the per-PO subtotal rows occupy line numbers too and are delivered separately, so this is NOT the same as source_record_number, which counts records the importer consumed. NULL for datasets whose deliverable carries no such column, including every ME2N_6400 row.';

CREATE SEQUENCE materials_management.me2n_fact_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE materials_management.me2n_fact_id_seq OWNER TO postgres;

ALTER SEQUENCE materials_management.me2n_fact_id_seq OWNED BY materials_management.me2n.fact_id;

ALTER TABLE ONLY materials_management.me2n ALTER COLUMN fact_id SET DEFAULT nextval('materials_management.me2n_fact_id_seq'::regclass);

ALTER TABLE ONLY materials_management.me2n
    ADD CONSTRAINT me2n_pkey PRIMARY KEY (fact_id);

CREATE INDEX me2n_document ON materials_management.me2n USING btree (t_code, company_code, purchasing_document_number);

CREATE INDEX me2n_material ON materials_management.me2n USING btree (t_code, company_code, material_code);

CREATE INDEX me2n_run ON materials_management.me2n USING btree (import_run_id);

CREATE INDEX me2n_scope ON materials_management.me2n USING btree (t_code, company_code, purchase_order_date);

CREATE INDEX me2n_vendor ON materials_management.me2n USING btree (t_code, company_code, vendor_or_supplying_plant);

CREATE TRIGGER trg_fence_me2n BEFORE INSERT OR UPDATE ON materials_management.me2n FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence();

ALTER TABLE materials_management.me2n ENABLE ROW LEVEL SECURITY;

CREATE POLICY me2n_insert ON materials_management.me2n FOR INSERT WITH CHECK (true);

CREATE POLICY me2n_published ON materials_management.me2n FOR SELECT USING (((dataset_version_id)::text IN ( SELECT dataset_version.dataset_version_id
   FROM sap_config.dataset_version
  WHERE ((dataset_version.state)::text = 'PUBLISHED'::text))));

GRANT SELECT ON TABLE materials_management.me2n TO sap_app;
GRANT SELECT ON TABLE materials_management.me2n TO sap_reporting;
GRANT SELECT,INSERT ON TABLE materials_management.me2n TO sap_worker;

GRANT SELECT,USAGE ON SEQUENCE materials_management.me2n_fact_id_seq TO sap_worker;
"""
