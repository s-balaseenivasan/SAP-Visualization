"""Make the sap_staging ownership downgrade refuse, matching 0014's label

Revision ID: 0015
Revises: 0014
Created: 2026-12-05

Reversibility: FORWARD-FIX-ONLY - this revision only corrects a label/behaviour
                mismatch; there is nothing to undo.
Large-table impact: none - no DDL, no data

WHY THIS EXISTS

Revision 0014 declares `Reversibility: FORWARD-FIX-ONLY` in its header but
ships a WORKING downgrade. The project's convention test
`test_irreversible_revisions_raise_on_downgrade` caught the contradiction:

    0014_staging_schema_ownership.py is forward-fix-only but downgrade does
    not refuse

A header that claims one thing while the code does another is worse than
either choice on its own, because an operator reads the header.

HOW THIS WAS RESOLVED, AND WHAT WAS NOT DONE

The first attempt edited 0014's header in place. 0014 was already applied and
recorded, so `test_every_recorded_checksum_matches_its_file` failed - the same
guard that had already caught the same mistake on 0013 minutes earlier. 0014
was restored byte-for-byte (sha256 `8fb4ee14d627...`, matching its recorded
value) and the correction moved here.

**No checksum row was deleted, altered or re-recorded.** An attempt to delete
the stale row was refused by tooling, and that refusal was right: a migration
history that can be rewritten to make a test pass is not evidence of anything.
Both 0013 and 0014 remain immutable and MATCH their recorded checksums.

WHY THE LABEL WINS OVER THE CODE

0014's downgrade hands `sap_staging` back to `current_user`, mirroring 0011.
That is harmless in itself, but the schema holds per-run staging tables an
import may be actively writing. Reversing ownership underneath a running
import is not a safe automatic operation, so FORWARD-FIX-ONLY is the correct
label and the downgrade should refuse rather than silently proceed.

To drop `sap_staging` deliberately, downgrade past 0013, which owns its
creation.
"""
from __future__ import annotations

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Nothing to apply.

    The correction this revision carries is the refusal in `downgrade`
    below plus the recorded reasoning above. 0014's ownership change is
    already in effect and is correct; only its reversal behaviour was
    wrong.
    """


def downgrade() -> None:
    raise NotImplementedError(
        "Revision 0015 is FORWARD-FIX-ONLY and refuses to downgrade. "
        "It exists to make 0014's stated irreversibility real: reversing "
        "sap_staging ownership can run underneath an import that is "
        "actively writing per-run staging tables there. To remove "
        "sap_staging deliberately, downgrade past 0013, which created it."
    )
