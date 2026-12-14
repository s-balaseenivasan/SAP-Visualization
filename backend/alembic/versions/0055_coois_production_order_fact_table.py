"""COOIS production order header fact table, production.production_order.

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-08

OWNER DECISION, 2026-12-08 (holds item COOIS-1, approved with "all a prove"): COOIS goes into a
NEW schema `production`, created HERE by Alembic with RLS. NOT `manufacturing`: the package's
handover script `Data/COOIS/schema/01_create_coois_table.sql` creates that schema with no RLS,
and it is never run.

Reversibility: REVERSIBLE while empty. `downgrade` refuses if the table holds rows (archived data
is never dropped by a routine downgrade), then drops the table and the schema it created.

Large-table impact: NONE at apply time; the table is created empty. The COOIS import loads
277,296 rows.

WHAT IS STORED, AND WHAT WAS MEASURED (2026-12-08)
--------------------------------------------------
All 246 columns of the `Data/COOIS` package, whose content was verified cell by cell against the
original `COOIS_6400/deliverables/csv/COOIS_final_dataset.csv` (`scripts/coois_verify_cells.py`:
277,296 rows, 0 content differences). Text columns are LOADED FROM THE ORIGINAL, not the
package, because the package rewrote 49 text cells (TAB/CR/LF -> space). English names: the
package's, owner-approved 2026-12-08. Lineage columns renamed as in `0052`
(`source_system` -> `extraction_system`, `source_file` -> `original_source_file`,
`source_row_no` -> `original_source_row_number`).

Types are the package's, re-measured over every row: every varchar holds its maximum, every
NOT NULL column is populated in all 277,296 rows, quantities fit numeric(15,3) (at most 8
integer digits), amounts numeric(23,2). 91 columns are empty in every row and are created
anyway: never silently discard a source field.

TWO MEASURED VALUE DOMAINS THAT SHAPE THIS TABLE
------------------------------------------------
* `committed_date` (SAP field) is `9999-12-31` in **76,420** rows, SAP's high date, outside
  the project's plausible-year bound (1900-2050). As for ME2N (`0049`), it is QUARANTINED with
  its flag, and no ruling on year 9999 is invented. Because the volume is large, the delivered
  value is ALSO kept in `committed_date_source_value`, so nothing is lost.
* Four `time` columns hold `24:00:00` (up to 262,154 rows): SAP's end of day. PostgreSQL's
  `time` accepts exactly that value, and it is stored as delivered.

Every date column (31) has its own `<column>_quarantined` flag: a date column without one is
where every rejection lands as silent field loss (measured on ME2N).
"""
from __future__ import annotations

from alembic import op

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None

#: 246 package columns + `committed_date_source_value`.
_SOURCE_COLUMNS = 247

#: Every date column; each carries its own `<column>_quarantined` flag.
DATE_COLUMNS = ('actual_finish_date', 'changed_on_date', 'bom_routing_explosion_date', 'best_before_date', 'manufacture_date', 'created_on_date', 'actual_release_date', 'planned_release_date', 'scheduled_release_date', 'programmed_release_date', 'confirmed_finish_date', 'forecast_finish_date', 'programmed_finish_date', 'basic_finish_date', 'scheduled_finish_date', 'committed_date', 'programmed_start_date', 'actual_start_date', 'basic_start_date', 'scheduled_start_date', 'routing_valid_from_date', 'planned_opening_date', 'order_explosion_date', 'outline_finish_date', 'outline_start_date', 'bom_valid_from_date', 'scheduled_on_date', 'custom_wo_acceptation_date', 'custom_project_start_date', 'custom_guard_end_date', 'custom_wo_stop_start_date')

_SCHEMA = "CREATE SCHEMA production AUTHORIZATION sap_migration"

_TABLE = """
CREATE TABLE production.production_order (
    fact_id                                        bigserial PRIMARY KEY,
    -- RLS scope: the same column, type and NOT NULL as every other fact table.
    source_system                                  varchar(32)  NOT NULL,
    order_number                                   varchar(20) NOT NULL,  -- AUFNR
    plant_code                                     varchar(10) NOT NULL,  -- WERKS
    actual_finish_date                             date,  -- GLTRI
    wbs_element_code                               text,  -- PROJN
    material_code                                  text,  -- MATNR
    order_description                              text NOT NULL,  -- KTEXT
    serial_number                                  text,  -- ZSERNR
    material_description                           text,  -- MATXT
    delivered_quantity                             numeric(15,3) NOT NULL,  -- GWEMG
    confirmed_quantity                             numeric(15,3) NOT NULL,  -- IGMNG
    order_type_code                                varchar(10) NOT NULL,  -- AUART
    user_status                                    text,  -- ASTTX
    storage_location_code                          varchar(10),  -- LGORT
    profit_center                                  varchar(20),  -- PRCTR
    system_status                                  text NOT NULL,  -- STTXT
    cum_auto_estimated_costs                       text,  -- /CUM/AUEST
    cum_operation_task_list_no                     text,  -- /CUM/AUFPL_TMP
    cum_construction_measure_no                    text,  -- /CUM/CMNUM
    cum_cu_uuid                                    text,  -- /CUM/CUGUID
    cum_design_guid                                text,  -- /CUM/DESGUID
    cum_design_number                              text,  -- /CUM/DESNUM
    cum_cu_order_indicator                         text,  -- /CUM/INDCU
    cum_internal_cu_number                         text,  -- /CUM/INTCUNR
    cum_planning_plant_code                        varchar(10),  -- /CUM/IWERK_TLSEL
    results_analysis_key                           text,  -- ABGSL
    processing_group                               varchar(10),  -- ABKRS
    requesting_company_code                        varchar(10),  -- ABUKR
    dip_profile                                    text,  -- AD01PROFNR
    address_number                                 text,  -- ADRNRA
    changed_on_date                                date,  -- AEDAT
    last_changed_by                                text,  -- AENAM
    change_number                                  text,  -- AENNR
    changed_at_time                                time NOT NULL,  -- AEZEIT
    requesting_cost_center                         varchar(20),  -- AKSTL
    order_priority                                 varchar(4),  -- APRIO
    request_id                                     text,  -- ATRKZ
    reservation_purchase_req_flag                  varchar(4),  -- AUDISP
    firming_indicator                              text,  -- AUFFX
    bom_routing_explosion_date                     date NOT NULL,  -- AUFLD
    order_category                                 varchar(4) NOT NULL,  -- AUTYP
    variance_key                                   text,  -- AWSLS
    accounting_indicator                           text,  -- BEMOT
    mrp_area                                       varchar(10),  -- BERID
    exact_break_times_flag                         varchar(4),  -- BREAKS
    availability_check_commit_diff                 integer,  -- BSDIF
    availability_check_commit_factor               numeric(15,3),  -- BSFAK
    company_code                                   varchar(10) NOT NULL,  -- BUKRS
    factory_calendar_id                            text,  -- CALID
    cost_collector_key                             text,  -- CCKEY
    additional_days                                integer,  -- CFB_ADTDAYS
    best_before_date                               date,  -- CFB_BBDPI
    manufacture_date                               date,  -- CFB_DATOFM
    shelf_life_time_unit                           text,  -- CFB_LZEIH
    max_storage_period                             integer,  -- CFB_MAXLZ
    batch_number                                   text,  -- CHARG
    claim_creation_control_indicator               text,  -- CLAIM_CONTROL
    co_order_processing_indicator                  text,  -- COLORDPROC
    identical_object_key                           text,  -- CONF_KEY
    yield_to_confirm_quantity                      numeric(15,3),  -- CONF_QUANT
    confirmation_unit_of_measure                   varchar(10),  -- CONF_UNIT
    update_costs_indicator                         text,  -- COSTUPD
    apportionment_structure                        text,  -- CSPLIT
    capacity_sequence_number                       text,  -- CY_SEQNR
    windfarm_description                           text,  -- DESC_PARQUE
    mrp_controller                                 varchar(10),  -- DISPO
    created_on_date                                date NOT NULL,  -- ERDAT
    created_at_time                                time NOT NULL,  -- ERFZEIT
    created_by_username                            text NOT NULL,  -- ERNAM
    equity_type                                    text,  -- ETYPE
    production_supervisor                          varchar(10),  -- FEVOR
    scheduling_margin_key                          varchar(10),  -- FHORI
    release_period_days                            varchar(10),  -- FREIZ
    actual_release_date                            date,  -- FTRMI
    planned_release_date                           date,  -- FTRMP
    scheduled_release_date                         date NOT NULL,  -- FTRMS
    programmed_release_date                        date,  -- FTRPS
    functional_area                                varchar(20),  -- FUNC_AREA
    order_quantity                                 numeric(15,3) NOT NULL,  -- GAMNG
    total_scrap_quantity                           numeric(15,3) NOT NULL,  -- GASMG
    confirmed_finish_date                          date,  -- GETRI
    actual_finish_time                             time NOT NULL,  -- GEUZI
    expected_yield_variance_qty                    numeric(15,3) NOT NULL,  -- GIAMG
    forecast_finish_date                           date,  -- GLTPP
    programmed_finish_date                         date,  -- GLTPS
    basic_finish_date                              date NOT NULL,  -- GLTRP
    scheduled_finish_date                          date NOT NULL,  -- GLTRS
    basic_finish_time                              time NOT NULL,  -- GLUZP
    scheduled_finish_time                          time NOT NULL,  -- GLUZS
    unit_of_measure                                varchar(10) NOT NULL,  -- GMEIN
    business_area                                  varchar(10),  -- GSBER
    committed_date                                 date,  -- GSBTR
    forecast_start_time                            time,  -- GSTPP
    programmed_start_date                          date,  -- GSTPS
    actual_start_date                              date,  -- GSTRI
    basic_start_date                               date NOT NULL,  -- GSTRP
    scheduled_start_date                           date NOT NULL,  -- GSTRS
    actual_start_time                              time NOT NULL,  -- GSUZI
    basic_start_time                               time NOT NULL,  -- GSUZP
    scheduled_start_time                           time NOT NULL,  -- GSUZS
    confirmed_scrap_quantity                       numeric(15,3) NOT NULL,  -- IASMG
    message_type_icon                              text,  -- ICON_MSGTY
    order_kind_icon                                text,  -- ICON_ORDER_KIND
    non_activable_amount                           numeric(23,2),  -- IMP_NO_ACTIVABLE
    investment_profile                             text,  -- IVPRO
    investment_reason                              text,  -- IZWEK
    jib_class                                      text,  -- JV_JIBCL
    jib_subclass_a                                 text,  -- JV_JIBSA
    costing_sheet                                  varchar(20),  -- KALSM
    calendar_selection                             varchar(10),  -- KALSN
    capacity_version                               varchar(10),  -- KAPVERSA
    sales_order_number                             text,  -- KDAUF_AUFK
    sales_order_item                               text,  -- KDPOS_AUFK
    actual_costing_variant                         varchar(10),  -- KLVARI
    planned_costing_variant                        varchar(10),  -- KLVARP
    controlling_area_code                          varchar(10) NOT NULL,  -- KOKRS
    responsible_cost_center                        varchar(20),  -- KOSTV
    settlement_cost_element                        varchar(20),  -- KSTAR
    cost_collector_indicator                       text,  -- KSTEMPF
    availability_check_type                        varchar(4),  -- KZAVC
    project_summary_master_flag                    text,  -- KZERB
    leading_order_number                           text,  -- LEAD_AUFNR
    deletion_flag                                  varchar(4),  -- LOEKZ
    long_text_indicator                            varchar(4),  -- LTEXT
    superior_order_number                          text,  -- MAUFNR
    maximum_order_quantity                         numeric(15,3),  -- MAX_GAMNG
    production_line_1                              text,  -- MDV01
    production_line_2                              text,  -- MDV02
    mes_routing_id                                 text,  -- MES_ROUTINGID
    mill_combination_indicator                     text,  -- MILL_OC_ZUSKZ
    mill_settlement_ratio                          numeric(15,3),  -- MILL_RATIO
    yield_variance_quantity                        numeric(15,3),  -- MIMEZ
    availability_check_message                     text,  -- MSGTY
    no_planned_costs_flag                          text,  -- NOPCOST
    change_object_type                             text,  -- OBJTYPE
    joint_venture_object_type                      text,  -- OTYPE
    routing_change_number                          text,  -- PAENR
    routing_valid_from_date                        date,  -- PDATV
    planned_opening_date                           date,  -- PERTR
    product_cost_collector                         text,  -- PKOSA
    order_explosion_date                           date NOT NULL,  -- PLAUF
    planner_group                                  text,  -- PLGRP
    routing_group_counter                          varchar(10),  -- PLNAL
    routing_application                            varchar(4),  -- PLNAW
    routing_material_code                          text,  -- PLNBEZ
    task_list_unit_of_measure                      varchar(10),  -- PLNME
    routing_group_key                              text,  -- PLNNR
    routing_type                                   varchar(4),  -- PLNTY
    routing_lot_size_to                            numeric(15,3),  -- PLSVB
    routing_lot_size_from                          numeric(15,3),  -- PLSVN
    planning_plant_code                            varchar(10),  -- PLWRK
    outline_finish_date                            date,  -- PNETENDD
    outline_finish_time                            time,  -- PNETENDT
    outline_start_date                             date,  -- PNETSTARTD
    outline_start_time                             time,  -- PNETSTARTT
    rma_sales_order_item                           text,  -- POSNR_RMA
    rma_reference_item                             text,  -- POSNV_RMA
    max_problem_class                              text,  -- PROBCLASS
    production_process_number                      text,  -- PROCNR
    collective_order_indicator                     text,  -- PRODNET
    process_category                               text,  -- PROTY
    percentage_sign                                varchar(4),  -- PROZENT
    inspection_lot_number                          text,  -- PRUEFLOS
    wbs_external_identification                    text,  -- PSPEX
    recovery_indicator                             text,  -- RECID
    reduction_indicator                            text,  -- REDKZ
    reference_order_number                         text,  -- REFNR
    availability_check_result                      text,  -- RETCODE
    revision_level                                 text,  -- REVLV
    rma_sales_document                             text,  -- RMANR
    rework_quantity                                numeric(15,3),  -- RMNGA
    reservation_number                             text,  -- RSNUM
    refurbishment_order_flag                       text,  -- RSORD
    confirmation_number                            text,  -- RUECK
    bom_change_number                              text,  -- SAENR
    run_schedule_header                            text,  -- SAUFNR
    bom_base_unit_of_measure                       varchar(10),  -- SBMEH
    bom_base_quantity                              numeric(15,3),  -- SBMNG
    controlling_area_scope                         varchar(20),  -- SCOPE
    bom_valid_from_date                            date,  -- SDATV
    production_scheduling_profile                  varchar(20),  -- SFCPF
    requirement_segment                            text,  -- SGT_RCAT
    float_after_production_days                    varchar(10),  -- SICHZ
    scheduled_float_after_prod                     numeric(15,3),  -- SICHZ_TRM
    scale_indicator                                text,  -- SIZECL
    bom_lot_size_to                                numeric(15,3),  -- SLSBS
    bom_lot_size_from                              numeric(15,3),  -- SLSVN
    special_stock_indicator                        varchar(4),  -- SOBKZ
    location_plant_code                            varchar(10),  -- SOWRK
    split_status                                   text,  -- SPLSTAT
    status_profile                                 varchar(20),  -- STATS
    bom_alternative                                varchar(10),  -- STLAL
    bom_usage                                      varchar(4),  -- STLAN
    bom_material_code                              text,  -- STLBEZ
    bom_number                                     text,  -- STLNR
    bom_status                                     varchar(10),  -- STLST
    bom_category                                   varchar(4),  -- STLTY
    work_center_object_id                          text,  -- ST_ARBID
    scheduling_note                                varchar(10),  -- TERHW
    scheduling_type                                varchar(4),  -- TERKZ
    scheduled_on_date                              date,  -- TRMDT
    environmental_investment                       text,  -- UMWKZ
    claim_update_trigger                           text,  -- UPDATE_CONTROL
    claim_inconsistent_with_order                  text,  -- UPDATE_NEEDED
    estimated_costs_amount                         numeric(23,2),  -- USER4
    production_version                             varchar(10),  -- VERID
    committed_quantity                             numeric(15,3),  -- VFMNG
    joint_venture_code                             text,  -- VNAME
    float_before_production_days                   varchar(10),  -- VORGZ
    scheduled_float_before_prod                    numeric(15,3),  -- VORGZ_TRM
    sales_document_version                         text,  -- VSNMR_V
    currency_code                                  varchar(3) NOT NULL,  -- WAERS
    overhead_key                                   text,  -- ZSCHL
    custom_ofsc_code                               text,  -- ZZCODCOGA_OFSC
    custom_windfarm_code                           text,  -- ZZCODPARQUE
    custom_text_code                               text,  -- ZZCODTEXTO
    custom_wo_acceptation_date                     date,  -- ZZFECHA_ACEP
    custom_project_start_date                      date,  -- ZZFECHA_INI_PRO
    custom_functional_area                         text,  -- ZZFUNC_AREA
    custom_guard_end_date                          date,  -- ZZF_FIN_GUARDIA
    custom_wo_acceptation_time                     time,  -- ZZHORA_ACEP
    custom_guard_end_time                          time,  -- ZZH_FIN_GUARDIA
    custom_windone_wo_number                       text,  -- ZZIDWINDONE
    custom_xone_wo_number                          text,  -- ZZIDXONE
    custom_line_number                             text,  -- ZZLINEA
    custom_memory_id                               text,  -- ZZMEMORY_ID
    custom_wind_turbine_model                      text,  -- ZZMODELOAERO
    custom_reason_code                             text,  -- ZZMOTIVO
    custom_reason_no_finish_work                   text,  -- ZZMOTNOFIN_TRAB
    custom_running_number                          text,  -- ZZNUMMAQUINA
    custom_father_order_no                         text,  -- ZZOF_PADRE
    custom_acceptation_technician                  text,  -- ZZPERNR_ACEP
    custom_special_project                         text,  -- ZZPROY_ESP
    custom_notification_number                     text,  -- ZZQMNUM
    custom_cost_responsible_person                 text,  -- ZZRESPONS_COSTE
    custom_deviation_responsible                   text,  -- ZZRESPONS_DESV
    custom_created_by_user_id                      text,  -- ZZUSUARIO
    custom_wo_stop_start_date                      date,  -- ZZWO_F_INI_PA
    custom_wo_stop_start_time                      time,  -- ZZWO_H_INI_PA
    custom_sen_ns_sb_number                        text,  -- ZZ_SEN_NS_SB
    source_extract_file                            text NOT NULL,  -- -
    extraction_system                              varchar(32) NOT NULL,  -- -
    t_code                                         varchar(16) NOT NULL,  -- -
    dataset_id                                     varchar(32) NOT NULL,  -- -
    extraction_run_id                              varchar(32) NOT NULL,  -- -
    original_source_file                           text NOT NULL,  -- -
    original_source_row_number                     integer NOT NULL,  -- -
    committed_date_source_value                    text,
    -- One flag per date column: a rejected date is NULLed AND flagged, never silently blank.
    actual_finish_date_quarantined                 boolean NOT NULL DEFAULT false,
    changed_on_date_quarantined                    boolean NOT NULL DEFAULT false,
    bom_routing_explosion_date_quarantined         boolean NOT NULL DEFAULT false,
    best_before_date_quarantined                   boolean NOT NULL DEFAULT false,
    manufacture_date_quarantined                   boolean NOT NULL DEFAULT false,
    created_on_date_quarantined                    boolean NOT NULL DEFAULT false,
    actual_release_date_quarantined                boolean NOT NULL DEFAULT false,
    planned_release_date_quarantined               boolean NOT NULL DEFAULT false,
    scheduled_release_date_quarantined             boolean NOT NULL DEFAULT false,
    programmed_release_date_quarantined            boolean NOT NULL DEFAULT false,
    confirmed_finish_date_quarantined              boolean NOT NULL DEFAULT false,
    forecast_finish_date_quarantined               boolean NOT NULL DEFAULT false,
    programmed_finish_date_quarantined             boolean NOT NULL DEFAULT false,
    basic_finish_date_quarantined                  boolean NOT NULL DEFAULT false,
    scheduled_finish_date_quarantined              boolean NOT NULL DEFAULT false,
    committed_date_quarantined                     boolean NOT NULL DEFAULT false,
    programmed_start_date_quarantined              boolean NOT NULL DEFAULT false,
    actual_start_date_quarantined                  boolean NOT NULL DEFAULT false,
    basic_start_date_quarantined                   boolean NOT NULL DEFAULT false,
    scheduled_start_date_quarantined               boolean NOT NULL DEFAULT false,
    routing_valid_from_date_quarantined            boolean NOT NULL DEFAULT false,
    planned_opening_date_quarantined               boolean NOT NULL DEFAULT false,
    order_explosion_date_quarantined               boolean NOT NULL DEFAULT false,
    outline_finish_date_quarantined                boolean NOT NULL DEFAULT false,
    outline_start_date_quarantined                 boolean NOT NULL DEFAULT false,
    bom_valid_from_date_quarantined                boolean NOT NULL DEFAULT false,
    scheduled_on_date_quarantined                  boolean NOT NULL DEFAULT false,
    custom_wo_acceptation_date_quarantined         boolean NOT NULL DEFAULT false,
    custom_project_start_date_quarantined          boolean NOT NULL DEFAULT false,
    custom_guard_end_date_quarantined              boolean NOT NULL DEFAULT false,
    custom_wo_stop_start_date_quarantined          boolean NOT NULL DEFAULT false,
    -- Provenance. All NOT NULL: provenance is never fabricated.
    dataset_version_id                             varchar(64)    NOT NULL,
    import_run_id                                  varchar(64)    NOT NULL,
    source_file_id                                 varchar(128)   NOT NULL,
    mapping_version                                varchar(64)    NOT NULL,
    source_record_number                           bigint         NOT NULL,
    created_at                                     timestamptz    NOT NULL DEFAULT now(),
    CONSTRAINT coois_actual_finish_date_quarantine CHECK (NOT (actual_finish_date_quarantined AND actual_finish_date IS NOT NULL)),
    CONSTRAINT coois_changed_on_date_quarantine CHECK (NOT (changed_on_date_quarantined AND changed_on_date IS NOT NULL)),
    CONSTRAINT coois_bom_routing_explosion_date_quarantine CHECK (NOT (bom_routing_explosion_date_quarantined AND bom_routing_explosion_date IS NOT NULL)),
    CONSTRAINT coois_best_before_date_quarantine CHECK (NOT (best_before_date_quarantined AND best_before_date IS NOT NULL)),
    CONSTRAINT coois_manufacture_date_quarantine CHECK (NOT (manufacture_date_quarantined AND manufacture_date IS NOT NULL)),
    CONSTRAINT coois_created_on_date_quarantine CHECK (NOT (created_on_date_quarantined AND created_on_date IS NOT NULL)),
    CONSTRAINT coois_actual_release_date_quarantine CHECK (NOT (actual_release_date_quarantined AND actual_release_date IS NOT NULL)),
    CONSTRAINT coois_planned_release_date_quarantine CHECK (NOT (planned_release_date_quarantined AND planned_release_date IS NOT NULL)),
    CONSTRAINT coois_scheduled_release_date_quarantine CHECK (NOT (scheduled_release_date_quarantined AND scheduled_release_date IS NOT NULL)),
    CONSTRAINT coois_programmed_release_date_quarantine CHECK (NOT (programmed_release_date_quarantined AND programmed_release_date IS NOT NULL)),
    CONSTRAINT coois_confirmed_finish_date_quarantine CHECK (NOT (confirmed_finish_date_quarantined AND confirmed_finish_date IS NOT NULL)),
    CONSTRAINT coois_forecast_finish_date_quarantine CHECK (NOT (forecast_finish_date_quarantined AND forecast_finish_date IS NOT NULL)),
    CONSTRAINT coois_programmed_finish_date_quarantine CHECK (NOT (programmed_finish_date_quarantined AND programmed_finish_date IS NOT NULL)),
    CONSTRAINT coois_basic_finish_date_quarantine CHECK (NOT (basic_finish_date_quarantined AND basic_finish_date IS NOT NULL)),
    CONSTRAINT coois_scheduled_finish_date_quarantine CHECK (NOT (scheduled_finish_date_quarantined AND scheduled_finish_date IS NOT NULL)),
    CONSTRAINT coois_committed_date_quarantine CHECK (NOT (committed_date_quarantined AND committed_date IS NOT NULL)),
    CONSTRAINT coois_programmed_start_date_quarantine CHECK (NOT (programmed_start_date_quarantined AND programmed_start_date IS NOT NULL)),
    CONSTRAINT coois_actual_start_date_quarantine CHECK (NOT (actual_start_date_quarantined AND actual_start_date IS NOT NULL)),
    CONSTRAINT coois_basic_start_date_quarantine CHECK (NOT (basic_start_date_quarantined AND basic_start_date IS NOT NULL)),
    CONSTRAINT coois_scheduled_start_date_quarantine CHECK (NOT (scheduled_start_date_quarantined AND scheduled_start_date IS NOT NULL)),
    CONSTRAINT coois_routing_valid_from_date_quarantine CHECK (NOT (routing_valid_from_date_quarantined AND routing_valid_from_date IS NOT NULL)),
    CONSTRAINT coois_planned_opening_date_quarantine CHECK (NOT (planned_opening_date_quarantined AND planned_opening_date IS NOT NULL)),
    CONSTRAINT coois_order_explosion_date_quarantine CHECK (NOT (order_explosion_date_quarantined AND order_explosion_date IS NOT NULL)),
    CONSTRAINT coois_outline_finish_date_quarantine CHECK (NOT (outline_finish_date_quarantined AND outline_finish_date IS NOT NULL)),
    CONSTRAINT coois_outline_start_date_quarantine CHECK (NOT (outline_start_date_quarantined AND outline_start_date IS NOT NULL)),
    CONSTRAINT coois_bom_valid_from_date_quarantine CHECK (NOT (bom_valid_from_date_quarantined AND bom_valid_from_date IS NOT NULL)),
    CONSTRAINT coois_scheduled_on_date_quarantine CHECK (NOT (scheduled_on_date_quarantined AND scheduled_on_date IS NOT NULL)),
    CONSTRAINT coois_custom_wo_acceptation_date_quarantine CHECK (NOT (custom_wo_acceptation_date_quarantined AND custom_wo_acceptation_date IS NOT NULL)),
    CONSTRAINT coois_custom_project_start_date_quarantine CHECK (NOT (custom_project_start_date_quarantined AND custom_project_start_date IS NOT NULL)),
    CONSTRAINT coois_custom_guard_end_date_quarantine CHECK (NOT (custom_guard_end_date_quarantined AND custom_guard_end_date IS NOT NULL)),
    CONSTRAINT coois_custom_wo_stop_start_date_quarantine CHECK (NOT (custom_wo_stop_start_date_quarantined AND custom_wo_stop_start_date IS NOT NULL)),
    CONSTRAINT coois_committed_date_source_value CHECK (
        committed_date_source_value IS NULL OR committed_date_quarantined),
    CONSTRAINT coois_source_record_positive CHECK (source_record_number > 0),
    CONSTRAINT coois_currency_iso CHECK (currency_code ~ '^[A-Z]{3}$')
)
"""

_POLICIES = (
    "ALTER TABLE production.production_order ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE production.production_order FORCE ROW LEVEL SECURITY",
    """
    CREATE POLICY coois_company_scope
        ON production.production_order FOR SELECT
     USING (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
    """
    CREATE POLICY coois_insert_scope
        ON production.production_order FOR INSERT
   WITH CHECK (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
)

_GRANTS = (
    "GRANT USAGE ON SCHEMA production TO sap_app, sap_reporting, sap_worker",
    "GRANT SELECT ON production.production_order TO sap_app",
    "GRANT SELECT ON production.production_order TO sap_reporting",
    "GRANT INSERT, SELECT ON production.production_order TO sap_worker",
    "GRANT USAGE, SELECT ON SEQUENCE production.production_order_fact_id_seq TO sap_worker",
)

_FENCE = """
CREATE TRIGGER trg_fence_production_order
    BEFORE INSERT OR UPDATE ON production.production_order
    FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()
"""

#: The scope index ends in `fact_id`, so a `(basic_start_date, fact_id)` keyset reads it in
#: order once `(t_code, company_code)` is stated (the measured ME2K lesson).
_INDEXES = (
    """CREATE INDEX coois_scope ON production.production_order
         (t_code, company_code, basic_start_date, fact_id)""",
    """CREATE INDEX coois_order ON production.production_order
         (t_code, company_code, order_number)""",
    """CREATE INDEX coois_material ON production.production_order
         (t_code, company_code, material_code, basic_start_date)""",
)

_COMMENTS = (
    """COMMENT ON TABLE production.production_order IS
       'Production order headers (COOIS, PPIOH000), company 6400. All 246 columns of the '
       'verified Data/COOIS package; text columns loaded from the original extract. '
       'Read-only archived data; no runtime role holds UPDATE or DELETE.'""",
    """COMMENT ON COLUMN production.production_order.committed_date IS
       'SOURCED from SAP. NULL with committed_date_quarantined = true where SAP delivered a '
       'date outside 1900-2050 (measured: 76,420 rows, all 9999-12-31, SAP''s high date). '
       'The delivered value is in committed_date_source_value. No ruling on year 9999 exists.'""",
    """COMMENT ON COLUMN production.production_order.committed_date_source_value IS
       'The delivered committed_date where it was quarantined. DERIVED from the source, kept so '
       'a quarantine loses no information.'""",
    """COMMENT ON COLUMN production.production_order.extraction_system IS
       'The package lineage value (SAP_GEP). source_system is the RLS scope column.'""",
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
    rls = bind.exec_driver_sql(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE oid = 'production.production_order'::regclass"
    ).one()
    if not (rls[0] and rls[1]):
        raise RuntimeError("production.production_order is not RLS-enabled and forced")
    policies = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_policy WHERE polrelid = 'production.production_order'::regclass"
    ).scalar_one()
    if policies != 2:
        raise RuntimeError(f"expected 2 policies (SELECT + INSERT scope), found {policies}")
    fenced = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_trigger "
        " WHERE tgrelid = 'production.production_order'::regclass AND NOT tgisinternal"
    ).scalar_one()
    if fenced != 1:
        raise RuntimeError(f"expected 1 fencing trigger, found {fenced}")
    writable = bind.exec_driver_sql(
        "SELECT grantee, privilege_type FROM information_schema.role_table_grants "
        " WHERE table_schema = 'production' AND table_name = 'production_order' "
        "   AND privilege_type IN ('UPDATE', 'DELETE') AND grantee <> 'postgres'"
    ).fetchall()
    if writable:
        raise RuntimeError(f"runtime roles hold UPDATE/DELETE: {writable}")
    stored = bind.exec_driver_sql(
        "SELECT count(*) FROM information_schema.columns "
        " WHERE table_schema = 'production' AND table_name = 'production_order' "
        "   AND column_name NOT IN ("
        "     'fact_id', 'source_system', 'dataset_version_id', 'import_run_id', "
        "     'source_file_id', 'mapping_version', 'source_record_number', 'created_at') "
        "   AND right(column_name, 12) <> '_quarantined'"
    ).scalar_one()
    if stored != _SOURCE_COLUMNS:
        raise RuntimeError(f"{stored} source columns, expected {_SOURCE_COLUMNS}")
    dates = set(bind.exec_driver_sql(
        "SELECT column_name FROM information_schema.columns "
        " WHERE table_schema = 'production' AND table_name = 'production_order' "
        "   AND data_type = 'date'"
    ).scalars().all())
    if dates != set(DATE_COLUMNS):
        raise RuntimeError(f"date columns differ from the flagged set: {dates ^ set(DATE_COLUMNS)}")
    covered = bind.exec_driver_sql(
        "SELECT count(*) FROM sap_config.v_rls_coverage "
        " WHERE schema_name = 'production' AND table_name = 'production_order'"
    ).scalar_one()
    if covered != 1:
        raise RuntimeError("sap_config.v_rls_coverage does not list production.production_order")


def downgrade() -> None:
    bind = op.get_bind()
    rows = bind.exec_driver_sql(
        "SELECT EXISTS (SELECT 1 FROM production.production_order)").scalar_one()
    if rows:
        raise RuntimeError(
            "production.production_order holds imported rows; refusing to drop archived data "
            "in a downgrade. Retire the dataset version instead."
        )
    bind.exec_driver_sql("DROP TABLE production.production_order")
    bind.exec_driver_sql("DROP SCHEMA production RESTRICT")
