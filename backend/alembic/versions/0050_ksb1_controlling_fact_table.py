"""KSB1 controlling fact table, controlling.cost_center_line_item.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-07

Reversibility: REVERSIBLE - `downgrade` drops the table and the `controlling` schema, both of
which this revision creates and nothing else uses. It is refused by `downgrade` itself if the
table holds rows, so an applied import is never dropped by a routine downgrade.

Large-table impact: NONE at apply time - the table is created empty. The KSB1 import that
follows loads 47,084,405 rows. Measured on one real month (541,201 rows, 2026-12-07, throwaway
table in `sap_alembic_test`): 788.7 B/row heap+toast, 855.1 B/row with five btree indexes,
~807 B/row WAL generated. That probe had no provenance columns, so the import's own preflight
is the authority, not this note.

WHAT IS STORED
--------------
All 149 columns of the verified `Data/KSB1/` package (verified cell-exact against the original
extracts and SAP's validation workbooks: `docs/reports/ksb1-processed-package-verification-2026-12-07.md`),
under the package's English names as APPROVED by the owner on 2026-12-07, with one rename:
CO `REFBN` is `originating_document_number` (the registry's `reference_document_number`,
concept 1022, is FI `XBLNR` - a different meaning). The package's own lineage columns are
renamed so they cannot be confused with this project's provenance: `source_system` ->
`extraction_system` (the package writes `SAP_GEI_900`; `source_system` here is the RLS scope
column, `SAP-ECC`), `source_file` -> `original_source_file`, `source_row_no` ->
`original_source_row_number`, `document_date_raw` -> `document_date_source_value`,
`document_date_dq_flag` -> `document_date_quarantine_reason`, `row_repair_dq_flag` ->
`row_repair_reason`.

COLUMN TYPES ARE MEASURED, NOT ASSUMED
--------------------------------------
Over all 47,084,405 rows in 178 files (`scripts/ksb1_profile_columns.py`, 2026-12-07):
every varchar width holds the measured maximum; integer ranges fit their types; amounts have
scale <= 2 EXCEPT as below; quantities reach 8 integer digits at scale 3 -> numeric(15,3), the
same type ME2N uses. NOT NULL is declared only where the package marks a column NOT NULL **and**
it is populated in every one of the 47,084,405 rows.

⚠ THREE AMOUNT COLUMNS ARE numeric(23,6), A DELIBERATE, OWNER-APPROVED DEVIATION from the
numeric(23,2) amount standard (owner decision 2026-12-07). `variable_amount_controlling_area_currency`
(WKVBTR), `variable_amount_report_currency` (WRVBTR) and `variable_amount_object_currency`
(WOVBTR) carry 10 values with six decimals, e.g. `-9888872711.059999` where the same row's
total is `-9888872711.06` and its fixed part is `0`. These are floating-point artefacts, and the
ORIGINAL SAP extract carries the identical bytes, so they are source values. Rounding is
forbidden and quarantining would blank 10 real cells; storing at scale 6 keeps them exactly as
delivered. The three RECONCILED amounts (WKGBTR, WOGBTR, WTGBTR) are numeric(23,2) and unaffected.

⚠ 18 COLUMNS ARE EMPTY IN EVERY ROW and are created anyway: never silently discard a source
field. `settlement_reference_date` (DABRZ) is one of them and is `date` with a quarantine flag
because the conformance rule requires every `%_date` column to be `date`.

⚠ ONE TABLE FOR BOTH COMPANIES, like every other fact table: RLS scopes rows by
`company_code` + `source_system`. `t_code` is deliberately not in the policy (application
authorization, `authorize_dataset`).
"""
from __future__ import annotations

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

_SOURCE_COLUMNS = 149

_SCHEMA = "CREATE SCHEMA IF NOT EXISTS controlling AUTHORIZATION sap_migration"

_TABLE = """
CREATE TABLE controlling.cost_center_line_item (
    fact_id                                        bigserial PRIMARY KEY,
    -- RLS scope: the same column, type and NOT NULL as every other fact table.
    source_system                                  varchar(20)    NOT NULL,
    -- The 149 columns of the verified package, in delivered order (SAP field in comments).
    fiscal_year                                    smallint       NOT NULL,  -- GJAHR
    from_period                                    smallint,  -- PERAB
    posting_date                                   date           NOT NULL,  -- BUDAT
    company_code                                   varchar(4)     NOT NULL,  -- BUKRS
    cost_center                                    varchar(20),  -- KOSTL
    cost_element_code                              varchar(20),  -- KSTAR
    cost_element_description                       text,  -- CEL_LTXT
    cost_element_short_name                        text,  -- CEL_KTXT
    amount_transaction_currency                    numeric(23,2),  -- WTGBTR
    transaction_currency_code                      varchar(3),  -- TWAER
    document_date                                  date,  -- BLDAT
    line_item_text                                 text,  -- SGTXT
    partner_object_name                            text,  -- POB_TXT
    partner_object_id                              text,  -- POBID
    cost_object_id                                 text,  -- OBJID
    cost_object_name                               text,  -- OBJ_TXT
    amount_object_currency                         numeric(23,2),  -- WOGBTR
    object_currency_code                           varchar(3),  -- OWAER
    line_item_number                               integer        NOT NULL,  -- BUZEI
    controlling_document_number                    varchar(20)    NOT NULL,  -- BELNR
    to_period                                      smallint,  -- PERBI
    operating_version_posting_row                  integer,  -- BW_REFBZ
    partner_functional_area                        text,  -- PFKBER
    partner_object_type_code                       text,  -- POBART
    cost_object_type_code                          text,  -- OBART
    cost_object_type_name                          text,  -- OBJART_TXT
    partner_object_class                           text,  -- PSCOPE
    partner_object_type_name                       text,  -- POBART_TXT
    entry_date                                     date,  -- CPUDT
    value_date                                     date,  -- WSDAT
    sap_created_timestamp                          bigint,  -- TIMESTMP
    entry_time                                     time,  -- CPUTM
    debit_credit_indicator                         varchar(4),  -- BEKNZ
    ledger_code                                    varchar(4),  -- LEDNR
    plant_code                                     varchar(10),  -- WERKS
    controlling_area_currency_code                 varchar(3),  -- KWAER
    business_transaction_code                      varchar(10),  -- VRGNG
    amount_report_currency                         numeric(23,2),  -- WRGBTR
    reference_transaction_code                     varchar(10),  -- AWTYP
    report_currency_code                           varchar(3),  -- RWAER
    partner_order_number                           text,  -- PRTAU
    document_header_text                           text,  -- BLTXT
    fiscal_period                                  smallint       NOT NULL,  -- PERIO
    material_code                                  text,  -- MATNR
    partner_company_code                           varchar(10),  -- PBUKRS
    material_description                           text,  -- MAT_TXT
    exchange_rate_type                             varchar(10),  -- KURST
    offsetting_account_code                        text,  -- GKONT
    value_type_code                                varchar(4),  -- WRTTP
    offsetting_account_long_name                   text,  -- GKONT_LTXT
    reference_document_type                        varchar(10),  -- REFBT
    created_by_username                            text,  -- USNAM
    fixed_amount_controlling_area_currency         numeric(23,2),  -- WKFBTR
    purchasing_document_number                     text,  -- EBELN
    fixed_amount_report_currency                   numeric(23,2),  -- WRFBTR
    originating_document_number                    text,  -- REFBN
    amount_controlling_area_currency               numeric(23,2),  -- WKGBTR
    functional_area                                text,  -- FKBER
    fixed_amount_object_currency                   numeric(23,2),  -- WOFBTR
    fixed_amount_transaction_currency              numeric(23,2),  -- WTFBTR
    variable_amount_controlling_area_currency      numeric(23,6),  -- WKVBTR
    variable_amount_report_currency                numeric(23,6),  -- WRVBTR
    variable_amount_object_currency                numeric(23,6),  -- WOVBTR
    variable_amount_transaction_currency           numeric(23,2),  -- WTVBTR
    version_code                                   varchar(10),  -- VERSN
    reversal_document_indicator                    text,  -- STFLG
    reference_company_code                         varchar(10),  -- REFBK
    reversed_indicator                             text,  -- STOKZ
    reference_fiscal_year                          smallint,  -- REFGJ
    document_type_code                             varchar(10),  -- BLART
    original_business_transaction_code             varchar(10),  -- ORGVG
    reference_org_unit                             text,  -- AWORG
    reference_posting_row                          integer,  -- REFBZ
    debit_type_code                                varchar(4),  -- BELTP
    fi_posting_item_number                         integer,  -- REFBZ_FI
    reversal_reference_number                      text,  -- AWREF_REV
    offsetting_account_type_code                   varchar(4),  -- GKOAR
    reversal_organization                          text,  -- AWORG_REV
    offsetting_account_short_name                  text,  -- GKONT_KTXT
    purchasing_document_item                       text,  -- EBELP
    purchase_order_text                            text,  -- EBTXT
    posted_unit_of_measure                         varchar(10),  -- MEINB
    posted_total_quantity                          numeric(15,3),  -- MBGBTR
    logical_system                                 text,  -- LOGSYSTEM
    source_logical_system                          text,  -- AWSYS
    business_area                                  varchar(10),  -- GSBER
    trading_partner_business_area                  varchar(10),  -- PARGB
    source_object_id                               text,  -- UOBID
    source_object_name                             text,  -- UOB_TXT
    source_object_type_code                        text,  -- UOBART
    source_object_type_name                        text,  -- UOBART_TXT
    personnel_number                               text,  -- PERNR
    partner_cost_center                            text,  -- PRTKO
    trading_partner_code                           text,  -- VBUND
    total_quantity                                 numeric(15,3),  -- MEGBTR
    unit_of_measure                                text,  -- MEINH
    reposting_partner_object_id                    text,  -- POBID_UMB
    reposting_partner_object_name                  text,  -- POB_UMB_TXT
    reposting_partner_object_type_code             text,  -- POBART_UMB
    reposting_partner_object_type_name             text,  -- POBART_TXT_UMB
    activity_type_code                             text,  -- LSTAR
    auxiliary_account_assignment_1                 text,  -- OBJNR_N1
    price_variance_controlling_area_currency       numeric(23,2),  -- PAGBTR
    fixed_price_variance_controlling_area_currency numeric(23,2),  -- PAFBTR
    controlling_area_code                          varchar(10)    NOT NULL,  -- KOKRS
    fixed_quantity                                 numeric(15,3),  -- MEFBTR
    posted_fixed_quantity                          numeric(15,3),  -- MBFBTR
    object_number                                  text,  -- OBJNR
    origin_group_subnumber                         text,  -- HRKFT
    partner_object_key                             text,  -- PAROB
    partner_object_key_1                           text,  -- PAROB1
    source_object_key                              text,  -- USPOB
    quantity_consumption_indicator                 text,  -- MVFLG
    controlling_line_reference_number              text,  -- ZLENR
    purchase_order_category                        text,  -- RBEST
    account_assignment_sequence_number             text,  -- ZEKKN
    completion_indicator                           text,  -- ERLKZ
    amount_class                                   text,  -- BTRKL
    auxiliary_account_assignment_2                 text,  -- OBJNR_N2
    auxiliary_account_assignment_3                 text,  -- OBJNR_N3
    profitability_segment_number                   text,  -- PAOBJNR
    object_class                                   text,  -- SCOPE
    object_logical_system                          text,  -- LOGSYSO
    partner_cost_element_code                      text,  -- PKSTAR
    partner_logical_system                         text,  -- LOGSYSP
    settlement_reference_date                      date,  -- DABRZ
    valuation_strategy                             text,  -- BWSTRAT
    origin_object_number                           text,  -- OBJNR_HK
    notification_number                            text,  -- QMNUM
    fund_code                                      text,  -- GEBER
    partner_fund_code                              text,  -- PGEBER
    grant_number                                   text,  -- GRANT_NBR
    partner_grant_number                           text,  -- PGRANT_NBR
    segment_code                                   text,  -- SEGMENT
    partner_segment_code                           text,  -- PSEGMENT
    budget_period                                  text,  -- BUDGET_PD
    partner_budget_period                          text,  -- PBUDGET_PD
    production_month_code                          text,  -- PRODPER
    work_type_code                                 text,  -- TIP_TRAB
    source_transaction_currency_code               varchar(5)     NOT NULL,  -- -
    document_date_quarantine_reason                varchar(32),  -- -
    document_date_source_value                     text,  -- -
    row_repair_reason                              varchar(48),  -- -
    extraction_system                              varchar(32)    NOT NULL,  -- -
    t_code                                         varchar(20)    NOT NULL,  -- -
    dataset_id                                     varchar(32)    NOT NULL,  -- -
    extraction_run_id                              varchar(32)    NOT NULL,  -- -
    original_source_file                           text           NOT NULL,  -- -
    original_source_row_number                     integer        NOT NULL,  -- -
    -- One flag per date column: a rejected date is NULLed AND flagged, never silently blank.
    posting_date_quarantined                       boolean NOT NULL DEFAULT false,
    document_date_quarantined                      boolean NOT NULL DEFAULT false,
    entry_date_quarantined                         boolean NOT NULL DEFAULT false,
    value_date_quarantined                         boolean NOT NULL DEFAULT false,
    settlement_reference_date_quarantined          boolean NOT NULL DEFAULT false,
    -- Provenance. All NOT NULL: provenance is never fabricated.
    dataset_version_id                             varchar(64)    NOT NULL,
    import_run_id                                  varchar(64)    NOT NULL,
    source_file_id                                 varchar(128)   NOT NULL,
    mapping_version                                varchar(64)    NOT NULL,
    source_record_number                           bigint         NOT NULL,
    created_at                                     timestamptz    NOT NULL DEFAULT now(),
    CONSTRAINT ksb1_posting_date_quarantine CHECK (
        NOT (posting_date_quarantined AND posting_date IS NOT NULL)),
    CONSTRAINT ksb1_document_date_quarantine CHECK (
        NOT (document_date_quarantined AND document_date IS NOT NULL)),
    CONSTRAINT ksb1_entry_date_quarantine CHECK (
        NOT (entry_date_quarantined AND entry_date IS NOT NULL)),
    CONSTRAINT ksb1_value_date_quarantine CHECK (
        NOT (value_date_quarantined AND value_date IS NOT NULL)),
    CONSTRAINT ksb1_settlement_reference_date_quarantine CHECK (
        NOT (settlement_reference_date_quarantined AND settlement_reference_date IS NOT NULL)),
    -- The package's own quarantine is consistent with ours: a reason means no date.
    CONSTRAINT ksb1_document_date_reason CHECK (
        document_date_quarantine_reason IS NULL OR document_date IS NULL),
    CONSTRAINT ksb1_source_record_positive CHECK (source_record_number > 0),
    CONSTRAINT ksb1_fiscal_period_range CHECK (fiscal_period BETWEEN 1 AND 16),
    -- ISO-4217-shaped codes. `transaction_currency_code` is the Q19 REPORTING code (RMB -> CNY
    -- in 6,994 rows); the delivered code is kept in `source_transaction_currency_code`.
    CONSTRAINT ksb1_currency_iso CHECK (
        (transaction_currency_code IS NULL OR transaction_currency_code ~ '^[A-Z]{3}$')
        AND (object_currency_code IS NULL OR object_currency_code ~ '^[A-Z]{3}$')
        AND (controlling_area_currency_code IS NULL OR controlling_area_currency_code ~ '^[A-Z]{3}$')
        AND (report_currency_code IS NULL OR report_currency_code ~ '^[A-Z]{3}$'))
)
"""

_POLICIES = (
    "ALTER TABLE controlling.cost_center_line_item ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE controlling.cost_center_line_item FORCE ROW LEVEL SECURITY",
    """
    CREATE POLICY ksb1_company_scope
        ON controlling.cost_center_line_item FOR SELECT
     USING (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
    """
    CREATE POLICY ksb1_insert_scope
        ON controlling.cost_center_line_item FOR INSERT
   WITH CHECK (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
)

_GRANTS = (
    "GRANT USAGE ON SCHEMA controlling TO sap_app, sap_reporting, sap_worker",
    "GRANT SELECT ON controlling.cost_center_line_item TO sap_app",
    "GRANT SELECT ON controlling.cost_center_line_item TO sap_reporting",
    "GRANT INSERT, SELECT ON controlling.cost_center_line_item TO sap_worker",
    "GRANT USAGE, SELECT ON SEQUENCE controlling.cost_center_line_item_fact_id_seq TO sap_worker",
)

_FENCE = """
CREATE TRIGGER trg_fence_cost_center_line_item
    BEFORE INSERT OR UPDATE ON controlling.cost_center_line_item
    FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()
"""

#: The scope index ends in `fact_id` so a `(posting_date, fact_id)` keyset reads it in order
#: once `(t_code, company_code)` is stated - the measured ME2K lesson. No `import_run_id`
#: index: at 47 M rows it costs ~1.5 GB for a predicate that, with one version per dataset,
#: selects the whole dataset anyway.
_INDEXES = (
    """CREATE INDEX ksb1_scope ON controlling.cost_center_line_item
         (t_code, company_code, posting_date, fact_id)""",
    """CREATE INDEX ksb1_document ON controlling.cost_center_line_item
         (t_code, company_code, controlling_document_number)""",
    """CREATE INDEX ksb1_cost_center ON controlling.cost_center_line_item
         (t_code, company_code, cost_center, posting_date)""",
    """CREATE INDEX ksb1_cost_element ON controlling.cost_center_line_item
         (t_code, company_code, cost_element_code, posting_date)""",
)

_COMMENTS = (
    """COMMENT ON TABLE controlling.cost_center_line_item IS
       'Cost centre actual line items (KSB1) over COEP/COBK, companies 1885 and 6400. All 149 '
       'columns of the verified Data/KSB1 package. Read-only archived data; no runtime role '
       'holds UPDATE or DELETE.'""",
    """COMMENT ON COLUMN controlling.cost_center_line_item.originating_document_number IS
       'SOURCED from CO REFBN: the FI/MM document that originated the CO posting. NOT the '
       'registry reference_document_number (FI XBLNR, an external reference).'""",
    """COMMENT ON COLUMN controlling.cost_center_line_item.variable_amount_controlling_area_currency IS
       'SOURCED from WKVBTR. numeric(23,6) by owner decision 2026-12-07: the source carries '
       'float artefacts such as -9888872711.059999, stored exactly, never rounded.'""",
    """COMMENT ON COLUMN controlling.cost_center_line_item.variable_amount_report_currency IS
       'SOURCED from WRVBTR. numeric(23,6) by owner decision 2026-12-07 (float artefacts in the '
       'source, stored exactly).'""",
    """COMMENT ON COLUMN controlling.cost_center_line_item.variable_amount_object_currency IS
       'SOURCED from WOVBTR. numeric(23,6) by owner decision 2026-12-07 (float artefacts in the '
       'source, stored exactly).'""",
    """COMMENT ON COLUMN controlling.cost_center_line_item.document_date IS
       'SOURCED from BLDAT. NULL with document_date_quarantined = true in 320 rows (120 malformed, '
       '200 implausible year); the delivered value is in document_date_source_value.'""",
    """COMMENT ON COLUMN controlling.cost_center_line_item.row_repair_reason IS
       'Set on 3 rows (document 139658872 lines 1-3, company 1885) whose tab-overflow was '
       'repaired from SAP COEP (MEINB, MBGBTR). Owner decision 2026-12-07: load repaired.'""",
    """COMMENT ON COLUMN controlling.cost_center_line_item.extraction_system IS
       'The package lineage value (SAP_GEI_900). source_system is the RLS scope column.'""",
)


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(_SCHEMA)
    bind.exec_driver_sql(_TABLE)
    for stmt in _POLICIES:
        bind.exec_driver_sql(stmt)
    for stmt in _GRANTS:
        bind.exec_driver_sql(stmt)
    bind.exec_driver_sql(_FENCE)
    for stmt in _INDEXES:
        bind.exec_driver_sql(stmt)
    for stmt in _COMMENTS:
        bind.exec_driver_sql(stmt)

    # Verify each control is IN FORCE, not merely declared.
    owner = bind.exec_driver_sql(
        "SELECT nspowner::regrole::text FROM pg_namespace WHERE nspname = 'controlling'"
    ).scalar_one()
    if owner != "sap_migration":
        raise RuntimeError(f"schema controlling is owned by {owner}, expected sap_migration")

    rls = bind.exec_driver_sql(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE oid = 'controlling.cost_center_line_item'::regclass"
    ).one()
    if not (rls[0] and rls[1]):
        raise RuntimeError(
            f"controlling.cost_center_line_item has relrowsecurity={rls[0]}, "
            f"relforcerowsecurity={rls[1]}. Refusing to leave an unprotected fact table."
        )
    policies = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_policy "
        "WHERE polrelid = 'controlling.cost_center_line_item'::regclass"
    ).scalar_one()
    if policies != 2:
        raise RuntimeError(f"expected 2 policies (SELECT + INSERT scope), found {policies}")
    fenced = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_trigger "
        "WHERE tgrelid = 'controlling.cost_center_line_item'::regclass AND NOT tgisinternal"
    ).scalar_one()
    if fenced != 1:
        raise RuntimeError(f"expected 1 fencing trigger, found {fenced}")
    writable = bind.exec_driver_sql(
        "SELECT grantee, privilege_type FROM information_schema.role_table_grants "
        " WHERE table_schema = 'controlling' AND table_name = 'cost_center_line_item' "
        "   AND privilege_type IN ('UPDATE', 'DELETE') AND grantee <> 'postgres'"
    ).fetchall()
    if writable:
        raise RuntimeError(f"runtime roles hold UPDATE/DELETE: {writable}")
    stored = bind.exec_driver_sql(
        "SELECT count(*) FROM information_schema.columns "
        " WHERE table_schema = 'controlling' AND table_name = 'cost_center_line_item' "
        "   AND column_name NOT IN ("
        "     'fact_id', 'source_system', 'dataset_version_id', 'import_run_id', "
        "     'source_file_id', 'mapping_version', 'source_record_number', 'created_at') "
        # A suffix test, not LIKE: a `%` here is a driver placeholder (measured failure).
        "   AND right(column_name, 12) <> '_quarantined'"
    ).scalar_one()
    if stored != _SOURCE_COLUMNS:
        raise RuntimeError(
            f"{stored} source columns, expected {_SOURCE_COLUMNS}: a missing column would be a "
            f"silently discarded field."
        )
    # 0045's coverage view must see the new schema, or `verify` would not inspect it.
    covered = bind.exec_driver_sql(
        "SELECT count(*) FROM sap_config.v_rls_coverage "
        " WHERE schema_name = 'controlling' AND table_name = 'cost_center_line_item'"
    ).scalar_one()
    if covered != 1:
        raise RuntimeError("sap_config.v_rls_coverage does not list the KSB1 fact table")


def downgrade() -> None:
    bind = op.get_bind()
    rows = bind.exec_driver_sql(
        "SELECT EXISTS (SELECT 1 FROM controlling.cost_center_line_item)"
    ).scalar_one()
    if rows:
        raise RuntimeError(
            "controlling.cost_center_line_item holds imported rows; refusing to drop archived "
            "data in a downgrade. Retire the dataset version instead."
        )
    bind.exec_driver_sql("DROP TABLE controlling.cost_center_line_item")
    bind.exec_driver_sql("DROP SCHEMA controlling")
