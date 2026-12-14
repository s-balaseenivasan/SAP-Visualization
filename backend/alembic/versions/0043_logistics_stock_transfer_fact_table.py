"""Create `logistics.stock_transfer`, the first non-FI fact table.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-07

WHY
---
OWNER DECISION, 2026-12-07: *"create new fact table for logistics"*, taken
after the measurement below made the alternative impossible.

`financial_accounting.line_item` cannot hold ZFI114. Measured 2026-12-07:
that table has **18 NOT NULL columns** built around a financial accounting
line item, and ZFI114_6400 - a stock-transfer / delivery-challan report,
860,426 rows measured - supplies **none** of six of them:

  * `accounting_document_number` - ZFI114's two nearest columns are
    populated in 21.5% (`BELNR_OAC`) and 15.9% (`BELNR_IAC`) of rows.
  * `fiscal_year`, `fiscal_period` - ZFI114 has **no fiscal column at
    all**. Deriving one would be inventing a business fact.
  * `amount_company_currency` - ZFI114 has **no monetary column**. Its
    only numeric measures are quantities in `VRKME` units.
  * `company_currency_code`, `source_currency_code` - **no currency
    column**, and the ISO-4217 CHECK constraints reject a blank.

Writing `0.00` into an amount column for a logistics report would make
`SUM(amount_company_currency)` wrong for any query not filtered by
`t_code`, and this project has already measured an unscoped sum returning
`-740,197,696.72` by adding INR to LKR. Relaxing those NOT NULLs was the
other option and is rejected here: it would remove the constraints that
make 1,531,644 published FI rows trustworthy in order to accommodate a
T-Code that is not FI.

WHY A NEW TABLE IS NOT A REVERSAL OF THE SINGLE-TABLE DECISION
--------------------------------------------------------------
`docs/reports/single-vs-separate-table-comparison-2026-12-06.md` decided
**one fact table, not one per T-Code**, and that decision stands. Its
subject was *four FI datasets of identical shape* - FBL1N, FBL3N, FBL5N -
where splitting would have copied 23 constraints into 851 and turned
additive onboarding into a migration per T-Code.

This table is a different **business object**, not a copy of the same one:
a goods movement with a consignor, a consignee, a vehicle and a quantity,
with no document number, no posting key, no account and no money. Its
constraints are not duplicates of `line_item`'s - there is no currency
pattern to repeat, because there is no currency.

Additive onboarding is preserved **within** the module: every
stock-transfer-shaped T-Code (MB51, ZMM67, and ZFI114 itself) is an
INSERT into this table, not a new migration. The rule the comparison
protects is "no DDL per T-Code", and that still holds.

⚠ THE CONTROLS ARE WRITTEN OUT IN FULL, DELIBERATELY. `CREATE TABLE AS`
copies **no** RLS, no policies, no FORCE, no triggers and no CHECK
constraints - measured 2026-12-06, when all three probe split tables came
out `relrowsecurity=false, relforcerowsecurity=false`. That is the exact
condition that served a company-1885 record and its **777.00 INR** to a
6400-only user. So this revision declares every control explicitly, copied
from `financial_accounting.line_item` as read from `pg_policy`,
`information_schema.role_table_grants` and `pg_trigger` on 2026-12-07:

  * RLS **enabled AND forced**;
  * `stock_transfer_company_scope` (SELECT) and
    `stock_transfer_insert_scope` (INSERT WITH CHECK) - the same
    company/source predicate on both, so authorization holds on write as
    well as read;
  * grants: `sap_app` SELECT, `sap_reporting` SELECT, `sap_worker`
    INSERT+SELECT. **No DELETE and no UPDATE for any runtime role** -
    archived data is immutable.
  * a fencing trigger using the existing `sap_config.assert_import_fence`,
    so a stale worker's rows roll back with its batch exactly as on
    `line_item`.

COLUMN TYPES ARE MEASURED, NOT ASSUMED
--------------------------------------
Profiled over all 860,426 rows of
`ZFI114_6400_Jul2009-Mar2024_all_lines.csv` on 2026-12-07:

  * **Identifiers are `text`, never numeric.** Leading zeros are
    pervasive and significant: `P.O Number` carries them in 860,424 of
    860,426 rows, `Customer Number` in all 860,425, `Vendor Number` in
    all 389,795. A zero-padded value stored as an integer returns 0 rows
    for the query a user actually types.
  * **Quantities are `numeric(15,3)`.** Measured max 160,050 and max
    scale 3 across `DC Qty`, `PGI Qty` and `MIGO Qty`. `numeric`, never
    `float`.
  * **Dates are `DATE`.** All six date columns are `DD.MM.YYYY` dot form,
    100% consistent, **zero** exceptions - no slash form at all, so the
    `MM/DD` vs `DD/MM` ambiguity that forced `DateForm` to drop its
    "slash" member does not arise here. Business DATE fields carry no
    timezone (Q18 exemption).
  * **`lorry_receipt_date` is `text`, NOT a date.** Measured values
    include `'03'`, `'1'`, `'23998'`, `'6854'` among 40,128 populated -
    it is not a date column despite its name. Typing it as `DATE` would
    quarantine or lose real source values.
  * **`vehicle_number` is `text` and wide.** Measured contents include
    `'MAIL FROM K.SURESHKUMAR - 20.06.2016'` and
    `'From: KRISHNAN, SURESHKUMAR'` - free text up to 68 characters.

NO COLUMN IS DROPPED FOR BEING EMPTY. Seven ZFI114 columns are populated
in **zero** rows (`Way Bill No`, `Nature of Transaction`, `Final Nature of
Transaction`, `ESUGAM NO`, `Form 49`, `Vendor Name`, `Remarks`). They are
created anyway: omitting them would be silently discarding source fields,
and an empty column's type is an absence of evidence, not proof the field
is unused. They are typed `text` for exactly that reason - no measurement
licenses anything narrower.

COLUMN NAMES ARE ENGLISH BUSINESS NAMES (Q17)
---------------------------------------------
No SAP technical field name is application-facing. US spelling. The SAP
names (`BLDAT`, `IPLANT`, `LFIMG`, ...) survive only as provenance in
`sap_config.source_column_mapping`, which this revision does not write -
mapping approval is a separate owner act.

⚠ `fiscal_year` AND `fiscal_period` ARE ABSENT BY DESIGN, NOT BY OMISSION.
ZFI114 has no fiscal column, so this table offers none and datasets on it
must be **date-filtered only**. Adding a derived fiscal year later would
be inventing a business fact; if the Extraction Team supplies a real
fiscal field, it arrives as a new column in a new revision.

Reversibility: FULL. The downgrade drops the table and the `logistics`
schema, both created here and by nothing else. No existing table, policy,
role, grant or row is read or written by either direction. Dropping the
table drops its own policies, indexes and trigger with it; the shared
function `sap_config.assert_import_fence` is **not** dropped, since it is
owned by an earlier revision and used by nine other triggers.

Large-table impact: NONE AT APPLY TIME. This creates an empty table - no
backfill, no rewrite, no index build over existing data, no lock on any
populated relation. The five indexes are created on zero rows. Sizing for
the data that will follow is measured, not assumed: at the §12 profile of
363.0 B/record persistent and 729.3 B/record WAL, ZFI114's 860,426 rows
project to approximately 0.29 GiB persistent and 0.58 GiB WAL. ⚠ That
profile was measured on **FBL1N-shaped** rows (24 columns); this table has
56, so the figure is indicative and the real per-record cost for this
shape is **unmeasured**. A storage preflight must run before the import,
not be inferred from this note.
"""
from __future__ import annotations

from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


_SCHEMA = "CREATE SCHEMA IF NOT EXISTS logistics"

_TABLE = """
CREATE TABLE logistics.stock_transfer (
    fact_id                             bigserial PRIMARY KEY,

    -- Identity and scope. Same three columns, same types and same
    -- NOT NULLs as `financial_accounting.line_item`, because the RLS
    -- predicate and the catalogue both resolve on them.
    t_code                              varchar(20)  NOT NULL,
    source_system                       varchar(20)  NOT NULL,
    company_code                        varchar(4)   NOT NULL,

    -- Document identity. `delivery_challan_number` is the report's own
    -- document; it is NOT an accounting document and must never be
    -- joined to one. Nullable: measured populated in 729,440 of
    -- 860,426 rows.
    delivery_challan_number             text,
    delivery_challan_item               text,
    delivery_challan_date               date,
    delivery_challan_quantity           numeric(15,3),

    -- Plants. Owner rule: a plant code is NOT a company code and must
    -- never be used to filter or authorise.
    supplying_plant_code                varchar(10),
    receiving_plant_code                varchar(10),
    procurement_region                  text,

    -- Material.
    material_code                       text,
    material_description                text,
    unit_of_measure                     varchar(10),

    -- Purchasing document. `purchasing_document_number`, not
    -- "purchase order": measured elsewhere in this archive, `BSTYP`
    -- carries both purchase orders and scheduling agreements.
    purchasing_document_number          text,
    purchasing_document_item            text,

    -- Goods issue (PGI) and goods receipt (MIGO).
    goods_issue_document_number         text,
    goods_issue_posting_date            date,
    goods_issue_quantity                numeric(15,3),
    goods_receipt_document_number       text,
    goods_receipt_date                  date,
    goods_receipt_quantity              numeric(15,3),

    -- Statutory forms.
    form_jj_number                      text,
    form_jj_date                        date,
    form_47_serial_number               text,
    form_403_number                     text,
    form_49_number                      text,
    esugam_number                       text,
    way_bill_number                     text,

    -- Transport. `lorry_receipt_date` is text, not date - measured
    -- values include '03', '1', '23998'. `vehicle_number` holds free
    -- text including email prose.
    transporter_name                    text,
    lorry_receipt_number                text,
    lorry_receipt_date                  text,
    vehicle_number                      text,

    -- Consignor / consignee. `*_city` after the measured field
    -- contents, although the delivered heading reads "Address".
    consignor_name                      text,
    consignor_city                      text,
    consignor_state_name                text,
    consignor_region_code               text,
    consignor_tax_registration_number   text,
    consignor_gstin                     text,
    consignee_name                      text,
    consignee_city                      text,
    consignee_state_name                text,
    consignee_region_code               text,
    consignee_tax_registration_number   text,
    consignee_gstin                     text,

    -- Partners.
    vendor_code                         text,
    vendor_name                         text,
    customer_code                       text,

    -- Accounting documents REFERENCED by this logistics record. These
    -- are references out, not this table's own identity: measured
    -- populated in 185,195 and 137,098 of 860,426 rows.
    outbound_invoice_number             text,
    outbound_invoice_date               date,
    outbound_accounting_document_number text,
    inbound_accounting_document_number  text,
    inbound_invoice_posting_date        date,

    -- Classification and free text. All three measured empty in every
    -- row; created because omitting a source field is silent loss.
    transaction_nature                  text,
    final_transaction_nature            text,
    remarks                             text,
    entered_by_user_id                  text,

    -- Provenance. Same four columns as `line_item`, all NOT NULL:
    -- provenance is never fabricated, so a row that cannot state where
    -- it came from is not storable.
    dataset_version_id                  varchar(64)  NOT NULL,
    import_run_id                       varchar(64)  NOT NULL,
    source_file_id                      varchar(128) NOT NULL,
    mapping_version                     varchar(64)  NOT NULL,
    source_record_number                bigint       NOT NULL,
    created_at                          timestamptz  NOT NULL DEFAULT now(),

    -- Quarantine flag for the 6 measured rows whose
    -- `outbound_invoice_date` carries an implausible year (2203, 2204).
    -- Same shape as `line_item.document_date_quarantined`: the value is
    -- NULLed and the flag records that the source held something
    -- unusable, so a blank cell is never mistaken for "the source held
    -- nothing here".
    outbound_invoice_date_quarantined   boolean      NOT NULL DEFAULT false,

    CONSTRAINT stock_transfer_quantities_nonnegative CHECK (
        (delivery_challan_quantity IS NULL OR delivery_challan_quantity >= 0)
        AND (goods_issue_quantity   IS NULL OR goods_issue_quantity   >= 0)
        AND (goods_receipt_quantity IS NULL OR goods_receipt_quantity >= 0)
    ),

    CONSTRAINT stock_transfer_outbound_date_quarantine_consistent CHECK (
        NOT (outbound_invoice_date_quarantined AND outbound_invoice_date IS NOT NULL)
    ),

    CONSTRAINT stock_transfer_source_record_positive CHECK (
        source_record_number > 0
    )
)
"""

#: Measured from `pg_policy` on `financial_accounting.line_item`,
#: 2026-12-07. The SELECT and INSERT predicates are IDENTICAL, so
#: authorization holds on write as well as read - a permissive
#: `WITH CHECK (true)` would let a worker insert rows nobody may read.
_POLICIES = (
    "ALTER TABLE logistics.stock_transfer ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE logistics.stock_transfer FORCE ROW LEVEL SECURITY",
    """
    CREATE POLICY stock_transfer_company_scope
        ON logistics.stock_transfer FOR SELECT
     USING (
        company_code  = ANY (string_to_array(current_setting('app.company_codes',  true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
    """
    CREATE POLICY stock_transfer_insert_scope
        ON logistics.stock_transfer FOR INSERT
   WITH CHECK (
        company_code  = ANY (string_to_array(current_setting('app.company_codes',  true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
)

#: `sap_worker` gets INSERT+SELECT; no runtime role gets UPDATE or
#: DELETE. Archived historical data is immutable, and a role that can
#: erase its own import history can make a replay look like a first
#: import.
_GRANTS = (
    "GRANT USAGE ON SCHEMA logistics TO sap_app, sap_reporting, sap_worker",
    "GRANT SELECT ON logistics.stock_transfer TO sap_app",
    "GRANT SELECT ON logistics.stock_transfer TO sap_reporting",
    "GRANT INSERT, SELECT ON logistics.stock_transfer TO sap_worker",
    "GRANT USAGE, SELECT ON SEQUENCE logistics.stock_transfer_fact_id_seq TO sap_worker",
)

#: Mirrors `trg_fence_line_item`. BEFORE INSERT OR UPDATE only, matching
#: the existing ten fencing triggers - DELETE is not fenced anywhere in
#: this database and role privilege is the only control there, which is
#: recorded as an open item rather than silently changed here.
_FENCE = """
CREATE TRIGGER trg_fence_stock_transfer
    BEFORE INSERT OR UPDATE ON logistics.stock_transfer
    FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()
"""

#: Shaped on the queries this table will actually serve. No fiscal index:
#: there is no fiscal column. `stock_transfer_scope` leads on the same
#: three columns as `line_item_scope` so the catalogue and RLS predicates
#: are index-supported, with the goods-issue posting date as the date
#: dimension because it is the one date populated in 100% of rows.
_INDEXES = (
    """CREATE INDEX stock_transfer_scope ON logistics.stock_transfer
         (t_code, company_code, goods_issue_posting_date)""",
    """CREATE INDEX stock_transfer_challan ON logistics.stock_transfer
         (t_code, company_code, delivery_challan_number)""",
    """CREATE INDEX stock_transfer_material ON logistics.stock_transfer
         (t_code, company_code, material_code)""",
    """CREATE INDEX stock_transfer_purchasing_document ON logistics.stock_transfer
         (t_code, company_code, purchasing_document_number)""",
    """CREATE INDEX stock_transfer_run ON logistics.stock_transfer
         (import_run_id)""",
)

_COMMENTS = (
    """COMMENT ON TABLE logistics.stock_transfer IS
       'Stock transfer / delivery challan goods movements. NOT a financial '
       'accounting table: it carries no G/L account, no posting key, no '
       'account type, no currency and no monetary amount. Quantities are in '
       'unit_of_measure, never money. Has NO fiscal year or period by '
       'design - the source supplies none - so datasets here are '
       'date-filtered only.'""",
    """COMMENT ON COLUMN logistics.stock_transfer.delivery_challan_number IS
       'The report''s own document number. NOT an accounting document and '
       'never joinable to financial_accounting.line_item.'""",
    """COMMENT ON COLUMN logistics.stock_transfer.lorry_receipt_date IS
       'TEXT, NOT A DATE, despite the name. Measured 2026-12-07 over '
       '860,426 ZFI114 rows: 40,128 populated values include ''03'', ''1'', '
       '''23998'' and ''6854''. Typing it as DATE would lose real source '
       'values.'""",
    """COMMENT ON COLUMN logistics.stock_transfer.vehicle_number IS
       'Free text. Measured contents include email prose such as '
       '''MAIL FROM K.SURESHKUMAR - 20.06.2016''.'""",
    """COMMENT ON COLUMN logistics.stock_transfer.outbound_invoice_date_quarantined IS
       'True when the source outbound invoice date was unusable and the '
       'value was NOT stored. Measured 6 such rows in ZFI114_6400 (years '
       '2203, 2204) - SAP data-entry typing slips. The source value is '
       'never repaired from a sibling column: that would fabricate a '
       'business fact.'""",
    """COMMENT ON COLUMN logistics.stock_transfer.supplying_plant_code IS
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

    # Verify the controls are really in force rather than merely
    # declared. A migration's own comment asserting a control that the
    # database does not enforce is a defect this project has already
    # measured once.
    rls = bind.exec_driver_sql(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE oid = 'logistics.stock_transfer'::regclass"
    ).one()
    if not (rls[0] and rls[1]):
        raise RuntimeError(
            f"logistics.stock_transfer has relrowsecurity={rls[0]}, "
            f"relforcerowsecurity={rls[1]}. Refusing to leave an "
            "unprotected fact table: this is the exact condition that "
            "served a company-1885 record to a 6400-only user."
        )

    policies = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_policy "
        "WHERE polrelid = 'logistics.stock_transfer'::regclass"
    ).scalar_one()
    if policies != 2:
        raise RuntimeError(
            f"logistics.stock_transfer has {policies} policies, expected 2 "
            "(SELECT scope and INSERT scope). A table with RLS forced and "
            "no SELECT policy returns nothing; with no INSERT policy, "
            "authorization holds on read but not on write."
        )

    fenced = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_trigger "
        "WHERE tgrelid = 'logistics.stock_transfer'::regclass "
        "  AND NOT tgisinternal"
    ).scalar_one()
    if fenced != 1:
        raise RuntimeError(
            f"logistics.stock_transfer carries {fenced} triggers, expected "
            "1 fencing trigger. Without it a stale worker's rows commit."
        )

    # No runtime role may modify archived rows.
    writable = bind.exec_driver_sql(
        "SELECT grantee, privilege_type "
        "  FROM information_schema.role_table_grants "
        " WHERE table_schema = 'logistics' AND table_name = 'stock_transfer' "
        "   AND privilege_type IN ('UPDATE', 'DELETE') "
        "   AND grantee <> 'postgres'"
    ).fetchall()
    if writable:
        raise RuntimeError(
            f"Runtime roles hold UPDATE/DELETE on logistics.stock_transfer: "
            f"{writable}. Archived data is immutable."
        )


def downgrade() -> None:
    bind = op.get_bind()
    # Dropping the table drops its policies, indexes and trigger with
    # it. `sap_config.assert_import_fence` is deliberately NOT dropped:
    # it is owned by an earlier revision and used by nine other
    # triggers.
    bind.exec_driver_sql("DROP TABLE IF EXISTS logistics.stock_transfer")
    bind.exec_driver_sql("DROP SCHEMA IF EXISTS logistics")
