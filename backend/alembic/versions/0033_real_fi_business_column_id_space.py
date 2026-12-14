"""Admit the REAL_FI business-column id space for quarantine evidence.

Reversibility: REVERSIBLE, with one documented condition. `downgrade()`
restores `0025`'s three-value allow-list, which REFUSES if any row
already records `REAL_FI` - PostgreSQL validates the restored CHECK
against existing rows. That is deliberate and is the safe direction: a
downgrade that silently relabelled or deleted real quarantine evidence
to fit an older constraint would destroy the audit trail this table
exists to hold. To downgrade, the `REAL_FI` evidence must be dealt with
explicitly first, which is a decision, not a migration step.

Large-table impact: LOW. `sap_config.import_quarantine_event` holds
9,750 rows in `sap_provision_test` and 0 in `historical_data`
(measured 2026-12-06). Dropping a CHECK is metadata-only; adding one
scans the relation once to validate, with no rewrite. The constraint is
deliberately NOT declared `NOT VALID`: an unvalidated allow-list would
let an unknown id space already in the table stay unnoticed, and the
whole point of the constraint is that a synthetic-pilot id can never be
mistaken for an approved registry concept.

WHY
---
Measured 2026-12-06 by executing the real import: the approved FI chain
wrote NO durable quarantine evidence at all, so production
`historical_data` held **0** `import_quarantine_event` rows and **0**
`import_counter` rows after three real imports that quarantined 76
document dates. Wiring the evidence in exposed this constraint
immediately:

    new row ... violates check constraint
    "import_quarantine_event_business_column_id_space_check"
    DETAIL: ... REAL_FI, (whole record), ... ROW_LEVEL_REJECTION ...

`real_chain.REAL_ID_BASE` (8000+) has always been a THIRD id space,
disjoint from the application registry's 1001-1021 and the synthetic
pilot's 7000-7013, and its own comment said so - but `0025`'s allow-list
and `quarantine_store._ID_SPACES` each named only three values, and the
Python copy was widened first. Two copies of one allow-list, drifting:
the same defect class as the plausible-year bound that lived in two
modules until one admitted the value it existed to catch.

The alternatives were worse, not merely different:

* `UNSPECIFIED` would say "the id space is unknown" about ids this
  project assigns deliberately;
* `REGISTRY` would claim these are owner-APPROVED registry concepts.
  They are layout-verified, not approved - Q20 (vendor) and Q22
  (payment date) are still open for these very datasets.

Neither is a naming preference. Recording real evidence under either
would misstate the provenance of the id it carries, which is what this
column exists to pin down.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONSTRAINT: str = (
    "import_quarantine_event_business_column_id_space_check"
)

#: Must stay in step with `quarantine_store._ID_SPACES`. A test asserts
#: the two are equal, so neither copy can be widened alone again.
_SPACES: tuple[str, ...] = (
    "REGISTRY",
    "SYNTHETIC_PILOT",
    "REAL_FI",
    "UNSPECIFIED",
)


def _values(spaces: tuple[str, ...]) -> str:
    return ", ".join("'" + s + "'" for s in spaces)


def upgrade() -> None:
    op.execute(
        f"ALTER TABLE sap_config.import_quarantine_event "
        f"DROP CONSTRAINT IF EXISTS {_CONSTRAINT}"
    )
    op.execute(
        f"ALTER TABLE sap_config.import_quarantine_event "
        f"ADD CONSTRAINT {_CONSTRAINT} CHECK ("
        f"business_column_id_space IN ({_values(_SPACES)}))"
    )


def downgrade() -> None:
    # Restores 0025's three values. REFUSES while any REAL_FI row
    # exists - see the Reversibility note above. Deliberate.
    op.execute(
        f"ALTER TABLE sap_config.import_quarantine_event "
        f"DROP CONSTRAINT IF EXISTS {_CONSTRAINT}"
    )
    op.execute(
        f"ALTER TABLE sap_config.import_quarantine_event "
        f"ADD CONSTRAINT {_CONSTRAINT} CHECK ("
        f"business_column_id_space IN "
        f"({_values(('REGISTRY', 'SYNTHETIC_PILOT', 'UNSPECIFIED'))}))"
    )
