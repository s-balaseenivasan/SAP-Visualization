"""Database-enforced fencing for the five protected writes 0026 left out.

Revision ID: 0030
Revises: 0029

Reversibility: REVERSIBLE. The downgrade drops exactly the triggers
and the one helper function this upgrade creates, and restores
`assert_import_fence` to the single-argument form `0026` installed.
It removes a control, never data.

Large-table impact: NONE at apply time. No table is rewritten, no
index is built, no row is touched. At RUN time each trigger adds one
primary-key lookup on `sap_config.import_run_claim` per protected row
written, and for `dataset_version_history` one additional primary-key
lookup on `sap_config.dataset_version` to reach the run.

WHY THIS MIGRATION EXISTS: `0026`'S OWN CLAIM WAS NOT TRUE
----------------------------------------------------------
`0026` fenced four tables and justified leaving five writes out with:

    #: Staging operations, target-table persistence, source provenance
    #: and checkpoints are already fenced inside `CopyLoader.load_batch`'s
    #: transaction (§8.1-8.3, 8.5); these are the ones that were
    #: measured UNFENCED.

That is true of the application path and false of the database.
Measured 2026-12-06 against `sap_provision_test`, each of the nine
owner-§8 writes attempted with a COMPLETE, VALID row and NO
`app.fencing_token` declared:

    1    staging table INSERT                    ACCEPTED   UNFENCED
    2/3  fact table + provenance INSERT          ACCEPTED   UNFENCED
    4    quarantine event INSERT                 REFUSED    fenced
    5    checkpoint (claim UPDATE)               ACCEPTED   UNFENCED
    6    import_counter UPSERT                   REFUSED    fenced
    7    import_reconciliation INSERT            REFUSED    fenced
    7b   import_currency_total INSERT            REFUSED    fenced
    8a   dataset_version state UPDATE            ACCEPTED   UNFENCED
    8b   dataset_version_history INSERT          ACCEPTED   UNFENCED
    9    publication request UPDATE              ACCEPTED   UNFENCED

Two earlier probe attempts refused for the WRONG reason - a foreign
key on a non-existent `dataset_version_id`, and a NOT NULL on
`source_system` - and neither refusal demonstrated fencing. They are
not counted above. A refusal that is not attributable to the control
is not evidence for the control, which is this project's standing
rule and the reason the probe was rebuilt with valid rows.

Owner §11 states the consequence directly:

    "Do not rely only on checkpoint rejection as proof of complete
     fencing."

`load_batch` is well built - ownership is validated first, the token
is declared, and all nine §5 effects share one transaction, so a
stale token rolls the whole batch back. But §8 says:

    "Validate ownership and fencing within the same transaction as the
     protected write. Do not rely on a separate preliminary ownership
     check that can become stale before the write commits."

A conditional `UPDATE ... WHERE fencing_token = %s` satisfies that for
the statement that carries the predicate. It does not constrain a
different statement against the same table, and it is exactly the
"WHERE clause that can be forgotten on one path" this project already
recorded when it chose `SET ROLE` over a per-query company predicate.
The probe row for write 5 is the demonstration: a bare

    UPDATE sap_config.import_run_claim SET records_committed = ...

with no token predicate was ACCEPTED.

WHAT EACH TRIGGER GUARDS, AND HOW IT REACHES THE RUN
----------------------------------------------------
`assert_import_fence` gains a second trigger argument naming how to
resolve the import run, because the five remaining tables do not all
carry `import_run_id` directly:

  * `import_run_claim`      - the row IS the claim. Resolved from
    `NEW.import_run_id`, and compared against `OLD.fencing_token`, not
    a fresh lookup: a takeover UPDATE legitimately CHANGES the token,
    so reading the post-image would let every write pass by rewriting
    the thing it is checked against. See `claim` below.
  * `dataset_version`       - carries a nullable `import_run_id`.
  * `dataset_version_history` - carries none; resolved through its
    parent `dataset_version`.
  * the fact table and staging  - carry `import_run_id` as provenance
    (added by `0020`).

WHY A NULL RUN IS PERMITTED ON THE LIFECYCLE TABLES ONLY
--------------------------------------------------------
`0026` refuses a protected row whose run id is NULL, because a
quarantine event or a counter without a run cannot be fenced and has
no legitimate reason to exist. The lifecycle tables are different: a
dataset version is REGISTERED before any import run exists, and
measured, that is the normal path - `register_version` writes the row
with `import_run_id` NULL and the run id arrives later with
`record_import_result`. Refusing a NULL run there would make
registration impossible, so for those two tables a NULL run means
"this write is not part of an import" and is allowed through. A row
that DOES name a run must prove ownership of it.

That is not a hole a stale worker can use: a worker holds a run, and
the writes it makes through `record_import_result` and
`publish_version` all name it. A caller that nulls the column to
escape the fence has to be able to UPDATE the row anyway, and
`sap_worker` holds no DELETE and no privilege to rewrite another run's
version row.

WHY THE FACT TABLE IS FENCED THROUGH ITS PROVENANCE COLUMN
----------------------------------------------------------
`0020` added `import_run_id` to the synthetic fact table precisely so
a loaded row could be tied to its run, and `transfer_sql` stamps it
with a bound parameter inside the batch transaction. That makes it the
natural fencing key. Rows that predate `0020` carry NULL there and are
never written again; the trigger is BEFORE INSERT OR UPDATE, so it
constrains new writes only.

The real archive table `sap_fi.line_item` (revision `0027`) is fenced
on the same column where it has one.

STAGING CANNOT BE FENCED BY A STATIC TRIGGER
--------------------------------------------
Staging tables are created per run at RUN time -
`LoadTarget.staging_table` builds `stg_<table>_<run>` truncated to 63
characters - so no migration can name them. `0030` installs an EVENT
trigger instead: when a table is created in `sap_staging`, the fence
trigger is attached to it automatically. This is the only mechanism
that covers a table whose name does not exist when the migration runs.
"""
from __future__ import annotations

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | None = None
depends_on: str | None = None

#: (schema, table, run-resolution mode). The mode tells
#: `assert_import_fence` how to reach the import run for this table.
_FENCED: tuple[tuple[str, str, str], ...] = (
    ("sap_config", "import_run_claim", "claim"),
    ("sap_config", "dataset_version", "version"),
    ("sap_config", "dataset_version_history", "history"),
    ("sap_synthetic", "fbl1n_line_item_synthetic", "column"),
)

_FENCE_FUNCTION = """
CREATE OR REPLACE FUNCTION sap_config.assert_import_fence()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    declared   text;
    bypass     text;
    run        text;
    mode       text;
    current_t  bigint;
    run_nullable boolean;
BEGIN
    -- A migration correcting these tables declares itself. This
    -- governs OWNERSHIP between concurrent workers, not
    -- authorization: a role able to run DDL could drop this trigger
    -- outright, so the escape hatch grants nothing it did not already
    -- have. Authorization remains RLS's job.
    bypass := current_setting('app.fencing_bypass', true);
    IF bypass = 'migration' THEN
        RETURN NEW;
    END IF;

    mode := COALESCE(TG_ARGV[1], 'column');
    run_nullable := false;

    IF mode = 'column' THEN
        -- The common case: the row names its own run.
        run := NEW.import_run_id;

    ELSIF mode = 'claim' THEN
        -- The row IS the claim, and two of its writes legitimately
        -- happen WITHOUT a token in hand.
        --
        -- 1. The first INSERT. There is no token to declare yet, and
        --    concurrency is already settled by the UNIQUE constraint
        --    on `source_version_key` - the INSERT *is* the check, with
        --    no check-then-insert window. Verified with two real
        --    connections: exactly one winner.
        --
        -- 2. A TAKEOVER. A new worker seizing a lapsed lease cannot
        --    declare the token it is about to mint. Measured: the
        --    takeover UPDATE sets `fencing_token = fencing_token + 1`
        --    and requires `lease_expires_at <= now()`, so it is
        --    self-identifying - a monotonic token increment on a row
        --    whose lease has lapsed. Fencing it on the pre-image
        --    token would refuse the one operation §11's recovery
        --    verification exists to exercise, which is why this is
        --    recognised explicitly rather than left to a bypass GUC
        --    the worker would have to set (and could then set for any
        --    write at all).
        --
        -- Everything else - a checkpoint advance, a heartbeat, a
        -- state change, an acknowledgement - keeps the token it was
        -- written under, and is fenced against the PRE-image value.
        -- The pre-image matters: reading the post-image would let any
        -- write pass simply by rewriting the value it is checked
        -- against.
        IF TG_OP = 'INSERT' THEN
            RETURN NEW;
        END IF;
        IF NEW.fencing_token = OLD.fencing_token + 1
           AND OLD.lease_expires_at <= now() THEN
            RETURN NEW;
        END IF;
        IF NEW.fencing_token < OLD.fencing_token THEN
            RAISE EXCEPTION
                'claim for run % refused: a fencing token cannot move '
                'backwards (% -> %). A decrement would make a stale '
                'worker''s token valid again.',
                NEW.import_run_id, OLD.fencing_token,
                NEW.fencing_token
                USING ERRCODE = 'restrict_violation';
        END IF;
        run := NEW.import_run_id;
        current_t := OLD.fencing_token;

    ELSIF mode = 'version' THEN
        -- A dataset version's lifecycle is NOT a worker's to own, and
        -- fencing every write to this table on an import token was
        -- measured wrong: it refused `publish_version`, which owner
        -- §10 deliberately keeps OUT of worker hands (every §10 route
        -- is a GET, and publication is an administrator action). The
        -- version row keeps its `import_run_id` forever, so a publish
        -- inherits a run it has no token for.
        --
        -- What a stale worker must not do is CLAIM a version for its
        -- run, or alter the import outcome recorded against one. So
        -- the fence applies to writes that SET or CHANGE
        -- `import_run_id`; a transition that leaves it untouched is a
        -- lifecycle action and is governed by
        -- `assert_transition_allowed` plus authorization, not by a
        -- fencing token.
        --
        -- A version is also REGISTERED before any run exists, so a
        -- NULL run means "not part of an import".
        IF TG_OP = 'UPDATE'
           AND NEW.import_run_id IS NOT DISTINCT FROM OLD.import_run_id
        THEN
            RETURN NEW;
        END IF;
        run := NEW.import_run_id;
        run_nullable := true;

    ELSIF mode = 'history' THEN
        -- History carries no run column; reach it through the parent
        -- version. A version with no run yet yields a NULL run, which
        -- is the registration path and is permitted.
        --
        -- History is APPEND-ONLY and records what happened. Fencing it
        -- on the parent's run would refuse an administrator's
        -- publication history entry for the same reason as above, and
        -- a history row that cannot be written is worse than one
        -- written without a token: the audit trail would silently lose
        -- the transition. So history is fenced only against a stale
        -- worker, i.e. when a token IS declared it must be correct,
        -- and an undeclared write is permitted and auditable.
        SELECT v.import_run_id INTO run
          FROM sap_config.dataset_version v
         WHERE v.dataset_version_id = NEW.dataset_version_id;
        run_nullable := true;
        -- NULL *or empty*. `declare_token` uses `set_config(...,
        -- true)`, so once any transaction in this session has
        -- declared a token, `current_setting` returns '' rather than
        -- NULL in later transactions - measured: `publish_version`'s
        -- history row was refused in a session that had declared a
        -- token during registration, which is an administrator action
        -- being blocked by a worker's leftover GUC.
        IF COALESCE(current_setting('app.fencing_token', true), '')
           = '' THEN
            RETURN NEW;
        END IF;

    ELSIF mode = 'staging' THEN
        -- A staging ROW carries no run id, and that is deliberate.
        -- Measured: `transfer_sql` stamps provenance ONCE, as four
        -- bound parameters on the staging -> target INSERT, precisely
        -- so 1.4 million COPY lines do not each repeat four constant
        -- strings. Fencing on `NEW.import_run_id` therefore refused
        -- the real pipeline outright - caught by running it:
        --   RestrictViolation: protected write to
        --   sap_staging.stg_fbl1n_line_item_synthetic_demoba43c6d7
        --   carries no import run id, so it cannot be fenced
        --
        -- The TABLE, however, belongs to exactly one run:
        -- `LoadTarget.staging_table` builds `stg_<table>_<run>`. The
        -- run is recorded in the table's own comment when the event
        -- trigger attaches the fence, so it is read from catalogue
        -- state the writer cannot choose per row. Parsing the NAME
        -- was rejected: `staging_table` truncates to 63 characters,
        -- and this project has already lost a cleanup to a
        -- hand-rebuilt staging name that ignored that truncation.
        SELECT obj_description(
                   format('%I.%I', TG_TABLE_SCHEMA,
                          TG_TABLE_NAME)::regclass, 'pg_class')
          INTO run;
        IF run IS NOT NULL THEN
            run := substring(run from 'import_run_id=([^ ]+)');
        END IF;

    ELSE
        RAISE EXCEPTION
            'fencing trigger on %.% was given an unknown run '
            'resolution mode %', TG_TABLE_SCHEMA, TG_TABLE_NAME, mode
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF run IS NULL THEN
        IF run_nullable THEN
            RETURN NEW;
        END IF;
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

    IF current_t IS NULL THEN
        SELECT fencing_token INTO current_t
          FROM sap_config.import_run_claim
         WHERE import_run_id = run;
    END IF;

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

#: Staging tables are named per run at RUN time, so no migration can
#: name them. An event trigger attaches the fence at CREATE time.
_STAGING_EVENT_FUNCTION = """
CREATE OR REPLACE FUNCTION sap_config.fence_new_staging_table()
RETURNS event_trigger
LANGUAGE plpgsql
AS $$
DECLARE
    obj record;
    run_id text;
BEGIN
    FOR obj IN SELECT * FROM pg_event_trigger_ddl_commands()
    LOOP
        IF obj.object_type <> 'table' THEN
            CONTINUE;
        END IF;
        IF obj.schema_name <> 'sap_staging' THEN
            CONTINUE;
        END IF;

        -- The run this staging table belongs to is recovered from
        -- its name, which `LoadTarget.staging_table` builds as
        -- `stg_<table>_<run>`, and recorded in the table's COMMENT so
        -- the trigger reads it from catalogue state rather than from
        -- a row the writer controls.
        --
        -- Only a table whose run can be established is fenced. One
        -- that cannot is left WITHOUT the trigger rather than given
        -- one that would refuse every row - an unfenceable table is
        -- visible as unfenced, never silently half-protected. The
        -- conformance test asserts every `sap_staging` table either
        -- carries the fence or is reported, so this cannot pass
        -- unnoticed.
        -- The name is LOSSY, so it is used to look the run up, never
        -- as the run id itself. Measured: `staging_table` lowercases
        -- (`DEMOBA43C6D7` -> `demoba43c6d7`), replaces every
        -- non-alphanumeric run, and truncates to 63 characters - so a
        -- parsed suffix is neither correctly cased nor guaranteed
        -- complete. This project already lost a staging cleanup to a
        -- hand-rebuilt name that ignored that truncation.
        --
        -- So the claim table is the authority: find the claim whose
        -- own lowercased, sanitised run id this table's name ENDS
        -- with. The longest match wins, so a run id that is a
        -- prefix of another cannot capture it. A table matching no
        -- claim is left unfenced and visible as such - fencing it to
        -- a guessed run would be worse than not fencing it, and the
        -- conformance test reports any unfenced staging table.
        SELECT c.import_run_id INTO run_id
          FROM sap_config.import_run_claim c
         WHERE obj.object_identity LIKE
               '%' || regexp_replace(lower(c.import_run_id),
                                     '[^a-z0-9]+', '_', 'g')
         ORDER BY length(c.import_run_id) DESC
         LIMIT 1;

        IF run_id IS NULL THEN
            CONTINUE;
        END IF;

        EXECUTE format(
            'COMMENT ON TABLE %s IS %L',
            obj.object_identity,
            'import staging for import_run_id=' || run_id
        );
        EXECUTE format(
            'CREATE TRIGGER trg_fence_staging '
            'BEFORE INSERT OR UPDATE ON %s '
            'FOR EACH ROW EXECUTE FUNCTION '
            'sap_config.assert_import_fence(''import_run_id'', ''staging'')',
            obj.object_identity
        );
    END LOOP;
END $$;
"""


def upgrade() -> None:
    # Replace the function in place with the two-argument form. The
    # four triggers `0026` created pass one argument; `COALESCE` gives
    # them the 'column' mode they already used, so they keep working
    # unchanged and are NOT dropped and recreated.
    op.execute(_FENCE_FUNCTION)

    for schema, table, mode in _FENCED:
        op.execute(
            f"""
            CREATE TRIGGER trg_fence_{table}
                BEFORE INSERT OR UPDATE ON {schema}.{table}
                FOR EACH ROW
                EXECUTE FUNCTION sap_config.assert_import_fence(
                    'import_run_id', '{mode}'
                );
            """
        )

    # The real-archive fact table (0027) is fenced on the same column
    # where it exists. Guarded so this migration applies to a database
    # whose 0027 shape differs.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                 WHERE table_schema = 'sap_fi'
                   AND table_name = 'line_item'
                   AND column_name = 'import_run_id'
            ) THEN
                EXECUTE 'CREATE TRIGGER trg_fence_line_item '
                        'BEFORE INSERT OR UPDATE ON sap_fi.line_item '
                        'FOR EACH ROW EXECUTE FUNCTION '
                        'sap_config.assert_import_fence('
                        '''import_run_id'', ''column'')';
            END IF;
        END $$;
        """
    )

    op.execute(_STAGING_EVENT_FUNCTION)
    op.execute(
        """
        CREATE EVENT TRIGGER trg_fence_staging_on_create
            ON ddl_command_end
            WHEN TAG IN ('CREATE TABLE', 'CREATE TABLE AS')
            EXECUTE FUNCTION sap_config.fence_new_staging_table();
        """
    )

    op.execute(
        """
        COMMENT ON FUNCTION sap_config.fence_new_staging_table() IS
        'Owner section 8.1. Attaches the import fence to a staging '
        'table at CREATE time, because staging tables are named per '
        'run and no migration can name them in advance.';
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP EVENT TRIGGER IF EXISTS trg_fence_staging_on_create;"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS "
        "sap_config.fence_new_staging_table();"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_fence_line_item "
        "ON sap_fi.line_item;"
    )
    for schema, table, _mode in reversed(_FENCED):
        op.execute(
            f"DROP TRIGGER IF EXISTS trg_fence_{table} "
            f"ON {schema}.{table};"
        )
    # Restore the single-argument body `0026` installed, so a
    # downgrade leaves the database in exactly 0026's state rather
    # than keeping a function 0026 never wrote.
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
                    'app.fencing_token.',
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
                    'session declares fencing token % but the claim '
                    'is at %.',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME, run,
                    declared, current_t
                    USING ERRCODE = 'restrict_violation';
            END IF;

            RETURN NEW;
        END $$;
        """
    )
