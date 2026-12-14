"""The first fact table for REAL archived SAP data.

Revision ID: 0027
Revises: 0026

Reversibility: REVERSIBLE while empty. The downgrade REFUSES if the
table holds rows, because dropping it would destroy imported archive
data that cannot be re-extracted - SAP is decommissioned.

Large-table impact: creating an empty table and its indexes is
instant. The table is sized for 1,519,956 measured rows across three
datasets (FBL1N_6400 1,392,252 + FBL3N_1885 126,874 + FBL5N_1885 830).

WHY ONE TABLE SCOPED BY T-CODE
------------------------------
T-Code onboarding is ADDITIVE: new T-Codes arrive and existing ones are
never updated, so a schema change per T-Code is the wrong shape. One
table carrying `t_code` lets a new dataset land without DDL.

This does NOT combine datasets for reporting. Q4's default - *never
combine* - is enforced by every query carrying a `t_code` predicate,
and the UI selects exactly one T-Code at a time. Physical colocation
and logical combination are different things.

WHY THESE COLUMNS AND NO OTHERS
-------------------------------
Measured 2026-12-05 from the three DELIVERED headers, resolved by
LABEL and never by position (the positions disagree completely: Company
Code is at 0 / 5 / 18 across the three files):

    FBL1N_6400  177 cols  LABEL_ONLY      3 duplicate groups, 5 blank
    FBL3N_1885  178 cols  LABEL_ONLY      9 duplicate groups
    FBL5N_1885  177 cols  LABEL_AND_TECH  0 duplicate groups

Only concepts present EXACTLY ONCE in all three are mapped. Excluded
deliberately:

* **vendor** - Q20 unresolved. FBL1N_6400 has `Vendor` twice and the
  `LIFNR`/`U_LIFNR` pair is still with the Extraction Team. No
  production fact table may expose the vendor pair.
* **payment date** - Q22 unresolved, and `Payment Date` is absent from
  the data dictionary entirely.
* **line item number** - NOT proven equivalent. FBL3N has `Item` at two
  positions; FBL5N distinguishes `Line item (BUZEI)` from `Line item ID
  (BUZID)`. Guessing which is the line-item number would invent a
  business meaning.

English business names only (Q17). No SAP technical field name appears
as a column name; those live in the provenance mapping.

WHY fiscal_period ALLOWS 13-16
------------------------------
Measured: FBL3N_1885 contains posting period **13** - a year-end
adjustment period. A `1..12` CHECK would reject 1885's adjustments as
invalid data. SAP permits 12 ordinary periods plus up to 4 special
ones, so the range is 1..16, matching the synthetic table.

WHY AMOUNTS ARE NOT ASSUMED INR
-------------------------------
Measured currencies: FBL1N_6400 carries 15 (including non-ISO `RMB`,
normalised to `CNY` for reporting per Q19 while
`source_currency_code` preserves the original), and both 1885 datasets
carry **LKR** - Sri Lankan Rupee. A single-currency aggregate across
this table would be meaningless, so every monetary query must group by
currency.
"""
from __future__ import annotations

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS sap_fi")

    op.execute(
        """
        CREATE TABLE sap_fi.line_item (
            fact_id                     bigserial PRIMARY KEY,

            -- Dataset identity. Every query carries both, so one
            -- T-Code's rows are never served as another's.
            t_code                      varchar(16)  NOT NULL,
            source_system               varchar(16)  NOT NULL,

            -- Authorization keys. Company code, NEVER plant code:
            -- measured, a company can span 51 plants and 2.83M rows
            -- carry a blank plant, so filtering on plant would drop
            -- ~90% of valid data.
            company_code                varchar(10)  NOT NULL,

            -- Business identity.
            accounting_document_number  varchar(20)  NOT NULL,
            fiscal_year                 integer      NOT NULL,
            fiscal_period               integer      NOT NULL,
            posting_date                date         NOT NULL,
            document_date               date         NOT NULL,
            document_type               varchar(4),
            gl_account_code             varchar(20),
            reference                   varchar(40),
            line_item_text              text,

            -- Money. `numeric(23,2)`, never float: past 2^53 cents a
            -- float is not exactly representable, and because
            -- repr(float) round-trips the naive check passes.
            amount_company_currency     numeric(23,2) NOT NULL,
            company_currency_code       varchar(3)    NOT NULL,
            source_currency_code        varchar(3)    NOT NULL,

            clearing_document_number    varchar(20),

            -- Provenance (owner section 3). Nullable is NOT permitted
            -- here: unlike the synthetic table, no row predates these
            -- columns, so an unattributable real record is a defect.
            dataset_version_id          varchar(64)  NOT NULL,
            import_run_id               varchar(64)  NOT NULL,
            source_file_id              varchar(64)  NOT NULL,
            mapping_version             varchar(64)  NOT NULL,
            source_record_number        bigint       NOT NULL,

            created_at  timestamptz NOT NULL DEFAULT now(),

            CONSTRAINT line_item_fiscal_period_range
                CHECK (fiscal_period BETWEEN 1 AND 16),
            CONSTRAINT line_item_company_currency_iso
                CHECK (company_currency_code ~ '^[A-Z]{3}$'),
            CONSTRAINT line_item_source_currency_iso
                CHECK (source_currency_code ~ '^[A-Z]{3}$')
        )
        """
    )

    # NO unique constraint on the business key. Measured and decided in
    # migration 0021: legitimate historical duplicates exist
    # (SAME_KEY_OTHER_VALUES), and a uniqueness constraint makes them
    # unstorable. A duplicate classifier REPORTS; it never deletes.

    op.execute(
        """
        CREATE INDEX line_item_scope
            ON sap_fi.line_item (t_code, company_code, posting_date)
        """
    )
    op.execute(
        """
        CREATE INDEX line_item_document
            ON sap_fi.line_item
               (t_code, company_code, accounting_document_number)
        """
    )
    op.execute(
        """
        CREATE INDEX line_item_fiscal
            ON sap_fi.line_item
               (t_code, company_code, fiscal_year, fiscal_period)
        """
    )
    op.execute(
        """
        CREATE INDEX line_item_run
            ON sap_fi.line_item (import_run_id)
        """
    )

    # --- Row-level security. ENABLE plus FORCE: without FORCE the
    # --- table owner bypasses the policy, and the owner is the role
    # --- migrations run as.
    op.execute("ALTER TABLE sap_fi.line_item ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sap_fi.line_item FORCE ROW LEVEL SECURITY")

    # The SELECT policy mirrors the synthetic table's: scope comes from
    # session GUCs set by `assume_scoped_role`, and enforcement rests
    # on `current_user` having rolbypassrls=false - not on the role's
    # NAME, which is satisfied by the name rather than the intent.
    op.execute(
        """
        CREATE POLICY line_item_company_scope ON sap_fi.line_item
            FOR SELECT
            USING (
                company_code = ANY (
                    string_to_array(
                        current_setting('app.company_codes', true), ','
                    )
                )
                AND source_system = ANY (
                    string_to_array(
                        current_setting('app.source_systems', true), ','
                    )
                )
            )
        """
    )

    # The importer writes through `sap_staging`, so the INSERT policy
    # repeats the SAME predicate as SELECT. A permissive
    # `WITH CHECK (true)` would hold authorization on read but not on
    # write.
    op.execute(
        """
        CREATE POLICY line_item_insert_scope ON sap_fi.line_item
            FOR INSERT
            WITH CHECK (
                company_code = ANY (
                    string_to_array(
                        current_setting('app.company_codes', true), ','
                    )
                )
                AND source_system = ANY (
                    string_to_array(
                        current_setting('app.source_systems', true), ','
                    )
                )
            )
        """
    )

    op.execute("GRANT USAGE ON SCHEMA sap_fi TO sap_app, sap_reporting, sap_worker")
    op.execute("GRANT SELECT ON sap_fi.line_item TO sap_app, sap_reporting")
    op.execute("GRANT SELECT, INSERT ON sap_fi.line_item TO sap_worker")
    op.execute(
        "GRANT USAGE, SELECT ON SEQUENCE sap_fi.line_item_fact_id_seq "
        "TO sap_worker"
    )
    # Archived data is IMMUTABLE. No role gets UPDATE or DELETE: there
    # is no upsert/merge machinery for facts, and an administrator must
    # not be able to silently edit an original historical value
    # (owner section 12).

    op.execute(
        """
        COMMENT ON TABLE sap_fi.line_item IS
        'Real archived SAP FI line items. Read-only history: no role '
        'holds UPDATE or DELETE. Scoped by (t_code, company_code); '
        'never combine T-Codes in one result (Q4). Amounts span '
        'multiple currencies (measured: INR, LKR and 13 more) so every '
        'monetary aggregate must group by currency.';
        """
    )


def downgrade() -> None:
    # Refuse while the table holds data. This is archived historical
    # data from a DECOMMISSIONED system: it cannot be re-extracted, so
    # a careless downgrade is unrecoverable.
    op.execute(
        """
        DO $$
        DECLARE n bigint;
        BEGIN
            SELECT count(*) INTO n FROM sap_fi.line_item;
            IF n > 0 THEN
                RAISE EXCEPTION
                    'refusing to drop sap_fi.line_item: it holds % '
                    'archived records from a decommissioned SAP '
                    'system, which cannot be re-extracted. Export and '
                    'remove them deliberately first.', n
                    USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """
    )
    op.execute("DROP TABLE IF EXISTS sap_fi.line_item")
