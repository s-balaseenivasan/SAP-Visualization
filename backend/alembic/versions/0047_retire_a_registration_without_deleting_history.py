"""Let a registration be RETIRED, so a re-import needs no deletion.

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-07

Reversibility: REVERSIBLE - `downgrade()` drops the two columns and
                restores the original unconditional UNIQUE constraint.
                It REFUSES if any row is retired, because dropping the
                columns would silently re-assert replay protection over
                a registration someone deliberately retired, and the
                duplicate it was retired to permit may already exist -
                in which case restoring the unconditional constraint
                fails anyway, at an arbitrary row, with a message about
                a unique violation rather than about the retirement.
                Better to refuse with the real reason.
Large-table impact: NONE on any fact table. Two nullable columns added
                to `sap_config.dataset_version`, which holds 7 rows; one
                index swapped for a partial index on the same columns.
                No fact table is read, rewritten or locked.

WHY THIS EXISTS
---------------
Measured 2026-12-07. ME2K_6400 imported 626,621 records that reconcile
cent-exact, but the purchasing chain that loaded them never advanced the
durable checkpoint (`records_committed = 0` against 626,621 committed
rows, claim left `IMPORTING`). The rows are sound; the claim metadata is
not, and it cannot be honestly repaired in place - `ClaimStore.advance`
documents itself as *"Must run in the data's txn"*, so advancing a
checkpoint after the fact would record a durable resume position that
was never atomic with its rows.

The obvious remedy - delete the registration and re-import - turned out
to be IMPOSSIBLE, in two layers:

1. `sap_config.dataset_version_history` holds a `NO ACTION` foreign key
   to `dataset_version`, so a version row cannot be deleted while its
   history exists. That is deliberate and correct: the history is
   append-only, and the rows pinning ME2K are the record of this very
   incident. Deleting them to free the version would destroy the audit
   trail.

2. `dataset_version_source_unique UNIQUE (dataset_id, extraction_run,
   source_checksum)` means REPLAY PROTECTION IS A DATABASE CONSTRAINT,
   not merely the `already_imported` query. All three columns are
   `NOT NULL`. A second version of identical source bytes is impossible
   by design - `already_imported` is the courteous early refusal, and the
   index is the control.

So the project had no way to retire a registration at all. The three
import chains (`real_fi_import`, `logistics_import`, `purchasing_import`)
each refuse a replay unconditionally, with no approved-re-import path
anywhere. This revision adds one.

WHY RETIREMENT RATHER THAN DELETION
-----------------------------------
A retired registration keeps its row, its history and its provenance.
Nothing is erased, so the question *"what happened to the first ME2K
import?"* stays answerable from the database rather than from a report.
That is the same reasoning as `SUPERSEDED` existing instead of versions
being deleted when replaced.

WHY THE CONSTRAINT BECOMES PARTIAL, NOT DROPPED
-----------------------------------------------
`WHERE retired_at IS NULL` keeps the guarantee exactly as strong for
every live registration: two LIVE versions of identical source bytes
remain impossible, enforced by PostgreSQL under concurrency. Only a
deliberately retired row steps out of the way. Dropping the constraint
and relying on `already_imported` alone was rejected for the reason
`0022` gives for preferring a partial unique index to a boolean flag: a
check in application code needs discipline to stay true, a constraint
holds regardless of which call site writes.

⚠ WHY `retired_at` IS NOT A STATE
----------------------------------
`SUPERSEDED` was the wrong tool and this revision exists partly because
of that. `SUPERSEDED` is TERMINAL - `publication._ALLOWED` gives it no
successors, deliberately, so a superseded version can never re-enter the
lifecycle. Superseding the two ME2K versions therefore closed the only
route that required no deletion. Retirement is orthogonal to state: it
says *"this registration no longer reserves its source identity"*, which
is a statement about replay protection, not about where the version sits
in the publication lifecycle.

⚠ RETIREMENT IS NOT A LICENCE TO DOUBLE-COUNT
----------------------------------------------
A retired version's ROWS are still in the fact table. Readers scope by
`dataset_version_id` and serve only the PUBLISHED version, so a retired
version's rows are unreachable through retrieval - the same position a
`SUPERSEDED` version's rows are in. The measured hazard this project
already recorded (*"a re-import doubles every unscoped reader"*) applies
unchanged: an UNSCOPED `count(*)` or `SUM` over the fact table will
include them. Retirement does not fix that and must not be read as
fixing it.
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None

_TABLE = "dataset_version"
_SCHEMA = "sap_config"
_CONSTRAINT = "dataset_version_source_unique"
_PARTIAL_INDEX = "dataset_version_source_unique_live"


def upgrade() -> None:
    op.add_column(
        _TABLE,
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        schema=_SCHEMA,
    )
    op.add_column(
        _TABLE,
        sa.Column("retired_reason", sa.Text(), nullable=True),
        schema=_SCHEMA,
    )

    # Q18: TIMESTAMPTZ, stored UTC. The reason is NOT nullable-by-habit:
    # a retirement without a recorded reason is indistinguishable from a
    # weakened gate, which is this project's measured lesson about
    # undocumented bypasses. Enforced by CHECK rather than by NOT NULL,
    # because the column must stay NULL for the 7 existing live rows.
    op.create_check_constraint(
        "dataset_version_retirement_has_a_reason",
        _TABLE,
        "(retired_at IS NULL AND retired_reason IS NULL) "
        "OR (retired_at IS NOT NULL "
        "    AND retired_reason IS NOT NULL "
        "    AND length(btrim(retired_reason)) >= 20)",
        schema=_SCHEMA,
    )

    # A PUBLISHED version must not be retired. Retirement releases a
    # source identity so the same bytes can be imported again; doing that
    # while the version is serving live retrieval would let two live
    # versions of one source exist, which is the thing the original
    # constraint prevents.
    op.create_check_constraint(
        "dataset_version_published_is_not_retired",
        _TABLE,
        "retired_at IS NULL OR state <> 'PUBLISHED'",
        schema=_SCHEMA,
    )

    # Swap the unconditional constraint for a partial unique index over
    # the SAME three columns. Order matters: create the replacement
    # first would collide with the incumbent, so the drop comes first,
    # and both happen in this one transaction - there is no window in
    # which replay protection is absent.
    op.drop_constraint(_CONSTRAINT, _TABLE, schema=_SCHEMA, type_="unique")
    op.create_index(
        _PARTIAL_INDEX,
        _TABLE,
        ["dataset_id", "extraction_run", "source_checksum"],
        unique=True,
        schema=_SCHEMA,
        postgresql_where=sa.text("retired_at IS NULL"),
    )

    op.execute(
        "COMMENT ON COLUMN sap_config.dataset_version.retired_at IS "
        "'When this registration stopped reserving its source identity "
        "(UTC). NULL means live. A retired registration keeps its row, "
        "its history and its provenance; only replay protection steps "
        "aside. NOT a lifecycle state - see 0047.'"
    )
    op.execute(
        "COMMENT ON COLUMN sap_config.dataset_version.retired_reason IS "
        "'Why this registration was retired. Required whenever "
        "retired_at is set, minimum 20 characters: a retirement with no "
        "recorded reason is indistinguishable from a weakened gate.'"
    )

    bind = op.get_bind()

    # --- Assertions. Each states what the database must now do. -------

    # ⚠ Compared against the table's OWN row count, not a literal.
    # The first version asserted `live != 7` - production's figure - and
    # it fired immediately on `sap_provision_test`, which holds 6. The
    # assertion was right to fail and the literal was wrong: the
    # requirement is "this revision retires NOTHING", which is a
    # relationship between two counts in whatever database is being
    # migrated, not a number. A per-database literal in a migration is a
    # value that drifts away from the measurement that produced it.
    total, live = bind.execute(
        sa.text(
            "SELECT count(*), count(*) FILTER (WHERE retired_at IS NULL) "
            "  FROM sap_config.dataset_version"
        )
    ).one()
    if live != total:
        raise RuntimeError(
            f"{total - live} of {total} registrations came out retired. "
            f"This revision adds the capability and must exercise it on "
            f"nothing: every existing registration stays live."
        )

    idx = bind.execute(
        sa.text(
            "SELECT indexdef FROM pg_indexes "
            " WHERE schemaname = 'sap_config' AND indexname = :n"
        ),
        {"n": _PARTIAL_INDEX},
    ).scalar_one_or_none()
    if idx is None or "retired_at IS NULL" not in idx:
        raise RuntimeError(
            f"the partial unique index is missing its predicate: {idx!r}. "
            f"Without `WHERE retired_at IS NULL` this is an "
            f"unconditional constraint and retirement cannot work."
        )
    if "UNIQUE" not in idx.upper():
        raise RuntimeError(
            f"the replacement index is not UNIQUE: {idx!r}. Replay "
            f"protection would be gone for every live registration."
        )

    gone = bind.execute(
        sa.text(
            "SELECT count(*) FROM pg_constraint "
            " WHERE conrelid = 'sap_config.dataset_version'::regclass "
            "   AND conname = :c"
        ),
        {"c": _CONSTRAINT},
    ).scalar_one()
    if gone:
        raise RuntimeError(
            "the original unconditional constraint is still present; "
            "two overlapping unique rules would make a retired row's "
            "re-import fail on the old one with a confusing message"
        )


def downgrade() -> None:
    bind = op.get_bind()
    retired = bind.execute(
        sa.text(
            "SELECT count(*) FROM sap_config.dataset_version "
            " WHERE retired_at IS NOT NULL"
        )
    ).scalar_one()
    if retired:
        raise RuntimeError(
            f"{retired} registration(s) are retired. Dropping these "
            f"columns would silently re-assert replay protection over a "
            f"registration deliberately retired, and any duplicate it "
            f"permitted would make the unconditional constraint fail at "
            f"an arbitrary row with a message about uniqueness rather "
            f"than about retirement. Resolve the retirements first."
        )

    op.drop_index(_PARTIAL_INDEX, _TABLE, schema=_SCHEMA)
    op.create_unique_constraint(
        _CONSTRAINT,
        _TABLE,
        ["dataset_id", "extraction_run", "source_checksum"],
        schema=_SCHEMA,
    )
    op.drop_constraint(
        "dataset_version_published_is_not_retired",
        _TABLE, schema=_SCHEMA, type_="check",
    )
    op.drop_constraint(
        "dataset_version_retirement_has_a_reason",
        _TABLE, schema=_SCHEMA, type_="check",
    )
    op.drop_column(_TABLE, "retired_reason", schema=_SCHEMA)
    op.drop_column(_TABLE, "retired_at", schema=_SCHEMA)
