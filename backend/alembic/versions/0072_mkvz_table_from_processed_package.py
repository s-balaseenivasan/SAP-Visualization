"""Create materials_management.mkvz from the MKVZ processed package (report list).

Revision ID: 0072
Revises: 0071

Owner 2026-12-09: *"start import mkvz"*, "Report list first" and "Propose, then
approve" - the names were approved ("yes") from
`docs/reports/mkvz-name-proposal-2026-12-09.csv`. Plan D1: one typed table per
T-Code, named after the T-Code, in its module schema.

The table holds the MKVZ report list only: one row per vendor and purchasing
organization (11,712 rows; 9004, 9009, 9014). The package's LFA1 / LFB1 / LFM1
vendor master tables and its attachment manifest are NOT created here (later steps).
The package's own `schema/01_create_mkvz_tables.sql` (schema `sap_master`) is
evidence for the column types only and is never run: a table created outside
Alembic has no RLS, no FORCE, no policies and no fence trigger.

`company_code` is the EXTRACTION SCOPE (MKVZ_6400), not a field of the vendor row:
the MKVZ list carries none. The column comment says so.

RLS ENABLED and FORCED, the published-only SELECT policy, the INSERT policy, the
fence trigger, the grants and a t_code CHECK, exactly as `me2m` (0071), plus a
unique (vendor_code, purchasing_organization_code) per dataset version - measured
unique in all 11,712 rows, and the key SAP's LFM1 itself has.

Reversibility: REVERSIBLE while empty. The downgrade drops the table and REFUSES if
it holds a row.

Large-table impact: NONE. The table is new.
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None

SCHEMA: Final = "materials_management"
TABLE: Final = "mkvz"
Q: Final = f"{SCHEMA}.{TABLE}"

#: ⚠ The same literal is in app/datasets/mkvz_package.py; a test asserts equality.
COLUMNS: Final[tuple[tuple[str, str, str, str, str, int], ...]] = (
    ('vendor_code', 'varchar(10)', 'vendor', 'LIFNR', 'Vendor', 11712),
    ('vendor_name', 'varchar(64)', 'name_of_vendor', 'NAME1', 'Name of vendor', 11712),
    ('street', 'varchar(60)', 'street', 'STRAS', 'Street', 11588),
    ('country_code', 'varchar(3)', 'country', 'LAND1', 'Country', 11712),
    ('postal_code', 'varchar(10)', 'postal_code', 'PSTLZ', 'Postal Code', 11591),
    ('city', 'varchar(40)', 'city', 'ORT01', 'City', 11533),
    ('vendor_account_group_code', 'varchar(4)', 'account_group', 'KTOKK', 'Account group', 11712),
    ('central_purchasing_block', 'varchar(1)', 'central_purchasing_block', 'SPERM',
     'Central purchasing block', 833),
    ('central_deletion_flag', 'varchar(1)', 'central_deletion_flag', 'LOEVM',
     'Central deletion flag', 10),
    ('purchasing_organization_purchasing_block', 'varchar(1)',
     'purchasing_block_for_purchasing_organization', 'LFM1-SPERM',
     'Purch. block for purchasing organization', 576),
    ('purchasing_organization_deletion_flag', 'varchar(1)',
     'delete_flag_for_purchasing_organization', 'LFM1-LOEVM',
     'Delete flag for purchasing organization', 2),
    ('order_currency', 'varchar(3)', 'order_currency', 'WAERS', 'Order currency', 11156),
    ('payment_terms_key', 'varchar(4)', 'terms_of_payment', 'ZTERM', 'Terms of Payment', 11156),
    ('purchasing_organization_code', 'varchar(4)', 'purchasing_organization', 'EKORG',
     'Purch. Organization', 11712),
    ('purchasing_organization_description', 'varchar(20)', 'purchasing_organization_description',
     'EKOTX', 'Purch. Org. Descr.', 11712),
    ('incoterms_code', 'varchar(3)', 'incoterms', 'INCO1', 'Incoterms', 1775),
    ('incoterms_part_2', 'varchar(28)', 'incoterms_part_2', 'INCO2', 'Incoterms (Part 2)', 1775),
    ('telephone_number', 'varchar(16)', 'telephone', 'TELF1', 'Telephone', 1321),
    ('search_term', 'varchar(10)', 'search_term', 'SORTL', 'Search term', 10399),
    ('block_function', 'varchar(2)', 'block_function', 'SPERQ', 'Block function', 965),
    ('one_time_account', 'varchar(1)', 'one_time_account', 'XCPDK', 'One-time account', 0),
    ('minimum_order_value', 'numeric(23,2)', 'minimum_order_value', 'MINBW',
     'Minimum order value', 11712),
    ('salesperson', 'varchar(30)', 'salesperson', 'VERKF', 'Salesperson', 1558),
    ('reference_purchasing_organization', 'varchar(4)', 'reference_purchasing_organization',
     'EKORZ', 'Reference Purchasing Org.', 0),
    ('number_of_purchasing_organizations', 'integer', 'number_of_purchasing_organizations',
     'AZEKORG', 'Number of Purchasing Organizations', 11712),
    ('source_currency_code', 'varchar(3)', 'source_currency_code', '-', '', 27),
    ('source_file_name', 'varchar(64)', 'source_file_name', '-', '', 11712),
    ('source_row_number', 'integer', 'source_row_number', '-', '', 11712),
)

_SPINE: Final = """
    fact_id               bigserial PRIMARY KEY,
    t_code                varchar(20)  NOT NULL CHECK (t_code = 'MKVZ'),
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
    "source_currency_code": (
        "PACKAGE EVIDENCE, not SAP data: the currency code as delivered where it differs "
        "(RMB kept where order_currency holds CNY, Q19). 27 rows."
    ),
    "source_file_name": "PACKAGE EVIDENCE, not SAP data: the original SAP export this row came from.",
    "source_row_number": "PACKAGE EVIDENCE, not SAP data: the 1-based data row in that export.",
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
        "    CONSTRAINT mkvz_order_currency_iso CHECK (order_currency IS NULL "
        "OR order_currency ~ '^[A-Z]{3}$'),\n"
        "    CONSTRAINT mkvz_source_currency_iso CHECK (source_currency_code IS NULL "
        "OR source_currency_code ~ '^[A-Z]{3}$'),\n"
        "    CONSTRAINT mkvz_vendor_per_purchasing_org UNIQUE "
        "(dataset_version_id, vendor_code, purchasing_organization_code)\n)"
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
               "(t_code, company_code, purchasing_organization_code, vendor_code, fact_id)")
    op.execute(f"CREATE INDEX {TABLE}_run ON {Q} (import_run_id)")
    op.execute(f"CREATE INDEX {TABLE}_version ON {Q} (dataset_version_id)")
    business = sum(1 for c in COLUMNS if c[3] != "-")
    op.execute(f"COMMENT ON TABLE {Q} IS " + _literal(
        f"SAP T-Code MKVZ - vendor list by purchasing organization (9004, 9009, 9014), "
        f"extracted for company 6400. Built by revision 0072 from the MKVZ processed "
        f"package (Data/MKVZ, report list only): {business} SAP business columns and 3 "
        "package evidence columns. Read-only historical data."
    ))
    op.execute(f"COMMENT ON COLUMN {Q}.company_code IS " + _literal(
        "EXTRACTION SCOPE, not a field of the row: MKVZ was extracted for company 6400 "
        "(dataset MKVZ_6400). The MKVZ list itself carries no company code. The dataset "
        "scope filters on it."
    ))
    for name, _type, _pkg, sap, heading, populated in COLUMNS:
        if sap == "-":
            text = EVIDENCE_COMMENT[name]
        else:
            text = f"SAP field {sap}. {heading}. Populated rows in the package: {populated:,}."
        op.execute(f"COMMENT ON COLUMN {Q}.{name} IS {_literal(text)}")


def downgrade() -> None:
    _refuse_if_any_rows()
    op.execute(f"DROP TABLE {Q}")
