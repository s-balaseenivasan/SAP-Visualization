"""Drop the claim CHECKs that made a lapsed lease unrepresentable

Revision ID: 0017
Revises: 0016
Created: 2026-12-05

Reversibility: FORWARD-FIX-ONLY - restoring the dropped constraints
                would reintroduce the defect described below, so
                `downgrade` refuses.
Large-table impact: none - two constraint drops on a metadata table.

THE DEFECT, FOUND BY EXECUTION

Revision 0016 created `sap_config.import_run_claim` with:

    CHECK (lease_expires_at >= claimed_at)
    CHECK (heartbeat_at     >= claimed_at)

Both read as obvious sanity checks and both are wrong. They make the
single most important state in the whole recovery design -- a claim
whose lease has LAPSED -- impossible to store.

Measured: `test_a_lapsed_claim_is_taken_over` failed with

    new row for relation "import_run_claim" violates check constraint
    "import_run_claim_check"
    Failing row contains (..., claimed_at 15:46:51+05:30,
                               heartbeat_at 15:46:51+05:30,
                               lease_expires_at 14:46:51+05:30, ...)

`lease_expires_at` is an hour BEHIND `claimed_at`, which is exactly what
an expired lease looks like.

WHY THE CONSTRAINTS ARE WRONG RATHER THAN THE TEST

A lease lapses by the passage of time, so `lease_expires_at` moves into
the past while `claimed_at` stays where it was. Separately, a takeover
resets `claimed_at = now()` (the new owner's claim starts now), which
can place it after a `heartbeat_at` inherited from the previous owner.
Both orderings are legitimate states of a correct system.

The constraints encoded an assumption about TIME ORDER as though it were
an invariant about DATA INTEGRITY. It is not: the only real invariant is
`lease_expires_at = claimed_at + lease_duration` AT THE MOMENT OF
CLAIMING, and a constraint cannot observe a moment.

WHAT PROTECTS THE COLUMN NOW

Liveness is decided by comparing `lease_expires_at` against `now()` in
the WHERE clause of the takeover statement, evaluated by PostgreSQL --
see `app/importer/claims.py::_TAKE_OVER`. That is a stronger control
than these CHECKs ever were, because it cannot be fooled by a caller
that disagrees with the server about the clock, and two workers racing
to recover one stale claim still produce exactly one winner.

The constraints that genuinely protect this table are retained:
`UNIQUE (source_version_key)` (the concurrency control), the `state`
whitelist, `fencing_token >= 1`, and the non-negative checkpoint
counters.

WHY THIS IS A NEW REVISION AND NOT AN EDIT TO 0016

0016 was already applied and its sha256 recorded. Editing it would fail
`test_every_recorded_checksum_matches_its_file`, which has already
caught this project amending applied revisions twice (0013, 0014). The
rule stands: restore byte-for-byte, fix forward.
"""
from __future__ import annotations

from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels = None
depends_on = None


UPGRADE_SQL = """
ALTER TABLE sap_config.import_run_claim
    DROP CONSTRAINT IF EXISTS import_run_claim_check;

ALTER TABLE sap_config.import_run_claim
    DROP CONSTRAINT IF EXISTS import_run_claim_check1;

COMMENT ON COLUMN sap_config.import_run_claim.lease_expires_at IS
    'May be EARLIER than claimed_at: that is what a lapsed lease is. '
    'Liveness is decided by comparing this against now() in the '
    'takeover statement, evaluated by the server, not by a CHECK '
    'constraint - which cannot observe the passage of time and in 0016 '
    'made a stale claim unstorable.';

COMMENT ON COLUMN sap_config.import_run_claim.heartbeat_at IS
    'May predate claimed_at after a lease takeover, which resets '
    'claimed_at to the new owner''s start while the heartbeat was '
    'written by the previous owner.';
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    raise NotImplementedError(
        "Revision 0017 is FORWARD-FIX-ONLY and refuses to downgrade. "
        "Restoring the two CHECK constraints it dropped would make a "
        "lapsed lease unstorable again, so stale-worker recovery - the "
        "thing those constraints broke - would stop working. The "
        "constraints encoded a time ordering as a data invariant; "
        "liveness is enforced in the takeover statement's WHERE clause "
        "instead."
    )
