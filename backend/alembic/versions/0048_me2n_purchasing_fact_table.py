"""ME2N purchasing fact table, purchasing.me2n.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-07

Reversibility: REVERSIBLE - `downgrade` drops the table it creates and
nothing else. The `purchasing` schema is NOT dropped: revision `0044`
created it for `purchasing.document_item`, which this revision does not
own and must not remove.

Large-table impact: NONE at apply time - the table is created empty.
The ME2N import that follows loads 1,198,981 rows; §12 measured 363.0
B/record persistent and 729.3 B/record WAL on a 24-column FBL1N shape,
so a 69-column row is not covered by that profile and the import's own
preflight is the authority, not this note.

WHY ITS OWN TABLE
-----------------
Owner decision, 2026-12-07. ME2N delivers 83 columns of which 69 are
stored; `purchasing.document_item` (revision `0044`) carries ME2K's 122.
The two overlap but are not the same shape, and the owner chose a
separate table over widening ME2K's.

⚠ THIS IS NOT A COUNTER-EXAMPLE TO "ONE FACT TABLE, NOT ONE PER
T-CODE". That measurement compared one table against three *split from
the same FI shape*, where the constraints and RLS surface would have
been duplicated 37 times. Here the shapes genuinely differ, and the
decision was the owner's.

⚠ EVERY CONTROL IS WRITTEN OUT IN FULL, never `CREATE TABLE AS`, which
copies no RLS, no policies, no FORCE, no triggers and no CHECK
constraints - measured in this project, and it is the exact condition
that served a company-1885 record and its 777.00 INR to a 6400-only
user. `upgrade` then VERIFIES each control is in force rather than
merely declared, because a migration whose own comment asserted
fencing the database did not enforce is a defect already measured here.

COLUMN TYPES ARE MEASURED, NOT ASSUMED
--------------------------------------
Over all 1,198,981 delivered rows, 2026-12-07:

    8 quantity columns   max scale 3, max 8 integer digits  -> numeric(15,3)
    8 amount columns     max scale 2, max 11 integer digits -> numeric(23,2)
    5 date columns                                          -> date
    48 remaining                                            -> text
    unparseable values in all 16 numeric columns: 0

⚠ 7 OF THE 48 TEXT COLUMNS ARE EMPTY IN EVERY DELIVERED ROW and are
created anyway: never silently discard a source field, and a column
absent from the table cannot receive a later extract without a
migration. They are `text` deliberately - an empty column's type is
absence of evidence, and this project has already caught a type rule
that read a day count as a date.

⚠ `price_unit` (PEINH) AND `order_price_unit` (BPRME) ARE TEXT, NOT
AMOUNTS, despite matching an amount-shaped name rule. Measured: PEINH
holds 11 distinct small integers (`1` in 714,280 rows, `0` in 484,179)
and BPRME holds unit codes (`ST`, `UN`, `EA`). Making a count
numeric(23,2) to satisfy a lint is fitting the data to the tool.

⚠ `document_date` AND `purchase_order_date` ARE BOTH PRESENT AND
SEPARATE. They are equal in all 1,198,981 rows, which is evidence and
not equivalence (Q27 pending; the `LIFNR`/`U_LIFNR` precedent). A
single column here would make the archive unable to distinguish them if
the ruling says they differ.
"""
from __future__ import annotations

from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None

_BUSINESS_COLUMNS = 69

_TABLE = """
CREATE TABLE purchasing.me2n (
    fact_id                 bigserial PRIMARY KEY,

    -- Identity and scope: the same three columns, types and NOT NULLs
    -- as every other fact table, because the RLS predicate and the
    -- catalogue both resolve on them.
    t_code                  varchar(20) NOT NULL,
    source_system           varchar(20) NOT NULL,
    company_code            varchar(4)  NOT NULL,

    release_indicator              text,          -- pos  1 FRGKZ
    release_state                  text,          -- pos  2 FRGZU
    purchasing_document_number     text,          -- pos  3 EBELN
    purchasing_document_item       text,          -- pos  4
    purchasing_document_type       text,          -- pos  5 BSART
    purchasing_document_category   text,          -- pos  6 BSTYP
    purchasing_group_code          text,          -- pos  7 EKGRP
    document_date                  date,          -- pos  9 BLDAT
    vendor_or_supplying_plant      text,          -- pos 10
    purchasing_organization_code   text,          -- pos 11 EKORG
    material_code                  text,          -- pos 12
    item_short_text                text,          -- pos 13 TXZ01
    material_group_code            text,          -- pos 14 MATKL
    deletion_indicator_item        text,          -- pos 15 LOEKZ
    item_category                  text,          -- pos 16
    account_assignment_category    text,          -- pos 17 KNTTP
    plant_code                     text,          -- pos 18 WERKS
    storage_location_code          text,          -- pos 19 LGORT
    order_quantity                 numeric(15,3), -- pos 20
    order_unit_of_measure          text,          -- pos 21 MEINS
    quantity_in_stockkeeping_unit  numeric(15,3), -- pos 22
    stockkeeping_unit              text,          -- pos 23
    net_price_amount               numeric(23,2), -- pos 24 NETPR
    document_currency_code         text,          -- pos 25
    quantity_still_to_invoice      numeric(15,3), -- pos 26
    value_still_to_invoice         numeric(23,2), -- pos 27
    quantity_still_to_deliver      numeric(15,3), -- pos 28
    value_still_to_deliver         numeric(23,2), -- pos 29
    purchase_order_date            date,          -- pos 30 BEDAT
    net_order_value_amount         numeric(23,2), -- pos 39 NETWR
    stock_segment                  text,          -- pos 42 SGT_SCAT
    item_category_purchasing       text,          -- pos 44 PSTYP
    item_category_external         text,          -- pos 45 EPSTP
    requirement_tracking_number    text,          -- pos 46 BEDNR
    price_unit                     text,          -- pos 49 PEINH
    outline_agreement_number       text,          -- pos 50 KONNR
    principal_agreement_item       text,          -- pos 51 KTPNR
    target_value_header_amount     numeric(23,2), -- pos 52 KTWRT
    total_open_value_amount        numeric(23,2), -- pos 53 OFZWT
    open_value_amount              numeric(23,2), -- pos 54 KTWTO
    released_value_amount          numeric(23,2), -- pos 55 KTWTR
    target_quantity                numeric(15,3), -- pos 56 KTMNG
    open_target_quantity           numeric(15,3), -- pos 57 OFZMG
    quantity_released_to_date      numeric(15,3), -- pos 58 KTMGR
    validity_period_start_date     date,          -- pos 59 KDATB
    validity_period_end_date       date,          -- pos 60 KDATE
    quotation_deadline_date        date,          -- pos 61 AGDAT
    rfq_status                     text,          -- pos 62 STATU
    collective_number              text,          -- pos 63 SUBMI
    number_of_positions            text,          -- pos 64 AZPOS
    control_indicator              text,          -- pos 65 BSAKZ
    purchasing_info_record         text,          -- pos 66 INFNR
    package_number                 text,          -- pos 67 PACKNO
    release_group                  text,          -- pos 68 FRGGR
    release_strategy               text,          -- pos 69 FRGSX
    issuing_storage_location       text,          -- pos 70 RESLO
    vendor_name                    text,          -- pos 71 VENDOR_NAME
    order_price_unit               text,          -- pos 72 BPRME
    tax_code                       text,          -- pos 73 MWSKZ
    tax_jurisdiction_code          text,          -- pos 74 TXJCD
    incomplete_indicator           text,          -- pos 75 MEMORY
    notified_quantity              numeric(15,3), -- pos 76 LAMNG
    requirement_segment            text,          -- pos 77 SGT_RCAT
    configurable_item_number       text,          -- pos 78 EXLIN
    external_sort_number           text,          -- pos 79 EXSNR
    external_hierarchy_category    text,          -- pos 80 EHTYP
    requirement_urgency            text,          -- pos 81 PRIO_URG
    requirement_priority           text,          -- pos 82 PRIO_REQ
    smart_number                   text,          -- pos 83 LONGNUM

    -- Provenance. All NOT NULL: provenance is never fabricated, so a
    -- row that cannot state where it came from is not storable.
    dataset_version_id      varchar(64)  NOT NULL,
    import_run_id           varchar(64)  NOT NULL,
    source_file_id          varchar(128) NOT NULL,
    mapping_version         varchar(64)  NOT NULL,
    source_record_number    bigint       NOT NULL,
    created_at              timestamptz  NOT NULL DEFAULT now(),

    -- Quarantine flags, one per date column that can carry an
    -- unusable source value. The value is NULLed and the flag records
    -- that the source held SOMETHING unusable, so a blank cell is
    -- never mistaken for "the source held nothing here".
    document_date_quarantined       boolean NOT NULL DEFAULT false,
    purchase_order_date_quarantined boolean NOT NULL DEFAULT false,

    CONSTRAINT me2n_document_date_quarantine_consistent CHECK (
        NOT (document_date_quarantined AND document_date IS NOT NULL)
    ),
    CONSTRAINT me2n_po_date_quarantine_consistent CHECK (
        NOT (purchase_order_date_quarantined AND purchase_order_date IS NOT NULL)
    ),
    CONSTRAINT me2n_source_record_positive CHECK (
        source_record_number > 0
    ),
    -- ISO 4217, applied to the REPORTING code only. Measured: 11
    -- codes, of which `RMB` (367 rows) is NOT ISO - Q19 normalises it
    -- to `CNY` for reporting while the source value is preserved.
    -- NULL is permitted: 19 rows carry a blank currency and all eight
    -- of their monetary columns are 0.00, so the code is recorded as
    -- ABSENT rather than quarantined or defaulted to INR.
    CONSTRAINT me2n_currency_iso CHECK (
        document_currency_code IS NULL
        OR document_currency_code ~ '^[A-Z]{3}$'
    )
)
"""

#: SELECT and INSERT carry the IDENTICAL predicate, so authorization
#: holds on write as well as read - a permissive `WITH CHECK (true)`
#: would let a worker insert rows nobody may read.
#: ⚠ `t_code` is deliberately NOT in the predicate, matching every
#: other fact table: per-T-Code authorization is the application's job
#: (`authorize_dataset`), and adding it here would create a second,
#: divergent enforcement point.
_POLICIES = (
    "ALTER TABLE purchasing.me2n ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE purchasing.me2n FORCE ROW LEVEL SECURITY",
    """
    CREATE POLICY me2n_company_scope
        ON purchasing.me2n FOR SELECT
     USING (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
    """
    CREATE POLICY me2n_insert_scope
        ON purchasing.me2n FOR INSERT
   WITH CHECK (
        company_code = ANY (string_to_array(current_setting('app.company_codes', true), ','))
        AND source_system = ANY (string_to_array(current_setting('app.source_systems', true), ','))
     )
    """,
)

#: `sap_worker` gets INSERT+SELECT; NO runtime role gets UPDATE or
#: DELETE. Archived historical data is immutable.
_GRANTS = (
    "GRANT SELECT ON purchasing.me2n TO sap_app",
    "GRANT SELECT ON purchasing.me2n TO sap_reporting",
    "GRANT INSERT, SELECT ON purchasing.me2n TO sap_worker",
    "GRANT USAGE, SELECT ON SEQUENCE purchasing.me2n_fact_id_seq TO sap_worker",
)

#: BEFORE INSERT OR UPDATE only, matching every existing fencing
#: trigger. DELETE is not fenced anywhere in this database and role
#: privilege is the only control there - recorded as an open item
#: rather than silently changed here.
_FENCE = """
CREATE TRIGGER trg_fence_me2n
    BEFORE INSERT OR UPDATE ON purchasing.me2n
    FOR EACH ROW EXECUTE FUNCTION sap_config.assert_import_fence()
"""

#: `me2n_scope` leads on the same three columns as every other fact
#: table's scope index so the catalogue and RLS predicates are
#: index-supported. `purchase_order_date` is the date dimension: it is
#: populated in 100 percent of rows (measured 1,198,981 of 1,198,981).
_INDEXES = (
    """CREATE INDEX me2n_scope ON purchasing.me2n
         (t_code, company_code, purchase_order_date)""",
    """CREATE INDEX me2n_document ON purchasing.me2n
         (t_code, company_code, purchasing_document_number)""",
    """CREATE INDEX me2n_vendor ON purchasing.me2n
         (t_code, company_code, vendor_or_supplying_plant)""",
    """CREATE INDEX me2n_material ON purchasing.me2n
         (t_code, company_code, material_code)""",
    """CREATE INDEX me2n_run ON purchasing.me2n (import_run_id)""",
)

_COMMENTS = (
    """COMMENT ON TABLE purchasing.me2n IS
       'Purchase orders by PO number (ME2N) over EKKO/EKPO. 69 stored '
       'business columns of 83 delivered: 12 byte-identical twin pairs '
       'store one member each (owner decision 2026-12-07) and 2 '
       'always-empty presentation columns are not stored. Read-only '
       'archived data; no runtime role holds UPDATE or DELETE.'""",
    """COMMENT ON COLUMN purchasing.me2n.document_date IS
       'SOURCED from BLDAT, delivered position 9. Equal to '
       'purchase_order_date in all 1,198,981 rows, which is evidence '
       'and NOT equivalence - Q27 semantics are PENDING, so the two '
       'are stored separately.'""",
    """COMMENT ON COLUMN purchasing.me2n.purchase_order_date IS
       'SOURCED from BEDAT, delivered position 30. See the comment on '
       'document_date: equal in every row, not proven equivalent.'""",
    """COMMENT ON COLUMN purchasing.me2n.document_currency_code IS
       'Source currency code as delivered. NULL in 19 rows whose eight '
       'monetary columns are all 0.00 - recorded as ABSENT, never '
       'defaulted. RMB appears in 367 rows and is not ISO 4217; Q19 '
       'makes CNY the reporting code with no monetary conversion.'""",
    """COMMENT ON COLUMN purchasing.me2n.item_category_purchasing IS
       'SOURCED from PSTYP. A 1:1 encoding map with '
       'item_category_external (EPSTP) was measured with 0 exceptions, '
       'but they are distinct SAP fields with different population '
       '(1,198,981 vs 508,339) and are stored separately.'""",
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
        "WHERE oid = 'purchasing.me2n'::regclass"
    ).one()
    if not (rls[0] and rls[1]):
        raise RuntimeError(
            f"purchasing.me2n has relrowsecurity={rls[0]}, "
            f"relforcerowsecurity={rls[1]}. Refusing to leave an "
            "unprotected fact table: this is the exact condition that "
            "served a company-1885 record to a 6400-only user."
        )

    policies = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_policy "
        "WHERE polrelid = 'purchasing.me2n'::regclass"
    ).scalar_one()
    if policies != 2:
        raise RuntimeError(
            f"purchasing.me2n has {policies} policies, expected 2 "
            "(SELECT scope and INSERT scope). With RLS forced and no "
            "SELECT policy the table returns nothing; with no INSERT "
            "policy, authorization holds on read but not on write."
        )

    fenced = bind.exec_driver_sql(
        "SELECT count(*) FROM pg_trigger "
        "WHERE tgrelid = 'purchasing.me2n'::regclass "
        "  AND NOT tgisinternal"
    ).scalar_one()
    if fenced != 1:
        raise RuntimeError(
            f"purchasing.me2n carries {fenced} triggers, expected 1 "
            "fencing trigger. Without it a stale worker's rows commit."
        )

    writable = bind.exec_driver_sql(
        "SELECT grantee, privilege_type "
        "  FROM information_schema.role_table_grants "
        " WHERE table_schema = 'purchasing' AND table_name = 'me2n' "
        "   AND privilege_type IN ('UPDATE', 'DELETE') "
        "   AND grantee <> 'postgres'"
    ).fetchall()
    if writable:
        raise RuntimeError(
            f"Runtime roles hold UPDATE/DELETE on purchasing.me2n: "
            f"{writable}. Archived data is immutable."
        )

    # One column per stored source column. Asserted so a hand-edit that
    # drops one is caught at apply time rather than by a silently short
    # import.
    business = bind.exec_driver_sql(
        "SELECT count(*) FROM information_schema.columns "
        " WHERE table_schema = 'purchasing' AND table_name = 'me2n' "
        "   AND column_name NOT IN ("
        "     'fact_id', 't_code', 'source_system', 'company_code', "
        "     'dataset_version_id', 'import_run_id', 'source_file_id', "
        "     'mapping_version', 'source_record_number', 'created_at', "
        "     'document_date_quarantined', "
        "     'purchase_order_date_quarantined')"
    ).scalar_one()
    if business != _BUSINESS_COLUMNS:
        raise RuntimeError(
            f"purchasing.me2n has {business} business columns, expected "
            f"{_BUSINESS_COLUMNS} - one per stored ME2N source column. "
            f"A missing column would be a silently discarded field."
        )


def downgrade() -> None:
    bind = op.get_bind()
    # Dropping the table drops its policies, indexes and trigger with
    # it. The `purchasing` SCHEMA is deliberately NOT dropped: `0044`
    # owns it and `purchasing.document_item` still lives there.
    # `sap_config.assert_import_fence` is not dropped either - an
    # earlier revision owns it and eleven other triggers use it.
    bind.exec_driver_sql("DROP TABLE IF EXISTS purchasing.me2n")
