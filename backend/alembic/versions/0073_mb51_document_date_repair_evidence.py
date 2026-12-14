"""Store the repair reason for a verified MB51 document date.

Revision ID: 0073
Revises: 0072

Reversibility: REVERSIBLE before repair evidence is loaded. Downgrade refuses
to discard evidence already stored. Upgrade adds a nullable column and checks
that repair evidence accompanies a valid date and the original source value.
"""
from alembic import op

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE materials_management.mb51
            ADD COLUMN document_date_repair_reason text,
            ADD CONSTRAINT mb51_document_date_repair_evidence CHECK (
                document_date_repair_reason IS NULL OR (
                    document_date IS NOT NULL AND document_date_source_value IS NOT NULL
                    AND NOT document_date_quarantined
                )
            )
    """)
    op.execute("""
        COMMENT ON COLUMN materials_management.mb51.document_date IS
        'Sourced from BLDAT. Quarantined values are NULL. For verified repairs,
        the delivered value and repair reason are retained alongside the date.'
    """)


def downgrade() -> None:
    if op.get_bind().exec_driver_sql("""
        SELECT EXISTS (SELECT 1 FROM materials_management.mb51
                       WHERE document_date_repair_reason IS NOT NULL)
    """).scalar_one():
        raise RuntimeError("MB51 contains document date repair evidence")
    op.execute("""
        ALTER TABLE materials_management.mb51 DROP COLUMN document_date_repair_reason
    """)
    op.execute("""
        COMMENT ON COLUMN materials_management.mb51.document_date IS
        'Sourced from BLDAT. Quarantined values are NULL and the delivered value
        is in document_date_source_value.'
    """)
