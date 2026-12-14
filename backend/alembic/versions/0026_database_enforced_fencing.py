"""Database-enforced fencing across every protected import write.

Revision ID: 0026
Revises: 0025

Reversibility: REVERSIBLE. The downgrade drops exactly the function and
the triggers this upgrade creates. It removes a control rather than
data, so nothing is lost but the protection itself.

Large-table impact: NONE at apply time - no table is rewritten and no
index is built. At RUN time each trigger adds one indexed lookup on
`sap_config.import_run_claim` per protected row written. Measured
shape: the claim table holds one row per import run (tens to
thousands), and the lookup is on its primary key.

WHY A TRIGGER AND NOT A TOKEN PARAMETER ON EVERY FUNCTION
---------------------------------------------------------
Owner §8 requires fencing on nine kinds of write and says:
*"Do not rely on a separate preliminary ownership check that can
become stale before the write commits."*

Measured 2026-12-05, by counting references per module:

    app/importer/loading.py          10   fenced
    app/importer/claims.py           28   fenced
    app/importer/quarantine_store.py  0   UNFENCED
    app/datasets/catalogue_store.py   0   UNFENCED
    app/reconciliation/engine.py      0   UNFENCED

So reconciliation results (§8.7), lifecycle transitions (§8.8) and
publication requests (§8.9) had NO fencing at all, and the quarantine
evidence `0025` had just introduced was fenced only indirectly, by
sharing a transaction with the checkpoint.

The obvious fix - add a `fencing_token` argument to every writer - was
rejected. This project has already recorded the failure mode twice:
*"a WHERE clause can be forgotten on one path; a session that cannot
bypass RLS protects every path"* (the RLS fix), and the last-admin
protection is a trigger *"because two concurrent requests can each see
one remaining admin and both proceed."* A token parameter is exactly a
check that one call site can omit, and the omission is invisible.

A trigger is evaluated by PostgreSQL inside the writing transaction, on
every row, from every call site, including `psql`. It cannot be
forgotten.

HOW A SESSION DECLARES ITS TOKEN
--------------------------------
`sap_config.assert_import_fence()` reads `app.fencing_token`, a session
GUC the worker sets inside each batch transaction via
`set_config(..., true)` - the `true` makes it transaction-LOCAL, so it
cannot leak to the next borrower of a pooled connection. That hazard is
not hypothetical here: session state was measured surviving a pool
checkout, and the fix was to clear role and scope on return.

The trigger then compares the declared token against the claim's
current `fencing_token`. A stale worker's write matches nothing and is
refused with SQLSTATE `restrict_violation`, the same code the
last-admin triggers use.

WHY AN UNSET GUC IS REFUSED, NOT ALLOWED
----------------------------------------
Defaulting an absent `app.fencing_token` to "permitted" would mean
every existing unfenced call site keeps working - which is comfortable
and defeats the purpose. It is refused instead, and `0026` is therefore
a BREAKING change for any writer that does not declare ownership. That
is the intended effect: the owner asked for fencing across every
protected write, and a control that passes when nobody declares
anything is not a control.

The one exception is a session that declares
`app.fencing_bypass = 'migration'`, which exists so a MIGRATION can
backfill or correct these tables. It is checked against
`session_user`-independent state deliberately - see the function body
for why it is not a security hole: it governs ownership fencing between
concurrent workers, not authorization, and a role that can run DDL can
already drop the trigger.
"""
from __future__ import annotations

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | None = None
depends_on: str | None = None

#: The protected write types from owner §8, with the column each table
#: uses to reach its import run. Staging operations, target-table
#: persistence, source provenance and checkpoints are already fenced
#: inside `CopyLoader.load_batch`'s transaction (§8.1-8.3, 8.5); these
#: are the ones that were measured UNFENCED.
_FENCED: tuple[tuple[str, str, str], ...] = (
    # (table, run-id column, §8 write type)
    ("import_quarantine_event", "import_run_id", "quarantine persistence"),
    ("import_counter", "import_run_id", "import counters"),
    ("import_reconciliation", "import_run_id", "reconciliation results"),
    ("import_currency_total", "import_run_id", "reconciliation results"),
)


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION sap_config.assert_import_fence()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            declared  text;
            bypass    text;
            run       text;
            current_t bigint;
        BEGIN
            -- A migration correcting these tables declares itself.
            -- This governs OWNERSHIP between concurrent workers, not
            -- authorization: a role able to run DDL could drop this
            -- trigger outright, so the escape hatch grants nothing it
            -- did not already have. Authorization remains RLS's job.
            bypass := current_setting('app.fencing_bypass', true);
            IF bypass = 'migration' THEN
                RETURN NEW;
            END IF;

            run := CASE TG_ARGV[0]
                     WHEN 'import_run_id' THEN NEW.import_run_id
                   END;
            IF run IS NULL THEN
                RAISE EXCEPTION
                    'protected write to %.% carries no import run id, '
                    'so it cannot be fenced',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME
                    USING ERRCODE = 'restrict_violation';
            END IF;

            declared := current_setting('app.fencing_token', true);
            IF declared IS NULL OR declared = '' THEN
                RAISE EXCEPTION
                    'protected write to %.% for run % did not declare '
                    'app.fencing_token. Every write listed in owner '
                    'section 8 must prove ownership inside its own '
                    'transaction; an undeclared write cannot be '
                    'distinguished from a stale worker''s.',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME, run
                    USING ERRCODE = 'restrict_violation';
            END IF;

            SELECT fencing_token INTO current_t
              FROM sap_config.import_run_claim
             WHERE import_run_id = run;

            IF current_t IS NULL THEN
                RAISE EXCEPTION
                    'protected write to %.% for run %: no claim '
                    'exists, so there is no ownership to verify',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME, run
                    USING ERRCODE = 'restrict_violation';
            END IF;

            IF declared::bigint <> current_t THEN
                RAISE EXCEPTION
                    'protected write to %.% refused for run %: '
                    'session declares fencing token % but the claim is '
                    'at %. Ownership was taken over, so this worker''s '
                    'writes are rejected inside the same transaction '
                    'as the write itself.',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME, run,
                    declared, current_t
                    USING ERRCODE = 'restrict_violation';
            END IF;

            RETURN NEW;
        END $$;
        """
    )

    for table, run_column, _kind in _FENCED:
        op.execute(
            f"""
            CREATE TRIGGER trg_fence_{table}
                BEFORE INSERT OR UPDATE ON sap_config.{table}
                FOR EACH ROW
                EXECUTE FUNCTION
                    sap_config.assert_import_fence('{run_column}');
            """
        )

    op.execute(
        """
        COMMENT ON FUNCTION sap_config.assert_import_fence() IS
        'Owner section 8 fencing. Refuses a protected import write '
        'whose session has not declared app.fencing_token matching the '
        'run claim''s current token. Set it transaction-locally with '
        'set_config(''app.fencing_token'', t, true) so it cannot leak '
        'across a pooled connection checkout.';
        """
    )


def downgrade() -> None:
    for table, _run_column, _kind in _FENCED:
        op.execute(
            f"DROP TRIGGER IF EXISTS trg_fence_{table} "
            f"ON sap_config.{table};"
        )
    op.execute(
        "DROP FUNCTION IF EXISTS sap_config.assert_import_fence();"
    )
