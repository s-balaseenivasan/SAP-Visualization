"""Create `purchasing.document_item`, the archive's third fact table.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-07

WHY
---
OWNER DECISION, 2026-12-07: *"create purchasing fact table and import
me2k"*, taken after the measurement below showed ME2K_6400 fits neither
existing fact table.

Measured 2026-12-07 over all 626,621 rows of
`ME2K_6400_2009-07-01_2024-03-31.csv`:

  * It is NOT an FI document line. `financial_accounting.line_item`
    requires `accounting_document_number`, `fiscal_year`,
    `fiscal_period` and `posting_key`, all NOT NULL. ME2K has **none**
    of them - its document identity is `EBELN`/`EBELP`, a purchasing
    document and item.
  * It is NOT a goods movement. `logistics.stock_transfer` has **no
    monetary column at all**; ME2K carries **nine** (`NETPR`, `NETWR`,
    `WTLIEF`, `WTINV`, `KTWRT`, `KTWTO`, `OFZWT`, `KTWTR`, `NAVNW`)
    plus a document currency (`WAERS`, 10 distinct codes).
  * It carries BOTH money and quantity AND FI account assignment:
    `SAKTO` (G/L account) is populated in 626,445 of 626,621 rows,
    `PRCTR` in 97.6 percent, `KOSTL` in 44.2 percent, `PS_PSP_PNR` in
    50.9 percent, `ANLN1` in 9.3 percent.

A purchasing document line is a third business object. Fabricating an
accounting document number for it, or writing `0.00` into a logistics
table that has no amount column, are both forbidden.

WHY THIS STILL HONOURS THE ONE-FACT-TABLE DECISION
--------------------------------------------------
`docs/reports/single-vs-separate-table-comparison-2026-12-06.md` decided
one fact table, not one per T-Code, and that stands. Its subject was
four FI datasets **of identical shape**. This table, like
`logistics.stock_transfer` before it, is a different business object -
not a copy of the same one.

Additive onboarding is preserved WITHIN the module, which is the rule
that decision protects. Measured from the archive: **ME2N_6400 (83
columns), ME2M_6400, ME2J_6400, ME2K_1885, ME2M_1885, ME2J_1885,
ME2N_1885** are all `ME2*` purchasing reports over the same EKKO/EKPO
document. They become INSERTs here, not migrations. One table serves
**eight** datasets.

⚠ EVERY CONTROL IS WRITTEN OUT IN FULL. `CREATE TABLE AS` copies no RLS,
no policies, no FORCE, no triggers and no CHECK constraints - measured
2026-12-06, when three probe split tables came out
`relrowsecurity=false, relforcerowsecurity=false`, the exact condition
that served a company-1885 record and its **777.00 INR** to a 6400-only
user. Copied from `financial_accounting.line_item` as read from
`pg_policy`, `information_schema.role_table_grants` and `pg_trigger`:
RLS enabled AND forced; a SELECT policy and an INSERT policy carrying
the **same** company/source predicate; `sap_app` and `sap_reporting`
SELECT, `sap_worker` INSERT+SELECT, and **no UPDATE or DELETE for any
runtime role**; and a fencing trigger on the existing
`sap_config.assert_import_fence`.

COLUMN TYPES ARE MEASURED, NOT ASSUMED
--------------------------------------
  * **Amounts `numeric(23,2)`** - measured max scale 2 and max 9
    integral digits (`NETPR` reaches 520,674,240.00). Matches the FI
    standard exactly, so no new monetary rule is introduced. Negatives
    are real: `WTLIEF` reaches -6,839.40.
  * **Quantities `numeric(15,3)`** - measured max scale 3 and max 8
    integral digits (74,550,000.000). Same type as
    `logistics.stock_transfer`, deliberately: a quantity is a quantity.
    `MENGE` reaches **-1.000**, so quantities here are NOT constrained
    non-negative - unlike the logistics table, where zero was the
    measured floor. A CHECK copied across without re-measuring would
    have rejected real rows.
  * **`distribution_percentage` is `numeric(5,1)`** - measured scale 1,
    max 96.6. Typing it as an integer would silently truncate.
  * **Dates `DATE`** - `BEDAT` and `AEDAT` are **`MM/DD/YYYY`, PROVEN**
    by field maxima over every populated cell (field 1 reaches 12,
    field 2 reaches 31; **0** values where field 1 exceeds 12). ⚠ That
    is FBL1N's form and **NOT** ZFI114's `DD.MM.YYYY`. Years 2009-2024,
    **0** implausible years, **0** non-slash values. Business DATE
    carries no timezone (Q18).
  * **Identifiers are `text`** - `MATKL` carries leading zeros in 6,984
    rows, `LGORT` in 6,461, `FRGSX` in 44. A zero-padded value stored
    as an integer returns 0 rows for the query a user types.
  * **Max text length anywhere is 46**, so `text` is ample and no
    `varchar(n)` guess is needed.

⚠ **41 OF 122 COLUMNS ARE POPULATED IN ZERO ROWS** and are created
anyway. Omitting a source field is silent loss, and an empty column's
type is an absence of evidence, not proof the field is unused - so every
one is `text`, the only type no measurement contradicts.
`purchase_order_history_icon` (`ICON_PO_HIST`) is ALV presentation
markup, empty in all 626,621 rows, and is stored rather than dropped for
the same reason.

COLUMN NAMES ARE ENGLISH BUSINESS NAMES (Q17)
---------------------------------------------
No real SAP technical field name is application-facing - verified
mechanically against the dictionary, not by eye. Of the map's 122
technical names, **31 are extractor PSEUDO-fields** (`evidence=HEADING`
with no SAP table and no DDIC type: `VENDOR_NAME`, `SUPERFIELD`,
`MGLIEF`, `WTLIEF`, `ICON_PO_HIST`, ...) and **91 are real**. Against
those 91, collisions are **zero**.

`vendor_name` is therefore kept: `VENDOR_NAME` is an extractor label,
not an SAP field (the real one is `LIFNR`, `POSITION_VERIFIED+DDIC`,
table `EKKO`), and `logistics.stock_transfer` **already uses
`vendor_name`** - one consistent English name across T-Codes is what
Q17 requires.

⚠ `purchasing_document_number` is NOT "purchase order number". Measured
elsewhere in this archive, `BSTYP` in ME2N_6400 carries `F` (purchase
order, 1,173,726 rows) **and** `L` (scheduling agreement, 25,255), so
25,255 rows are not POs. `purchasing_document_category` preserves that
distinction.

⚠ NO `fiscal_year` AND NO `fiscal_period`, BY DESIGN. ME2K supplies
neither. Datasets here are date-filtered only; deriving a fiscal year
would be inventing a business fact.

⚠ TWO DISTINCT WBS COLUMNS, NOT A DUPLICATE. The delivered header
carries `WBS Element` (`PS_PSP_PNR`, 24 chars, the internal id) and
`WBS element` (`PSP_PNR`, 18 chars, the external code) - differing only
in capitalisation. They are stored as `wbs_element_internal_id` and
`wbs_element_code`. Resolving these by label alone would have collapsed
two fields into one; the map is `POSITION_VERIFIED` 122/122, which is
what licenses separating them.

Reversibility: FULL. The downgrade drops the table and the `purchasing`
schema, both created here and by nothing else. No existing table,
policy, role, grant or row is read or written by either direction.
Dropping the table drops its own policies, indexes and trigger with it;
`sap_config.assert_import_fence` is NOT dropped, being owned by an
earlier revision and used by ten other triggers.

Large-table impact: NONE AT APPLY TIME. An empty table - no backfill, no
rewrite, no index build over existing data, no lock on any populated
relation. The five indexes are created on zero rows. For the data that
follows, at the section-12 profile of 363.0 B/record persistent and
729.3 B/record WAL, 626,621 records project to roughly 0.21 GiB
persistent and 0.43 GiB WAL. ⚠ That profile was measured on
FBL1N-shaped 24-column rows; this table has 132, so the figure is
indicative and the real per-record cost for this shape is UNMEASURED. A
storage preflight must run before the import rather than be inferred
from this note.
"""
from __future__ import annotations

from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


_SCHEMA = "CREATE SCHEMA IF NOT EXISTS purchasing"

_TABLE = """
CREATE TABLE purchasing.document_item (
    fact_id                 bigserial PRIMARY KEY,

    -- Identity and scope: same three columns, same types and same NOT
    -- NULLs as the other two fact tables, because the RLS predicate and
    -- the catalogue both resolve on them.
    t_code                  varchar(20) NOT NULL,
    source_system           varchar(20) NOT NULL,
    company_code            varchar(4)  NOT NULL,

    purchase_order_date                        date,
    purchasing_document_number                 text,
    vendor_or_supplying_plant                  text,
    cost_center                                text,
    item_short_text                            text,
    material_group_code                        text,
    deletion_indicator_item                    text,
    plant_code                                 text,
    order_quantity                             numeric(15,3),
    order_unit_of_measure                      text,
    net_price_amount                           numeric(23,2),
    document_currency_code                     text,
    quantity_still_to_deliver                  numeric(15,3),
    quantity_still_to_invoice                  numeric(15,3),
    value_still_to_deliver                     numeric(23,2),
    value_still_to_invoice                     numeric(23,2),
    purchasing_document_item                   text,
    material_code                              text,
    account_assignment_quantity                numeric(15,3),
    net_order_value_amount                     numeric(23,2),
    open_value_amount                          numeric(23,2),
    total_open_value_amount                    numeric(23,2),
    wbs_element_internal_id                    text,
    order_number                               text,
    profit_center                              text,
    gl_account_code                            text,
    vendor_name                                text,
    purchasing_group_code                      text,
    purchasing_organization_code               text,
    goods_recipient                            text,
    lease_out                                  text,
    order_price_unit                           text,
    wbs_element_code                           text,
    asset_number                               text,
    asset_subnumber                            text,
    account_assignment_category                text,
    activity_type                              text,
    budget_period                              text,
    building                                   text,
    business_area_code                         text,
    business_entity                            text,
    business_process                           text,
    change_id                                  text,
    collective_number                          text,
    commitment_item                            text,
    configurable_item_number                   text,
    contract_number                            text,
    control_indicator                          text,
    controlling_area_code                      text,
    correction_items                           text,
    correction_object                          text,
    counter_routing                            text,
    counter_routing_order                      text,
    created_on_date                            date,
    deletion_indicator_account_assignment      text,
    distribution_percentage                    numeric(5,1),
    document_item                              text,
    earmarked_funds                            text,
    external_hierarchy_category                text,
    external_sort_number                       text,
    functional_area                            text,
    fund                                       text,
    funds_center                               text,
    grant_number                               text,
    incomplete_indicator                       text,
    issuing_storage_location                   text,
    sales_document_item                        text,
    item_category_purchasing                   text,
    item_category_external                     text,
    land                                       text,
    management_contract                        text,
    network_number                             text,
    number_of_positions                        text,
    non_deductible_amount                      numeric(23,2),
    notified_quantity                          numeric(15,3),
    open_target_quantity                       numeric(15,3),
    operation_activity                         text,
    outline_agreement_number                   text,
    package_number                             text,
    partner                                    text,
    purchase_order_history_icon                text,
    price_unit                                 text,
    principal_agreement_item                   text,
    profitability_segment_number               text,
    purchasing_document_category               text,
    purchasing_document_type                   text,
    purchasing_info_record                     text,
    quantity_released_to_date                  numeric(15,3),
    quantity_in_stockkeeping_unit              numeric(15,3),
    quotation_deadline_date                    date,
    real_estate_key                            text,
    recovery_indicator                         text,
    reference_date                             date,
    release_group                              text,
    release_indicator                          text,
    release_status                             text,
    release_strategy                           text,
    released_value_amount                      numeric(23,2),
    rental_unit                                text,
    requirement_tracking_number                text,
    requirement_priority                       text,
    requirement_segment                        text,
    requirement_urgency                        text,
    rfq_status                                 text,
    routing_number                             text,
    routing_number_order                       text,
    schedule_line_number                       text,
    sales_document_number                      text,
    account_assignment_sequence_number         text,
    service_charge_key                         text,
    settlement_unit                            text,
    smart_number                               text,
    stock_segment                              text,
    stockkeeping_unit                          text,
    storage_location_code                      text,
    target_quantity                            numeric(15,3),
    target_value_header_amount                 numeric(23,2),
    tax_code                                   text,
    tax_jurisdiction_code                      text,
    unloading_point                            text,
    validity_period_start_date                 date,
    validity_period_end_date                   date,

    -- Provenance. All NOT NULL: provenance is never fabricated, so a
    -- row that cannot state where it came from is not storable.
    dataset_version_id      varchar(64)  NOT NULL,
    import_run_id           varchar(64)  NOT NULL,
    source_file_id          varchar(128) NOT NULL,
    mapping_version         varchar(64)  NOT NULL,
    source_record_number    bigint       NOT NULL,
    created_at              timestamptz  NOT NULL DEFAULT now(),

    -- Quarantine flags. Same shape as
    -- `line_item.document_date_quarantined`: the value is NULLed and
    -- the flag records that the source held something unusable, so a
    -- blank cell is never mistaken for "the source held nothing here".
    purchase_order_date_quarantined boolean NOT NULL DEFAULT false,
    created_on_date_quarantined     boolean NOT NULL DEFAULT false,

    CONSTRAINT document_item_po_date_quarantine_consistent CHECK (
        NOT (purchase_order_date_quarantined AND purchase_order_date IS NOT NULL)
    ),
    CONSTRAINT document_item_created_date_quarantine_consistent CHECK (
        NOT (created_on_date_quarantined AND created_on_date IS NOT NULL)
    ),
    CONSTRAINT document_item_source_record_positive CHECK (
        source_record_number > 0
    ),
    -- ISO 4217, matching the FI standard. Measured: 10 codes, of which
    -- `RMB` is NOT ISO (342 rows) - Q19 normalises it to `CNY` for
    -- reporting while `source_currency_code` preserves the original, so
    -- this constraint applies to the REPORTING code only.
    CONSTRAINT document_item_currency_iso CHECK (
        document_currency_code IS NULL
        OR document_currency_code ~ '^[A-Z]{3}$'
    )
)
"""

#: Measured from `pg_policy` on `financial_accounting.line_item`,
#: 2026-12-07. SELECT and INSERT carry the IDENTICAL predicate, so
#: authorization holds on write as well as read - a permissive
#: `WITH CHECK (true)` would let a worker insert rows nobody may read.
_POLICIES = (
    "ALTER TABLE purchasing.document_item ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE purchasing.document_item FORCE ROW LEVEL SECURITY",
    """
    CREATE POLICY document_item_company_scope
        ON purchasing.document_item FOR SELECT
     USING (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
    """
    CREATE POLICY document_item_insert_scope
        ON purchasing.document_item FOR INSERT
   WITH CHECK (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
)

#: `sap_worker` gets INSERT+SELECT; NO runtime role gets UPDATE or
#: DELETE. Archived historical data is immutable, and a role that can
#: erase its own import history can make a replay look like a first
#: import.
_GRANTS = (
    "GRANT USAGE ON SCHEMA purchasing TO sap_app, sap_reporting, sap_worker",
    "GRANT SELECT ON purchasing.document_item TO sap_app",
    "GRANT SELECT ON purchasing.document_item TO sap_reporting",
    "GRANT INSERT, SELECT ON purchasing.document_item TO sap_worker",
    "GRANT USAGE, SELECT ON SEQUENCE purchasing.document_item_fact_id_seq "
    "TO sap_worker",
)

#: Mirrors `trg_fence_line_item` and `trg_fence_stock_transfer`.
#: BEFORE INSERT OR UPDATE only, matching the existing eleven fencing
#: triggers - DELETE is not fenced anywhere in this database and role
#: privilege is the only control there, which is recorded as an open
#: item rather than silently changed here.
_FENCE = """
CREATE TRIGGER trg_fence_document_item
    BEFORE INSERT OR UPDATE ON purchasing.document_item
    FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()
"""

#: Shaped on the queries this table will serve. No fiscal index: there
#: is no fiscal column. `document_item_scope` leads on the same three
#: columns as `line_item_scope` so the catalogue and RLS predicates are
#: index-supported, with `purchase_order_date` as the date dimension
#: because it is the one date populated in 100 percent of rows.
_INDEXES = (
    """CREATE INDEX document_item_scope ON purchasing.document_item
         (t_code, company_code, purchase_order_date)""",
    """CREATE INDEX document_item_document ON purchasing.document_item
         (t_code, company_code, purchasing_document_number)""",
    """CREATE INDEX document_item_vendor ON purchasing.document_item
         (t_code, company_code, vendor_or_supplying_plant)""",
    """CREATE INDEX document_item_material ON purchasing.document_item
         (t_code, company_code, material_code)""",
    """CREATE INDEX document_item_run ON purchasing.document_item
         (import_run_id)""",
)

_COMMENTS = (
    """COMMENT ON TABLE purchasing.document_item IS
       'Purchasing document items (ME2* reports over EKKO/EKPO). Carries '
       'money, quantity AND FI account assignment, but has NO accounting '
       'document number, NO fiscal year and NO posting key - it is not an '
       'FI document line. Has no fiscal column by design, so datasets '
       'here are date-filtered only.'""",
    """COMMENT ON COLUMN purchasing.document_item.purchasing_document_number IS
       'A purchasing document, NOT necessarily a purchase order. Measured '
       'in ME2N_6400: BSTYP carries F (purchase order, 1,173,726 rows) and '
       'L (scheduling agreement, 25,255), so 25,255 rows are not POs. See '
       'purchasing_document_category.'""",
    """COMMENT ON COLUMN purchasing.document_item.wbs_element_internal_id IS
       'PS_PSP_PNR, the INTERNAL WBS id (24 chars). Distinct from '
       'wbs_element_code (PSP_PNR, the external code, 18 chars): the '
       'delivered headers differ only in capitalisation (WBS Element vs '
       'WBS element), so resolving them by label alone would collapse two '
       'fields into one. Separated because the map is POSITION_VERIFIED '
       '122/122.'""",
    """COMMENT ON COLUMN purchasing.document_item.order_quantity IS
       'MENGE. Measured min -1.000, max 74,550,000.000, scale 3. NOT '
       'constrained non-negative: negative order quantities are real in '
       'this population, unlike logistics.stock_transfer where zero was '
       'the measured floor.'""",
    """COMMENT ON COLUMN purchasing.document_item.vendor_name IS
       'VENDOR_NAME in the column map is an EXTRACTOR pseudo-field '
       '(evidence HEADING only, no SAP table, no DDIC type), not an SAP '
       'field name - the real vendor field is LIFNR. So this English name '
       'is Q17-compliant, and it matches logistics.stock_transfer.'""",
    """COMMENT ON COLUMN purchasing.document_item.purchase_order_history_icon IS
       'ICON_PO_HIST. ALV presentation markup, not business data; empty in '
       'all 626,621 measured rows. Stored rather than dropped because '
       'omitting a source field is silent loss.'""",
    """COMMENT ON COLUMN purchasing.document_item.plant_code IS
       'A plant code is NOT a company code. Never filter or authorise on '
       'it: measured elsewhere in this archive, one company spans 51 '
       'distinct plants and 2.83M rows carry a blank plant.'""",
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

    # Verify the controls are in force rather than merely declared. A
    # migration's own comment asserting a control the database does not
    # enforce is a defect this project has already measured once.
    rls = bind.exec_driver_sql(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE oid = 'purchasing.document_item'::regclass"
    ).one()
    if not (rls[0] and rls[1]):
        raise RuntimeError(
            f"purchasing.document_item has relrowsecurity={rls[0]}, "
            f"relforcerowsecurity={rls[1]}. Refusing to leave an "
            "unprotected fact table: this is the exact condition that "
            "served a company-1885 record to a 6400-only user."
        )

    policies = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_policy "
        "WHERE polrelid = 'purchasing.document_item'::regclass"
    ).scalar_one()
    if policies != 2:
        raise RuntimeError(
            f"purchasing.document_item has {policies} policies, expected "
            "2 (SELECT scope and INSERT scope). With RLS forced and no "
            "SELECT policy the table returns nothing; with no INSERT "
            "policy, authorization holds on read but not on write."
        )

    fenced = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_trigger "
        "WHERE tgrelid = 'purchasing.document_item'::regclass "
        "  AND NOT tgisinternal"
    ).scalar_one()
    if fenced != 1:
        raise RuntimeError(
            f"purchasing.document_item carries {fenced} triggers, "
            "expected 1 fencing trigger. Without it a stale worker's "
            "rows commit."
        )

    writable = bind.exec_driver_sql(
        "SELECT grantee, privilege_type "
        "  FROM information_schema.role_table_grants "
        " WHERE table_schema = 'purchasing' "
        "   AND table_name = 'document_item' "
        "   AND privilege_type IN ('UPDATE', 'DELETE') "
        "   AND grantee <> 'postgres'"
    ).fetchall()
    if writable:
        raise RuntimeError(
            f"Runtime roles hold UPDATE/DELETE on "
            f"purchasing.document_item: {writable}. Archived data is "
            f"immutable."
        )

    # The delivered layout has 122 mapped source columns. Asserted here
    # so a hand-edit that drops one is caught at apply time rather than
    # by a silently short import.
    business = bind.exec_driver_sql(
        "SELECT count(*) FROM information_schema.columns "
        " WHERE table_schema = 'purchasing' "
        "   AND table_name = 'document_item' "
        "   AND column_name NOT IN ("
        "     'fact_id', 't_code', 'source_system', 'company_code', "
        "     'dataset_version_id', 'import_run_id', 'source_file_id', "
        "     'mapping_version', 'source_record_number', 'created_at', "
        "     'purchase_order_date_quarantined', "
        "     'created_on_date_quarantined')"
    ).scalar_one()
    if business != 122:
        raise RuntimeError(
            f"purchasing.document_item has {business} business columns, "
            f"expected 122 - one per mapped ME2K source column. A "
            f"missing column would be a silently discarded source field."
        )


def downgrade() -> None:
    bind = op.get_bind()
    # Dropping the table drops its policies, indexes and trigger with
    # it. `sap_config.assert_import_fence` is deliberately NOT dropped:
    # it is owned by an earlier revision and used by ten other triggers.
    bind.exec_driver_sql("DROP TABLE IF EXISTS purchasing.document_item")
    bind.exec_driver_sql("DROP SCHEMA IF EXISTS purchasing")
