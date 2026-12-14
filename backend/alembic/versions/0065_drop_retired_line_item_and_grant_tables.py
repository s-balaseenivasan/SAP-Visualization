"""Drop the retired objects: `financial_accounting.line_item`, the six group/grant tables, `logistics`.

Owner, 2026-12-09: *"cross check still some old db related thing show remove it"*, after asking
why `line_item` still appeared in `financial_accounting`.

What is dropped, and why each is dead
--------------------------------------
1. **`financial_accounting.line_item`** - the old shared FI fact table. Revision 0061 gave every
   FI T-Code its own table (`fbl1n`, `fbl3n`, `fbl5n`), and all four FI datasets were imported
   into and published from those. Measured in production before writing this: 0 rows, no
   `sap_config.dataset.business_table` names it, no view, function or foreign key depends on it.
   The upgrade REFUSES to run if it holds a single row, so this can never drop archive data.

2. **The six group/grant tables 0064 retired** - `permission_group`, `group_scope_grant`,
   `user_group_assignment`, `user_company_grant`, `user_source_grant`, `user_tcode_grant`.
   Since 0064 no application role can read them; the two-role model (`user_role_grant`) replaced
   them. They held 7 + 93 + 1 + 0 + 0 + 0 = 101 rows. Those rows are NOT lost: before this
   revision was applied they were dumped, schema and data, to
   `C:/Users/balas/Desktop/SAP-Visualization-Backups/retired_db_objects_2026-12-09/`
   (`retired_tables_full.dump`, `retired_tables_schema.sql`, `retired_tables_data.sql`,
   `SHA256SUMS`). `permission_change_log.subject_group_id` keeps naming those groups; it has no
   foreign key to `permission_group`, so the log is untouched.

3. **Schema `logistics`** - emptied by 0060 when `logistics.stock_transfer` became
   `custom_reports.zfi114`. Measured: 0 objects. `sap_config.managed_schemas()` reads
   `pg_namespace`, so it follows automatically; `EXPECTED_SCHEMAS` drops it in the same change.

`purchasing` is NOT dropped: `purchasing.document_item` and its `me2k`/`me2j` views are still the
wired ME2K/ME2J read target.

Reversibility: structure only. The downgrade recreates every dropped table exactly as
`pg_dump -s` printed it from production (columns, CHECKs, keys, indexes, the fence trigger, RLS +
FORCE, both `line_item` policies, comments and grants) and the `logistics` schema with its
owner and USAGE grants. The 101 retired grant rows are NOT re-inserted by the downgrade (their
user ids need not exist in another database); restore them from `retired_tables_data.sql`.

Large-table impact: none. `line_item` is empty (the upgrade checks), the grant tables hold 101
rows, and no business table holding data is read or written.
"""
from __future__ import annotations

from alembic import op

revision = "0065"
down_revision = "0064"
branch_labels = None
depends_on = None

#: Dropped in this order so no foreign key is left pointing at a dropped table.
RETIRED_AUTH_TABLES: tuple[str, ...] = (
    "group_scope_grant",
    "user_group_assignment",
    "user_company_grant",
    "user_source_grant",
    "user_tcode_grant",
    "permission_group",
)


def upgrade() -> None:
    op.execute("""
DO $$
DECLARE n bigint;
BEGIN
    SELECT count(*) INTO n FROM financial_accounting.line_item;
    IF n > 0 THEN
        RAISE EXCEPTION 'refusing to drop financial_accounting.line_item: it holds % rows', n
            USING ERRCODE = 'restrict_violation';
    END IF;
    SELECT count(*) INTO n FROM sap_config.dataset
     WHERE business_table = 'financial_accounting.line_item';
    IF n > 0 THEN
        RAISE EXCEPTION 'refusing to drop financial_accounting.line_item: % datasets name it', n
            USING ERRCODE = 'restrict_violation';
    END IF;
    SELECT count(*) INTO n FROM pg_class c JOIN pg_namespace s ON s.oid = c.relnamespace
     WHERE s.nspname = 'logistics';
    IF n > 0 THEN
        RAISE EXCEPTION 'refusing to drop schema logistics: it holds % objects', n
            USING ERRCODE = 'restrict_violation';
    END IF;
END $$
""")
    op.execute("DROP TABLE financial_accounting.line_item")
    for table in RETIRED_AUTH_TABLES:
        op.execute(f"DROP TABLE sap_auth.{table}")
    op.execute("DROP SCHEMA logistics")


def downgrade() -> None:
    op.execute("CREATE SCHEMA logistics AUTHORIZATION sap_migration")
    op.execute("GRANT USAGE ON SCHEMA logistics TO sap_app, sap_reporting, sap_worker")
    op.execute(_RESTORE_DDL)


#: `pg_dump -s` of the seven dropped tables, taken from production immediately before 0065 was
#: applied, with only psql meta-commands, SET lines and dump comments removed.
_RESTORE_DDL = r"""
CREATE TABLE financial_accounting.line_item (
    fact_id bigint NOT NULL,
    t_code character varying(16) NOT NULL,
    source_system character varying(16) NOT NULL,
    company_code character varying(10) NOT NULL,
    accounting_document_number character varying(20) NOT NULL,
    fiscal_year integer NOT NULL,
    fiscal_period integer NOT NULL,
    posting_date date NOT NULL,
    document_date date,
    document_type character varying(4),
    gl_account_code character varying(20),
    reference character varying(40),
    line_item_text text,
    amount_company_currency numeric(23,2) NOT NULL,
    company_currency_code character varying(3) NOT NULL,
    source_currency_code character varying(3) NOT NULL,
    clearing_document_number character varying(20),
    dataset_version_id character varying(64) NOT NULL,
    import_run_id character varying(64) NOT NULL,
    source_file_id character varying(64) NOT NULL,
    mapping_version character varying(64) NOT NULL,
    source_record_number bigint NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    document_date_quarantined boolean DEFAULT false NOT NULL,
    document_date_inferred date,
    document_date_inference_rule character varying(16),
    amount_document_currency numeric(23,2),
    document_currency_code character varying(3),
    amount_local_currency_2 numeric(23,2),
    local_currency_2_code character varying(3),
    general_ledger_amount numeric(23,2),
    general_ledger_currency_code character varying(3),
    withholding_tax_amount numeric(23,2),
    withholding_tax_base_amount numeric(23,2),
    cash_discount_amount numeric(23,2),
    exchange_rate numeric(16,5),
    effective_exchange_rate numeric(16,5),
    entry_date date,
    clearing_date date,
    baseline_payment_date date,
    net_due_date_faedt date,
    payment_date_zaldt date,
    debit_credit_indicator character varying(1),
    line_item_number_sap character varying(6),
    posting_key character varying(2),
    account_type character varying(1),
    account_code character varying(20),
    cost_center character varying(20),
    profit_center character varying(20),
    purchasing_document_number character varying(20),
    assignment_reference character varying(32),
    document_header_text character varying(64),
    payment_terms_code character varying(8),
    CONSTRAINT line_item_company_currency_iso CHECK (((company_currency_code)::text ~ '^[A-Z]{3}$'::text)),
    CONSTRAINT line_item_document_date_quarantine_consistent CHECK (((document_date_quarantined AND (document_date IS NULL)) OR ((NOT document_date_quarantined) AND (document_date IS NOT NULL)))),
    CONSTRAINT line_item_fiscal_period_range CHECK (((fiscal_period >= 1) AND (fiscal_period <= 16))),
    CONSTRAINT line_item_inference_only_when_quarantined CHECK (((document_date_inferred IS NULL) OR document_date_quarantined)),
    CONSTRAINT line_item_inference_rule_known CHECK (((document_date_inference_rule IS NULL) OR ((document_date_inference_rule)::text = ANY ((ARRAY['POSTING_YEAR'::character varying, 'PRIOR_YEAR'::character varying])::text[])))),
    CONSTRAINT line_item_inferred_date_not_after_posting CHECK (((document_date_inferred IS NULL) OR (document_date_inferred <= posting_date))),
    CONSTRAINT line_item_inferred_date_pair CHECK ((((document_date_inferred IS NULL) AND (document_date_inference_rule IS NULL)) OR ((document_date_inferred IS NOT NULL) AND (document_date_inference_rule IS NOT NULL)))),
    CONSTRAINT line_item_source_currency_iso CHECK (((source_currency_code)::text ~ '^[A-Z]{3}$'::text))
);

ALTER TABLE ONLY financial_accounting.line_item FORCE ROW LEVEL SECURITY;

ALTER TABLE financial_accounting.line_item OWNER TO postgres;

COMMENT ON TABLE financial_accounting.line_item IS 'Real archived SAP FI line items. Read-only history: no role holds UPDATE or DELETE. Scoped by (t_code, company_code); never combine T-Codes in one result (Q4). Amounts span multiple currencies (measured: INR, LKR and 13 more) so every monetary aggregate must group by currency.';

COMMENT ON COLUMN financial_accounting.line_item.document_date IS 'SOURCED FROM SAP. The document date as delivered, converted from the extract''s own date form. NULL means the source value was REJECTED, not that SAP held nothing: those rows carry document_date_quarantined = true. Measured over 1,392,252 FBL1N@6400 records, 76 source values carried an impossible year with a valid month and day (SAP data-entry typing slips) and are NULL here. Their inferred counterpart is in document_date_inferred, which is DERIVED and must never be presented as this column''s value nor substituted for it in a reconciliation.';

COMMENT ON COLUMN financial_accounting.line_item.document_date_quarantined IS 'True when the source supplied a document date that could not be stored - measured: 75 SAP typing slips with year 1010 in FBL1N_6400, carrying -26576677.50 INR. The original value is preserved in sap_config.import_quarantine_event. Display this as "corrupt in source", never as an empty cell: a blank meaning "none supplied" and a blank meaning "impossible value supplied" are different facts.';

COMMENT ON COLUMN financial_accounting.line_item.document_date_inferred IS 'DERIVED, NOT SOURCED. A document date inferred for a row whose source value carried an impossible year with a valid month and day. The source value is NOT stored here and is NOT repaired: document_date stays NULL with document_date_quarantined = true. Never present this as a SAP-sourced value.';

COMMENT ON COLUMN financial_accounting.line_item.document_date_inference_rule IS 'Which rule produced document_date_inferred. POSTING_YEAR: the posting year substituted for the impossible year. PRIOR_YEAR: the year before the posting year, used where POSTING_YEAR would place the document date AFTER its own posting date, which FI does not permit.';

COMMENT ON COLUMN financial_accounting.line_item.amount_document_currency IS 'WRSHB: the amount in the DOCUMENT currency. NEVER interchangeable with amount_company_currency - measured, sum(wrshb) = 19,346,592,115.61 against sum(dmshb) = -1,091,062,891.25 over the same 1,392,252 rows. Spans 15 document currencies, so any aggregate MUST group by document_currency_code.';

COMMENT ON COLUMN financial_accounting.line_item.document_currency_code IS 'WAERS: the currency of amount_document_currency. An amount with no currency basis is not a financial figure.';

COMMENT ON COLUMN financial_accounting.line_item.amount_local_currency_2 IS 'DMBE2: the amount in the second local (group) currency. A THIRD financial meaning, not a copy of either other amount.';

COMMENT ON COLUMN financial_accounting.line_item.local_currency_2_code IS 'HWAE2: the currency of amount_local_currency_2.';

COMMENT ON COLUMN financial_accounting.line_item.general_ledger_amount IS 'PSWBT: the general-ledger amount.';

COMMENT ON COLUMN financial_accounting.line_item.general_ledger_currency_code IS 'PSWSL: the currency of general_ledger_amount.';

COMMENT ON COLUMN financial_accounting.line_item.withholding_tax_amount IS 'QBSHB: withholding tax amount, in the company currency.';

COMMENT ON COLUMN financial_accounting.line_item.withholding_tax_base_amount IS 'QSSHB: the base amount withholding tax was computed on.';

COMMENT ON COLUMN financial_accounting.line_item.cash_discount_amount IS 'SKNTO: cash discount amount in the company''s local currency.';

COMMENT ON COLUMN financial_accounting.line_item.exchange_rate IS 'U_KURSF: the document''s exchange rate. numeric(16,5) because the source carries FIVE decimal places (measured: 68.85950); a 2-decimal type would round every rate silently.';

COMMENT ON COLUMN financial_accounting.line_item.effective_exchange_rate IS 'KURSE: the effective exchange rate. Distinct from exchange_rate (U_KURSF) - both are present and populated.';

COMMENT ON COLUMN financial_accounting.line_item.entry_date IS 'U_CPUDT: the date the document was ENTERED, which is not the posting date and not the document date. ⚠ Q23 is open on whether CPUDT and U_CPUDT are the same field; the U_ prefix is PROVEN not to be a reliable artefact, so no equivalence is asserted. Populated in every measured row.';

COMMENT ON COLUMN financial_accounting.line_item.clearing_date IS 'AUGDT: the date the item was cleared. NULL for an open item.';

COMMENT ON COLUMN financial_accounting.line_item.baseline_payment_date IS 'ZFBDT: the baseline date payment terms are calculated from.';

COMMENT ON COLUMN financial_accounting.line_item.net_due_date_faedt IS 'FAEDT as delivered. ⚠ THE SUFFIX IS DELIBERATE AND Q22 IS OPEN: the data dictionary describes netdt as DERIVED while these headers name FAEDT, and FAEDT and ZALDT are byte-equal in all 1,392,252 FBL1N@6400 rows - evidence, NOT equivalence (the LIFNR/U_LIFNR precedent). Do not rename to net_due_date, and do not treat as interchangeable with payment_date_zaldt, until Q22 is answered.';

COMMENT ON COLUMN financial_accounting.line_item.payment_date_zaldt IS 'ZALDT as delivered. ⚠ Suffixed for the same reason as net_due_date_faedt: Payment Date is ABSENT from the data dictionary entirely and needs a registry decision (Q22). Byte-equal to FAEDT in all 1,392,252 FBL1N@6400 rows, which does not make them one concept.';

COMMENT ON COLUMN financial_accounting.line_item.debit_credit_indicator IS 'SHKZG: S = debit, H = credit. The sign convention behind the amount; do not derive it from the amount''s sign.';

COMMENT ON COLUMN financial_accounting.line_item.line_item_number_sap IS 'BUZEI: the line item number WITHIN its document. ⚠ Suffixed _sap because `line_item_number` is in BLOCKED_CONCEPTS: FBL3N carries ''Item'' twice and FBL5N separates BUZEI from BUZID, so a single cross-dataset line_item_number is not proven. Text, not integer: it is a code, and leading zeros are significant.';

COMMENT ON COLUMN financial_accounting.line_item.posting_key IS 'BSCHL: the SAP posting key (two-character code, e.g. 21, 31, 37). Text because it is a code, not a quantity.';

COMMENT ON COLUMN financial_accounting.line_item.account_type IS 'KOART: K = vendor, D = customer, S = G/L. Note this records the account TYPE only and is not a vendor identity - Q20 leaves vendor unresolvable and no vendor column is exposed.';

COMMENT ON COLUMN financial_accounting.line_item.account_code IS 'KONTO: the account the item is posted against. TEXT, measured: 16,559 values are non-numeric, and leading zeros are significant - a zero-padded identifier queried unpadded returns 0 rows.';

COMMENT ON COLUMN financial_accounting.line_item.cost_center IS 'KOSTL, the owner-prescribed English name (Q17). TEXT, measured: 25 values are non-numeric. US spelling, per the approved standard.';

COMMENT ON COLUMN financial_accounting.line_item.profit_center IS 'PRCTR. TEXT, measured: 32,759 values are NON-NUMERIC (''SERV08'' beside ''18851050''), so a numeric type would reject real archived values.';

COMMENT ON COLUMN financial_accounting.line_item.purchasing_document_number IS 'EBELN. Named purchasing_document_number, NOT purchase_order: measured in ME2N_6400, BSTYP carries F (purchase order, 1,173,726) AND L (scheduling agreement, 25,255), so 25,255 rows are not purchase orders.';

COMMENT ON COLUMN financial_accounting.line_item.assignment_reference IS 'ZUONR, the SAP assignment/allocation field. TEXT, measured: 62,669 non-numeric values including ''na'', ''NA'' and ''FRA 90821''.';

COMMENT ON COLUMN financial_accounting.line_item.document_header_text IS 'U_BKTXT: free text on the document HEADER, distinct from line_item_text (SGTXT) which belongs to the line item.';

COMMENT ON COLUMN financial_accounting.line_item.payment_terms_code IS 'ZTERM: the terms-of-payment key (e.g. Z000, Z003).';

CREATE SEQUENCE financial_accounting.line_item_fact_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE financial_accounting.line_item_fact_id_seq OWNER TO postgres;

ALTER SEQUENCE financial_accounting.line_item_fact_id_seq OWNED BY financial_accounting.line_item.fact_id;

CREATE TABLE sap_auth.group_scope_grant (
    grant_id bigint NOT NULL,
    group_id uuid NOT NULL,
    source_system character varying(20) NOT NULL,
    company_code character varying(10) NOT NULL,
    t_code character varying(20) NOT NULL,
    action sap_auth.permission_action NOT NULL,
    granted_at timestamp with time zone DEFAULT now() NOT NULL,
    granted_by character varying(80),
    CONSTRAINT group_scope_grant_scope_not_blank CHECK (((length(btrim((source_system)::text)) > 0) AND (length(btrim((company_code)::text)) > 0) AND (length(btrim((t_code)::text)) > 0)))
);

ALTER TABLE sap_auth.group_scope_grant OWNER TO postgres;

COMMENT ON TABLE sap_auth.group_scope_grant IS 'RETIRED 2026-12-09 (revision 0064): the application no longer reads or writes this table. Kept as the record of pre-0064 access.';

CREATE SEQUENCE sap_auth.group_scope_grant_grant_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE sap_auth.group_scope_grant_grant_id_seq OWNER TO postgres;

ALTER SEQUENCE sap_auth.group_scope_grant_grant_id_seq OWNED BY sap_auth.group_scope_grant.grant_id;

CREATE TABLE sap_auth.permission_group (
    group_id uuid DEFAULT gen_random_uuid() NOT NULL,
    name character varying(80) NOT NULL,
    description text,
    is_system boolean DEFAULT false NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    delegation_companies text[],
    delegation_sources text[],
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    created_by character varying(80),
    CONSTRAINT permission_group_name_not_blank CHECK ((length(btrim((name)::text)) > 0))
);

ALTER TABLE sap_auth.permission_group OWNER TO postgres;

COMMENT ON TABLE sap_auth.permission_group IS 'RETIRED 2026-12-09 (revision 0064): the application no longer reads or writes this table. Kept as the record of pre-0064 access.';

CREATE TABLE sap_auth.user_company_grant (
    user_id uuid NOT NULL,
    company_code character varying(10) NOT NULL
);

ALTER TABLE sap_auth.user_company_grant OWNER TO postgres;

COMMENT ON TABLE sap_auth.user_company_grant IS 'RETIRED 2026-12-09 (revision 0064): the application no longer reads or writes this table. Kept as the record of pre-0064 access.';

CREATE TABLE sap_auth.user_group_assignment (
    user_id uuid NOT NULL,
    group_id uuid NOT NULL,
    assigned_at timestamp with time zone DEFAULT now() NOT NULL,
    assigned_by character varying(80)
);

ALTER TABLE sap_auth.user_group_assignment OWNER TO postgres;

COMMENT ON TABLE sap_auth.user_group_assignment IS 'RETIRED 2026-12-09 (revision 0064): the application no longer reads or writes this table. Kept as the record of pre-0064 access.';

CREATE TABLE sap_auth.user_source_grant (
    user_id uuid NOT NULL,
    source_system character varying(20) NOT NULL
);

ALTER TABLE sap_auth.user_source_grant OWNER TO postgres;

COMMENT ON TABLE sap_auth.user_source_grant IS 'RETIRED 2026-12-09 (revision 0064): the application no longer reads or writes this table. Kept as the record of pre-0064 access.';

CREATE TABLE sap_auth.user_tcode_grant (
    user_id uuid NOT NULL,
    t_code character varying(20) NOT NULL
);

ALTER TABLE sap_auth.user_tcode_grant OWNER TO postgres;

COMMENT ON TABLE sap_auth.user_tcode_grant IS 'RETIRED 2026-12-09 (revision 0064): the application no longer reads or writes this table. Kept as the record of pre-0064 access.';

ALTER TABLE ONLY financial_accounting.line_item ALTER COLUMN fact_id SET DEFAULT nextval('financial_accounting.line_item_fact_id_seq'::regclass);

ALTER TABLE ONLY sap_auth.group_scope_grant ALTER COLUMN grant_id SET DEFAULT nextval('sap_auth.group_scope_grant_grant_id_seq'::regclass);

ALTER TABLE ONLY financial_accounting.line_item
    ADD CONSTRAINT line_item_pkey PRIMARY KEY (fact_id);

ALTER TABLE ONLY sap_auth.group_scope_grant
    ADD CONSTRAINT group_scope_grant_pkey PRIMARY KEY (grant_id);

ALTER TABLE ONLY sap_auth.group_scope_grant
    ADD CONSTRAINT group_scope_grant_unique UNIQUE (group_id, source_system, company_code, t_code, action);

ALTER TABLE ONLY sap_auth.permission_group
    ADD CONSTRAINT permission_group_name_unique UNIQUE (name);

ALTER TABLE ONLY sap_auth.permission_group
    ADD CONSTRAINT permission_group_pkey PRIMARY KEY (group_id);

ALTER TABLE ONLY sap_auth.user_company_grant
    ADD CONSTRAINT user_company_grant_pkey PRIMARY KEY (user_id, company_code);

ALTER TABLE ONLY sap_auth.user_group_assignment
    ADD CONSTRAINT user_group_assignment_pkey PRIMARY KEY (user_id, group_id);

ALTER TABLE ONLY sap_auth.user_source_grant
    ADD CONSTRAINT user_source_grant_pkey PRIMARY KEY (user_id, source_system);

ALTER TABLE ONLY sap_auth.user_tcode_grant
    ADD CONSTRAINT user_tcode_grant_pkey PRIMARY KEY (user_id, t_code);

CREATE INDEX line_item_document ON financial_accounting.line_item USING btree (t_code, company_code, accounting_document_number);

CREATE INDEX line_item_fiscal ON financial_accounting.line_item USING btree (t_code, company_code, fiscal_year, fiscal_period);

CREATE INDEX line_item_run ON financial_accounting.line_item USING btree (import_run_id);

CREATE INDEX line_item_scope ON financial_accounting.line_item USING btree (t_code, company_code, posting_date);

CREATE INDEX group_scope_grant_group_idx ON sap_auth.group_scope_grant USING btree (group_id);

CREATE INDEX group_scope_grant_lookup_idx ON sap_auth.group_scope_grant USING btree (company_code, t_code, action, group_id);

CREATE INDEX user_group_assignment_group_idx ON sap_auth.user_group_assignment USING btree (group_id);

CREATE TRIGGER trg_fence_line_item BEFORE INSERT OR UPDATE ON financial_accounting.line_item FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence('import_run_id', 'column');

ALTER TABLE ONLY sap_auth.group_scope_grant
    ADD CONSTRAINT group_scope_grant_group_id_fkey FOREIGN KEY (group_id) REFERENCES sap_auth.permission_group(group_id) ON DELETE CASCADE;

ALTER TABLE ONLY sap_auth.user_company_grant
    ADD CONSTRAINT user_company_grant_user_id_fkey FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE;

ALTER TABLE ONLY sap_auth.user_group_assignment
    ADD CONSTRAINT user_group_assignment_group_id_fkey FOREIGN KEY (group_id) REFERENCES sap_auth.permission_group(group_id) ON DELETE RESTRICT;

ALTER TABLE ONLY sap_auth.user_group_assignment
    ADD CONSTRAINT user_group_assignment_user_id_fkey FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE;

ALTER TABLE ONLY sap_auth.user_source_grant
    ADD CONSTRAINT user_source_grant_user_id_fkey FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE;

ALTER TABLE ONLY sap_auth.user_tcode_grant
    ADD CONSTRAINT user_tcode_grant_user_id_fkey FOREIGN KEY (user_id) REFERENCES sap_auth.user_account(user_id) ON DELETE CASCADE;

ALTER TABLE financial_accounting.line_item ENABLE ROW LEVEL SECURITY;

CREATE POLICY line_item_insert ON financial_accounting.line_item FOR INSERT WITH CHECK (true);

CREATE POLICY line_item_published ON financial_accounting.line_item FOR SELECT USING (((dataset_version_id)::text IN ( SELECT dataset_version.dataset_version_id
   FROM sap_config.dataset_version
  WHERE ((dataset_version.state)::text = 'PUBLISHED'::text))));

GRANT SELECT ON TABLE financial_accounting.line_item TO sap_app;
GRANT SELECT ON TABLE financial_accounting.line_item TO sap_reporting;
GRANT SELECT,INSERT ON TABLE financial_accounting.line_item TO sap_worker;

GRANT SELECT,USAGE ON SEQUENCE financial_accounting.line_item_fact_id_seq TO sap_worker;

GRANT SELECT ON TABLE sap_auth.group_scope_grant TO sap_reporting;

GRANT SELECT,USAGE ON SEQUENCE sap_auth.group_scope_grant_grant_id_seq TO sap_app;

GRANT SELECT ON TABLE sap_auth.permission_group TO sap_reporting;

GRANT SELECT ON TABLE sap_auth.user_group_assignment TO sap_reporting;
"""
