"""Give `logistics` and `purchasing` the standard sap_migration ownership.

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-07

Reversibility: REVERSIBLE - `downgrade()` returns each schema's ownership
                to the role running the downgrade, which is the state
                `0043`/`0044` actually left behind ("owned by whoever ran
                the migration"). Verified by roundtrip 2026-12-07 on
                `sap_provision_test`: downgrade -> `postgres` on both
                schemas, upgrade -> `sap_migration` on both.

                ⚠ NOT declared forward-fix-only, although `0014` - this
                revision's precedent for the identical fix - is. (The
                token is deliberately not spelled in full anywhere in
                this file: `test_irreversible_revisions_raise_on_downgrade`
                matches it as a SUBSTRING and cannot distinguish a
                declaration from prose discussing one, so merely
                explaining the choice would re-trip it. Same class as the
                `real_chain` assertion that failed on its own comment
                mentioning the year it excluded.)
                That declaration is only operationally true for `0014` because
                revision `0015` refuses to downgrade and therefore seals
                the chain above it (`TestRevisionQuality.SEALED_BY_SUCCESSOR`,
                with `test_a_sealing_revision_actually_refuses` as its
                counterpart). Nothing seals the chain above `0046`, so
                copying the stronger-sounding wording would have been a
                declaration the database does not enforce - a comment
                asserting a property nothing checks, which this project
                has already measured once in `0026`.
Large-table impact: NONE - two catalogue ownership changes. No table is
                read or rewritten, no lock taken on any fact table.

WHY THIS EXISTS, AND WHY IT IS A SEPARATE REVISION
--------------------------------------------------
THE SAME DEFECT AS `0013`, TWICE MORE. Revision `0043` created the
`logistics` schema and `0044` created `purchasing`, and neither set an
owner - so each ended up owned by whichever role ran the migration,
measured 2026-12-07 as `postgres`:

    postgres       logistics
    postgres       purchasing
    sap_migration  (the other 17 managed schemas)

`0014`'s docstring records the identical finding for `sap_staging` after
`0013`, and `0011`'s for `sap_auth`/`sap_synthetic` after `0010`. This is
now the third occurrence, which says the omission is a property of how a
new schema gets added rather than three unrelated slips - noted so the
next schema-creating revision sets the owner in the same statement.

The applied revisions are NOT edited. `0043` and `0044` are recorded in
`sap_config.migration_checksum`, and the project's guard
`test_every_recorded_checksum_matches_its_file` exists precisely to stop
an in-place fix; its error message prescribes this remedy: *"An applied
migration is immutable: restore the original and put the change in a NEW
revision."* No checksum row is deleted, altered or re-recorded here.

HOW IT WAS FOUND, WHICH IS THE PART WORTH KEEPING
-------------------------------------------------
Not by reading `0043`/`0044`. `0045` added `logistics` and `purchasing`
to `EXPECTED_SCHEMAS` in `app/db/migration_safety.py` - they had been
missing from that Python literal while the database's own
`sap_config.managed_schemas()` already derived them - and the moment they
entered the list, the parametrized provisioning test
`test_schema_owned_by_migration_role[logistics|purchasing]` failed.

So one stale literal was hiding a second, unrelated defect: a schema
absent from `EXPECTED_SCHEMAS` is a schema several `verify` security
checks are told to ignore AND a schema no ownership test is generated
for. Two gaps, one cause.

WHAT THIS DOES NOT CHANGE
-------------------------
⚠ TABLE ownership is deliberately untouched. Measured 2026-12-07, all
three fact tables are owned by `postgres`:

    postgres  financial_accounting.line_item
    postgres  logistics.stock_transfer
    postgres  purchasing.document_item

That is the archive's existing, CONSISTENT state - `line_item` has been
that way since long before `0043` - so it is not a regression introduced
by the two new tables, and changing it would be a separate decision
affecting the published 1.5 M-row table. Table ownership matters because
a table's owner can `ALTER` it, including dropping RLS; `financial_accounting.line_item`
already carries that exposure and no test asserts otherwise. Recorded as
an observation, NOT fixed here and NOT asserted away.

No policy, grant, trigger, constraint or row is touched. `ALTER SCHEMA
... OWNER TO` changes one catalogue entry each.
"""
from __future__ import annotations

from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None

#: The two schemas created without an owner. Named literally, not derived
#: from `managed_schemas()`: deriving would silently re-own any future
#: schema this revision never examined.
_SCHEMAS = ("logistics", "purchasing")


def upgrade() -> None:
    bind = op.get_bind()
    for schema in _SCHEMAS:
        bind.exec_driver_sql(f"ALTER SCHEMA {schema} OWNER TO sap_migration")

    # Verify on the catalogue rather than trusting the statement. A
    # migration that reports success without checking is how the original
    # omission survived two revisions.
    wrong = bind.exec_driver_sql(
        "SELECT nspname, pg_get_userbyid(nspowner) FROM pg_namespace "
        " WHERE nspname = ANY(ARRAY['logistics','purchasing']) "
        "   AND pg_get_userbyid(nspowner) <> 'sap_migration'"
    ).fetchall()
    if wrong:
        detail = ", ".join(f"{r[0]} owned by {r[1]}" for r in wrong)
        raise RuntimeError(
            f"schema ownership not applied: {detail}. Every other managed "
            "schema is owned by sap_migration; an outlier means a role "
            "other than the migration role can create and drop objects "
            "beside a published fact table."
        )

    # The two new fact tables must still be protected afterwards. Changing
    # a schema's owner does not touch a table's RLS, but asserting it here
    # is cheap and this is the revision that would be blamed.
    unprotected = bind.exec_driver_sql(
        "SELECT schema_name, table_name FROM sap_config.v_rls_coverage "
        " WHERE schema_name = ANY(ARRAY['logistics','purchasing']) "
        "   AND (NOT rls_enabled OR NOT rls_forced OR policy_count = 0)"
    ).fetchall()
    if unprotected:
        detail = ", ".join(f"{r[0]}.{r[1]}" for r in unprotected)
        raise RuntimeError(
            f"RLS lost on {detail} while changing schema ownership. "
            "Refusing to leave a fact table unprotected."
        )


def downgrade() -> None:
    # Returns ownership to the running role, which is what `0011` and
    # `0014` do. This is a forward fix: the previous state was "owned by
    # whoever ran the migration", and that is what a downgrade restores.
    # `op.execute`, NOT `exec_driver_sql`: the driver treats `%` as a
    # client-side placeholder, so `format('... %I', current_user)` raises
    # `incomplete placeholder: '%'`. That is the defect `0043` hit on its
    # first apply (a `%` inside an SQL comment) and `0014` - the precedent
    # for this whole revision - already uses `op.execute` for this exact
    # statement.
    for schema in _SCHEMAS:
        op.execute(
            f"DO $$ BEGIN EXECUTE format("
            f"'ALTER SCHEMA {schema} OWNER TO %I', current_user); END $$;"
        )
