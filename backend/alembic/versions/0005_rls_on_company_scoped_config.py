"""RLS on company-scoped configuration tables

Revision ID: 0005
Revises: 0004
Created: 2026-12-04

Reversibility: REVERSIBLE
Large-table impact: none - configuration tables, tens of rows

Closes a gap the v_security_posture check found on a FRESH database:
sap_config.company_fiscal_variant carries bukrs and source_system but had
no RLS, so any application role could read every company's fiscal-variant
configuration. It is configuration rather than transaction data, but it
still discloses which company codes and source systems exist - which is
exactly the cross-company metadata leak RLS is meant to prevent.

sap_config.fiscal_year_variant is NOT company-scoped (it describes variant
shapes such as K4/V3) and correctly needs no policy.
"""
from __future__ import annotations

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        SELECT sap_config.apply_fact_rls('sap_config', 'company_fiscal_variant');
    """)
    # tcode_selection_config is not company-scoped (it is keyed by
    # t_code + dataset_id), so it is deliberately left without a policy.


def downgrade() -> None:
    op.execute("""
        DROP POLICY IF EXISTS p_company_source ON sap_config.company_fiscal_variant;
        ALTER TABLE sap_config.company_fiscal_variant NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE sap_config.company_fiscal_variant DISABLE ROW LEVEL SECURITY;
    """)
