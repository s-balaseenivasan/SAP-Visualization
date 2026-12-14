"""MB51 material document fact table, logistics.material_document_item.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-07

Reversibility: REVERSIBLE - `downgrade` drops only the table this revision creates (the
`logistics` schema belongs to 0043 and is kept). It is refused by `downgrade` itself if the table
holds rows, so an applied import is never dropped by a routine downgrade.

Large-table impact: NONE at apply time - the table is created empty. The MB51 import that
follows loads 25,416,678 rows (25,416,674 package rows + 4 restored from SAP's own export). No
probe was run for this layout; the import's free-space guard is the authority.

WHAT IS STORED
--------------
All 227 columns of the `Data/MB51` package, verified against the originals on 2026-12-07
(`docs/reports/mb51-processed-package-verification-2026-12-07.md`): every cell of 25,416,674
rows against the 1885 MSEG/MKPF extract and the 6400 monthly extracts, the 6400 extracts against
SAP's 223 unchanged job exports, and 1885's signed values against SAP's own MB51 report output.
English names APPROVED by the owner on 2026-12-07. The package's lineage columns are renamed so
they cannot be confused with this project's provenance (as in 0050): `source_system` ->
`extraction_system`, `source_file` -> `original_source_file`, `source_row_no` ->
`original_source_row_number`, `source_run_number` -> `extraction_job_number`,
`source_run_period` -> `extraction_job_period`, `document_date_raw` ->
`document_date_source_value`, `document_date_dq_flag` -> `document_date_quarantine_reason`,
`sign_normalization_dq_flag` -> `sign_normalization_reason`.

ONE COLUMN THE PACKAGE DOES NOT HAVE: `row_restoration_reason`. SAP's unchanged exports for runs
416 and 775 hold 4 records the extraction app never wrote (its Run check compared against SAP's
on-screen count, which was 2 short in each run). Owner instruction 2026-12-07 ("fix all issue and
load data properly"): they load from SAP's own export, and this column says so on exactly those
rows - a restored record must never read as a package row.

COLUMN TYPES ARE MEASURED (`scripts/mb51_profile_columns.py`, all 25,416,674 rows): every
varchar holds its measured maximum; quantities reach 8 integer digits at scale 3 ->
numeric(15,3), as ME2N and KSB1; amounts are scale <= 2 -> numeric(23,2). NOT NULL only where
the package marks a column NOT NULL **and** it is populated in every row. ⚠ 87 columns are empty
in every row (6400 carries 68 SAP columns, 1885 carries 201) and are created anyway: never
silently discard a source field. Every `%_date` column is `date` with its own quarantine flag.

⚠ ONE TABLE FOR BOTH COMPANIES, like every other fact table: RLS scopes rows by `company_code`
+ `source_system`. `t_code` is deliberately not in the policy (`authorize_dataset`).
"""
from __future__ import annotations

from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None

#: 227 package columns + `row_restoration_reason`.
_SOURCE_COLUMNS = 228

_TABLE = """
CREATE TABLE logistics.material_document_item (
    fact_id                                        bigserial PRIMARY KEY,
    -- RLS scope: the same column, type and NOT NULL as every other fact table.
    source_system                                  varchar(20)    NOT NULL,
    plant_code                                  varchar(10) NOT NULL  ,  -- WERKS
    storage_location_code                       varchar(10)           ,  -- LGORT
    special_stock_indicator                     varchar(4)            ,  -- SOBKZ
    material_code                               text                  ,  -- MATNR
    material_description                        text                  ,  -- MAKTX
    material_document_number                    varchar(20) NOT NULL  ,  -- MBLNR
    posting_date                                date NOT NULL         ,  -- BUDAT
    entry_date                                  date NOT NULL         ,  -- CPUDT
    movement_type_code                          varchar(10) NOT NULL  ,  -- BWART
    movement_type_description                   text                  ,  -- BTEXT
    quantity_in_unit_of_entry                   numeric(15,3)         ,  -- ERFMG
    unit_of_entry                               varchar(10)           ,  -- ERFME
    amount_local_currency                       numeric(23,2)         ,  -- DMBTR
    purchasing_document_number                  text                  ,  -- EBELN
    reference_document_number                   text                  ,  -- XBLNR
    order_number                                text                  ,  -- AUFNR
    document_header_text                        text                  ,  -- BKTXT
    vendor_code                                 text                  ,  -- LIFNR
    created_by_username                         text                  ,  -- USNAM
    movement_reason_code                        varchar(10)           ,  -- GRUND
    entry_time                                  time                  ,  -- CPUTM
    cost_center                                 varchar(20)           ,  -- KOSTL
    wbs_element_external                        text                  ,  -- PSPID
    sales_order_number                          text                  ,  -- KDAUF
    material_sales_order_number                 text                  ,  -- MAT_KDAUF
    material_sales_order_item                   text                  ,  -- MAT_KDPOS
    sales_order_item                            text                  ,  -- KDPOS
    asset_number                                text                  ,  -- ANLN1
    base_unit_of_measure                        varchar(10)           ,  -- MEINS
    batch_number                                text                  ,  -- CHARG
    company_code                                varchar(10) NOT NULL  ,  -- BUKRS
    consumption_posting_indicator               varchar(4)            ,  -- KZVBR
    routing_counter                             text                  ,  -- APLZL
    local_currency_code                         varchar(3) NOT NULL   ,  -- WAERS
    customer_code                               text                  ,  -- KUNNR
    debit_credit_indicator                      varchar(2) NOT NULL   ,  -- SHKZG
    document_date                               date                  ,  -- BLDAT
    external_amount_local_currency              numeric(23,2)         ,  -- EXBWR
    goods_receipt_issue_slip_number             text                  ,  -- XABLN
    goods_recipient                             text                  ,  -- WEMPF
    purchasing_document_item                    text                  ,  -- EBELP
    auto_created_indicator                      varchar(2)            ,  -- XAUTO
    reservation_item_number                     text                  ,  -- RSPOS
    material_document_year                      smallint NOT NULL     ,  -- MJAHR
    material_document_item                      integer NOT NULL      ,  -- ZEILE
    movement_indicator                          varchar(4)            ,  -- KZBEW
    multiple_account_assignment_indicator       varchar(2)            ,  -- XMACC
    plant_name                                  text                  ,  -- NAME1
    network_number                              text                  ,  -- NPLNR
    operation_activity_number                   text                  ,  -- VORNR
    order_price_unit                            varchar(10)           ,  -- BPRME
    purchase_order_unit                         varchar(10)           ,  -- BSTME
    original_line_item                          text                  ,  -- MAA_URZEI
    quantity_in_order_price_unit                numeric(15,3)         ,  -- BPMNG
    quantity_in_order_unit                      numeric(15,3)         ,  -- BSTMG
    quantity                                    numeric(15,3)         ,  -- MENGE
    receipt_indicator                           varchar(2)            ,  -- KZZUG
    receiving_plant_code                        varchar(10)           ,  -- UMWRK
    reservation_number                          text                  ,  -- RSNUM
    routing_number                              text                  ,  -- AUFPL
    sales_order_schedule_line                   text                  ,  -- KDEIN
    sales_value_local_currency                  numeric(23,2)         ,  -- EXVKW
    sales_value_inc_vat_local_currency          numeric(23,2)         ,  -- VKWRT
    stock_type_code                             varchar(4)            ,  -- INSMK
    asset_subnumber                             text                  ,  -- ANLN2
    transaction_event_type_code                 varchar(4)            ,  -- VGART
    smart_number                                text                  ,  -- LONGNUM
    valuation_type                              text                  ,  -- BWTAR
    document_line_identifier                    integer               ,  -- LINE_ID
    parent_line_id                              integer               ,  -- PARENT_ID
    hierarchy_level                             integer               ,  -- LINE_DEPTH
    batch_status_key                            text                  ,  -- ZUSCH
    batch_restricted_indicator                  text                  ,  -- ZUSTD
    distribution_difference                     text                  ,  -- PLPLA
    delivery_costs_local_currency               numeric(23,2)         ,  -- BNBTR
    alternative_posting_amount_local_currency   numeric(23,2)         ,  -- BUALT
    revaluation_debit_credit_indicator          text                  ,  -- SHKUM
    revaluation_amount_local_currency           numeric(23,2)         ,  -- DMBUM
    reference_document_fiscal_year              integer               ,  -- LFBJA
    reference_material_document_number          text                  ,  -- LFBNR
    reference_material_document_item            integer               ,  -- LFPOS
    reversed_document_year                      integer               ,  -- SJAHR
    reversed_material_document_number           text                  ,  -- SMBLN
    reversed_material_document_item             integer               ,  -- SMBLP
    delivery_completed_indicator                text                  ,  -- ELIKZ
    line_item_text                              text                  ,  -- SGTXT
    equipment_number                            text                  ,  -- EQUNR
    unloading_point                             text                  ,  -- ABLAD
    business_area                               text                  ,  -- GSBER
    controlling_area_code                       text                  ,  -- KOKRS
    trading_partner_business_area               text                  ,  -- PARGB
    clearing_company_code                       text                  ,  -- PARBU
    project_number_obsolete                     text                  ,  -- PROJN
    cost_center_statistical_posting_indicator   text                  ,  -- XSKST
    order_statistical_posting_indicator         text                  ,  -- XSAUF
    project_statistical_posting_indicator       text                  ,  -- XSPRO
    profitability_statistical_posting_indicator text                  ,  -- XSERG
    fiscal_year                                 smallint              ,  -- GJAHR
    allow_posting_to_previous_period            text                  ,  -- XRUEM
    posted_to_previous_year_indicator           text                  ,  -- XRUEJ
    accounting_document_number                  text                  ,  -- BELNR
    accounting_document_line_item               integer               ,  -- BUZEI
    revaluation_document_number                 text                  ,  -- BELUM
    revaluation_document_line_item              integer               ,  -- BUZUM
    final_issue_indicator                       text                  ,  -- KZEAR
    print_quantity                              numeric(15,3)         ,  -- PBAMG
    statistically_relevant_indicator            text                  ,  -- KZSTR
    receiving_material_code                     text                  ,  -- UMMAT
    receiving_storage_location_code             text                  ,  -- UMLGO
    receiving_batch_number                      text                  ,  -- UMCHA
    receiving_batch_status_key                  text                  ,  -- UMZST
    receiving_batch_restricted_indicator        text                  ,  -- UMZUS
    receiving_valuation_type                    text                  ,  -- UMBAR
    receiving_special_stock_indicator           text                  ,  -- UMSOK
    goods_receipt_non_valuated_indicator        text                  ,  -- WEUNB
    number_of_pallets                           integer               ,  -- PALAN
    warehouse_number                            text                  ,  -- LGNUM
    storage_type                                text                  ,  -- LGTYP
    storage_bin                                 text                  ,  -- LGPLA
    stock_category                              text                  ,  -- BESTQ
    warehouse_movement_type                     text                  ,  -- BWLVS
    transfer_requirement_number                 text                  ,  -- TBNUM
    transfer_requirement_item                   integer               ,  -- TBPOS
    warehouse_posting_indicator                 text                  ,  -- XBLVS
    interim_storage_source_indicator            text                  ,  -- VSCHN
    interim_storage_destination_indicator       text                  ,  -- NSCHN
    dynamic_storage_bin_indicator               text                  ,  -- DYPLA
    posting_change_number                       text                  ,  -- UBNUM
    transfer_priority                           text                  ,  -- TBPRI
    transfer_order_number                       text                  ,  -- TANUM
    number_of_gr_slips                          integer               ,  -- WEANZ
    shipping_instructions                       text                  ,  -- EVERS
    shipping_compliance_indicator               text                  ,  -- EVERE
    real_estate_key                             text                  ,  -- IMKEY
    cost_object                                 text                  ,  -- KSTRG
    profitability_segment_number                text                  ,  -- PAOBJNR
    profit_center                               text                  ,  -- PRCTR
    wbs_element_internal                        text                  ,  -- PS_PSP_PNR
    order_item_number                           integer               ,  -- AUFPS
    partner_account_number                      text                  ,  -- VPTNR
    commitment_item                             text                  ,  -- FIPOS
    gl_account_code                             text                  ,  -- SAKTO
    reverse_gr_despite_ir_indicator             text                  ,  -- XWSBR
    supplying_vendor_code                       text                  ,  -- EMLIF
    work_type_code                              text                  ,  -- TIP_TRAB
    promotion_number                            text                  ,  -- AKTNR
    account_assignment_sequence_number          integer               ,  -- ZEKKN
    shelf_life_expiration_date                  date                  ,  -- VFDAT
    batch_internal_object_number                text                  ,  -- CUOBJ_CH
    partner_profit_center                       text                  ,  -- PPRCTR
    reservation_record_type                     text                  ,  -- RSART
    fund_code                                   text                  ,  -- GEBER
    funds_center                                text                  ,  -- FISTL
    stock_material_code                         text                  ,  -- MATBF
    receiving_stock_material_code               text                  ,  -- UMMAB
    posting_string_quantities                   text                  ,  -- BUSTM
    posting_string_values                       text                  ,  -- BUSTW
    quantity_updating_indicator                 text                  ,  -- MENGU
    value_updating_indicator                    text                  ,  -- WERTU
    total_valuated_stock                        numeric(15,3)         ,  -- LBKUM
    total_valuated_stock_value_local_currency   numeric(23,2)         ,  -- SALK3
    price_control_indicator                     text                  ,  -- VPRSV
    functional_area                             text                  ,  -- FKBER
    settlement_reference_date_base              date                  ,  -- DABRBZ
    sales_value_excl_vat_local_currency         numeric(23,2)         ,  -- VKWRA
    settlement_reference_date                   date                  ,  -- DABRZ
    automatic_po_created_indicator              text                  ,  -- XBEAU
    delivery_note_quantity                      numeric(15,3)         ,  -- LSMNG
    delivery_note_unit_of_measure               text                  ,  -- LSMEH
    special_stock_valuation_indicator           text                  ,  -- KZBWS
    inspection_lot_status                       text                  ,  -- QINSPST
    original_material_document_item             integer               ,  -- URZEI
    alternative_tax_base_amount_local_currency  numeric(23,2)         ,  -- J_1BEXBASE
    tax_code                                    text                  ,  -- MWSKZ
    tax_jurisdiction_code                       text                  ,  -- TXJCD
    manufacturer_part_material_code             text                  ,  -- EMATN
    goods_issue_revaluation_indicator           text                  ,  -- J_1AGIRUPD
    sales_tax_code                              text                  ,  -- VKMWS
    manufacture_date                            date                  ,  -- HSDAT
    material_staging_indicator                  text                  ,  -- BERKZ
    material_wbs_element_internal               text                  ,  -- MAT_PSPNR
    open_value_calculation_indicator            text                  ,  -- XWOFF
    accounting_indicator                        text                  ,  -- BEMOT
    business_process_code                       text                  ,  -- PRZNR
    supplying_vendor_number                     text                  ,  -- LLIEF
    activity_type_code                          text                  ,  -- LSTAR
    vendor_stock_valuation_indicator            text                  ,  -- XOBEW
    grant_number                                text                  ,  -- GRANT_NBR
    stock_type_modification                     text                  ,  -- ZUSTD_T156M
    gts_stock_type                              text                  ,  -- SPE_GTS_STOCK_TY
    earmarked_funds_document_number             text                  ,  -- KBLNR
    earmarked_funds_document_item               integer               ,  -- KBLPOS
    mseg_transaction_event_type_code            text                  ,  -- VGART_MKPF
    mseg_posting_date                           date                  ,  -- BUDAT_MKPF
    mseg_entry_date                             date                  ,  -- CPUDT_MKPF
    mseg_entry_time                             time                  ,  -- CPUTM_MKPF
    mseg_created_by_username                    text                  ,  -- USNAM_MKPF
    mseg_reference_document_number              text                  ,  -- XBLNR_MKPF
    posting_transaction_code                    text                  ,  -- TCODE2_MKPF
    delivery_number                             text                  ,  -- VBELN_IM
    delivery_item_number                        integer               ,  -- VBELP_IM
    stock_segment                               text                  ,  -- SGT_SCAT
    receiving_stock_segment                     text                  ,  -- SGT_UMSCAT
    requirement_segment                         text                  ,  -- SGT_RCAT
    excise_duty_status_code                     text                  ,  -- /BEV2/ED_KZ_VER
    excise_duty_changed_by_user                 text                  ,  -- /BEV2/ED_USER
    excise_duty_changed_date                    date                  ,  -- /BEV2/ED_AEDAT
    excise_duty_changed_time                    time                  ,  -- /BEV2/ED_AETIM
    subcontracting_stock_owner                  text                  ,  -- DISUB_OWNER
    completion_mark_indicator                   text                  ,  -- COMPL_MARK
    adjust_crq_suppression_indicator            text                  ,  -- FZGLS_MARK
    adjust_item_indicator                       text                  ,  -- ETANP_MARK
    dialog_box_indicator                        text                  ,  -- POPUP_MARK
    non_deductible_input_tax_local_currency     numeric(23,2)         ,  -- OINAVNW
    oil_condition_code                          text                  ,  -- OICONDCOD
    condition_key_secondary                     text                  ,  -- CONDI
    row_restoration_reason                      text                  ,  -- -
    document_date_quarantine_reason             varchar(32)           ,  -- -
    document_date_source_value                  text                  ,  -- -
    sign_normalization_reason                   varchar(48)           ,  -- -
    extraction_system                           varchar(32) NOT NULL  ,  -- -
    t_code                                      varchar(16) NOT NULL  ,  -- -
    dataset_id                                  varchar(32) NOT NULL  ,  -- -
    extraction_run_id                           varchar(32) NOT NULL  ,  -- -
    extraction_job_number                       varchar(32)           ,  -- -
    extraction_job_period                       varchar(64)           ,  -- -
    original_source_file                        text NOT NULL         ,  -- -
    original_source_row_number                  integer NOT NULL      ,  -- -,
    -- One flag per date column: a rejected date is NULLed AND flagged, never silently blank.
    posting_date_quarantined                       boolean NOT NULL DEFAULT false,
    entry_date_quarantined                         boolean NOT NULL DEFAULT false,
    document_date_quarantined                      boolean NOT NULL DEFAULT false,
    shelf_life_expiration_date_quarantined         boolean NOT NULL DEFAULT false,
    settlement_reference_date_base_quarantined     boolean NOT NULL DEFAULT false,
    settlement_reference_date_quarantined          boolean NOT NULL DEFAULT false,
    manufacture_date_quarantined                   boolean NOT NULL DEFAULT false,
    mseg_posting_date_quarantined                  boolean NOT NULL DEFAULT false,
    mseg_entry_date_quarantined                    boolean NOT NULL DEFAULT false,
    excise_duty_changed_date_quarantined           boolean NOT NULL DEFAULT false,
    -- Provenance. All NOT NULL: provenance is never fabricated.
    dataset_version_id                             varchar(64)    NOT NULL,
    import_run_id                                  varchar(64)    NOT NULL,
    source_file_id                                 varchar(128)   NOT NULL,
    mapping_version                                varchar(64)    NOT NULL,
    source_record_number                           bigint         NOT NULL,
    created_at                                     timestamptz    NOT NULL DEFAULT now(),
    CONSTRAINT mb51_posting_date_quarantine CHECK (
        NOT (posting_date_quarantined AND posting_date IS NOT NULL)),
    CONSTRAINT mb51_entry_date_quarantine CHECK (
        NOT (entry_date_quarantined AND entry_date IS NOT NULL)),
    CONSTRAINT mb51_document_date_quarantine CHECK (
        NOT (document_date_quarantined AND document_date IS NOT NULL)),
    CONSTRAINT mb51_shelf_life_expiration_date_quarantine CHECK (
        NOT (shelf_life_expiration_date_quarantined AND shelf_life_expiration_date IS NOT NULL)),
    CONSTRAINT mb51_settlement_reference_date_base_quarantine CHECK (
        NOT (settlement_reference_date_base_quarantined AND settlement_reference_date_base IS NOT NULL)),
    CONSTRAINT mb51_settlement_reference_date_quarantine CHECK (
        NOT (settlement_reference_date_quarantined AND settlement_reference_date IS NOT NULL)),
    CONSTRAINT mb51_manufacture_date_quarantine CHECK (
        NOT (manufacture_date_quarantined AND manufacture_date IS NOT NULL)),
    CONSTRAINT mb51_mseg_posting_date_quarantine CHECK (
        NOT (mseg_posting_date_quarantined AND mseg_posting_date IS NOT NULL)),
    CONSTRAINT mb51_mseg_entry_date_quarantine CHECK (
        NOT (mseg_entry_date_quarantined AND mseg_entry_date IS NOT NULL)),
    CONSTRAINT mb51_excise_duty_changed_date_quarantine CHECK (
        NOT (excise_duty_changed_date_quarantined AND excise_duty_changed_date IS NOT NULL)),
    -- The package's own quarantine is consistent with ours: a reason means no date.
    CONSTRAINT mb51_document_date_reason CHECK (
        document_date_quarantine_reason IS NULL OR document_date IS NULL),
    -- The 1885 sign normalisation is SAP's MB51 convention for credit ('H') rows only.
    CONSTRAINT mb51_sign_normalization_only_on_credit CHECK (
        sign_normalization_reason IS NULL OR debit_credit_indicator = 'H'),
    CONSTRAINT mb51_source_record_positive CHECK (source_record_number > 0),
    CONSTRAINT mb51_debit_credit CHECK (debit_credit_indicator IN ('S', 'H')),
    CONSTRAINT mb51_currency_iso CHECK (local_currency_code ~ '^[A-Z]{3}$')
)
"""

_POLICIES = (
    "ALTER TABLE logistics.material_document_item ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE logistics.material_document_item FORCE ROW LEVEL SECURITY",
    """
    CREATE POLICY mb51_company_scope
        ON logistics.material_document_item FOR SELECT
     USING (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
    """
    CREATE POLICY mb51_insert_scope
        ON logistics.material_document_item FOR INSERT
   WITH CHECK (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
)

_GRANTS = (
    "GRANT USAGE ON SCHEMA logistics TO sap_app, sap_reporting, sap_worker",
    "GRANT SELECT ON logistics.material_document_item TO sap_app",
    "GRANT SELECT ON logistics.material_document_item TO sap_reporting",
    "GRANT INSERT, SELECT ON logistics.material_document_item TO sap_worker",
    "GRANT USAGE, SELECT ON SEQUENCE logistics.material_document_item_fact_id_seq TO sap_worker",
)

_FENCE = """
CREATE TRIGGER trg_fence_material_document_item
    BEFORE INSERT OR UPDATE ON logistics.material_document_item
    FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()
"""

#: The scope index ends in `fact_id` so a `(posting_date, fact_id)` keyset reads it in order once
#: `(t_code, company_code)` is stated - the measured ME2K lesson.
_INDEXES = (
    """CREATE INDEX mb51_scope ON logistics.material_document_item
         (t_code, company_code, posting_date, fact_id)""",
    """CREATE INDEX mb51_document ON logistics.material_document_item
         (t_code, company_code, material_document_number, material_document_year)""",
    """CREATE INDEX mb51_material ON logistics.material_document_item
         (t_code, company_code, material_code, posting_date)""",
)

_COMMENTS = (
    """COMMENT ON TABLE logistics.material_document_item IS
       'Material document items (MB51) over MSEG/MKPF, companies 1885 and 6400. All 227 columns '
       'of the verified Data/MB51 package plus 4 records restored from SAP job exports. '
       'Read-only archived data; no runtime role holds UPDATE or DELETE.'""",
    """COMMENT ON COLUMN logistics.material_document_item.row_restoration_reason IS
       'Set on exactly 4 rows (runs 416 and 775) loaded from SAP''s unchanged job export because '
       'the extraction app never wrote them. Owner instruction 2026-12-07.'""",
    """COMMENT ON COLUMN logistics.material_document_item.sign_normalization_reason IS
       'Set on the 10,291 company-1885 credit rows whose 8 MB51-signed fields were negated by the '
       'package, verified equal to SAP''s own MB51 report output.'""",
    """COMMENT ON COLUMN logistics.material_document_item.document_date IS
       'SOURCED from BLDAT. NULL with document_date_quarantined = true in 112 rows (41 SAP '
       'internal ISO-like, 71 implausible year); the delivered value is in '
       'document_date_source_value.'""",
    """COMMENT ON COLUMN logistics.material_document_item.extraction_system IS
       'The package lineage value (SAP_GEP / SAP_GEI_900). source_system is the RLS scope column.'""",
)


def upgrade() -> None:
    bind = op.get_bind()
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
    rls = bind.exec_driver_sql(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE oid = 'logistics.material_document_item'::regclass"
    ).one()
    if not (rls[0] and rls[1]):
        raise RuntimeError(
            f"logistics.material_document_item has relrowsecurity={rls[0]}, relforcerowsecurity={rls[1]}. "
            f"Refusing to leave an unprotected fact table."
        )
    policies = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_policy WHERE polrelid = 'logistics.material_document_item'::regclass"
    ).scalar_one()
    if policies != 2:
        raise RuntimeError(f"expected 2 policies (SELECT + INSERT scope), found {policies}")
    fenced = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_trigger WHERE tgrelid = 'logistics.material_document_item'::regclass AND NOT tgisinternal"
    ).scalar_one()
    if fenced != 1:
        raise RuntimeError(f"expected 1 fencing trigger, found {fenced}")
    writable = bind.exec_driver_sql(
        "SELECT grantee, privilege_type FROM information_schema.role_table_grants "
        " WHERE table_schema = 'logistics' AND table_name = 'material_document_item' "
        "   AND privilege_type IN ('UPDATE', 'DELETE') AND grantee <> 'postgres'"
    ).fetchall()
    if writable:
        raise RuntimeError(f"runtime roles hold UPDATE/DELETE: {writable}")
    stored = bind.exec_driver_sql(
        "SELECT count(*) FROM information_schema.columns "
        " WHERE table_schema = 'logistics' AND table_name = 'material_document_item' "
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
    covered = bind.exec_driver_sql(
        "SELECT count(*) FROM sap_config.v_rls_coverage "
        " WHERE schema_name = 'logistics' AND table_name = 'material_document_item'"
    ).scalar_one()
    if covered != 1:
        raise RuntimeError("sap_config.v_rls_coverage does not list the MB51 fact table")


def downgrade() -> None:
    bind = op.get_bind()
    rows = bind.exec_driver_sql("SELECT EXISTS (SELECT 1 FROM logistics.material_document_item)").scalar_one()
    if rows:
        raise RuntimeError(
            "logistics.material_document_item holds imported rows; refusing to drop archived data in a downgrade. "
            "Retire the dataset version instead."
        )
    bind.exec_driver_sql("DROP TABLE logistics.material_document_item")
