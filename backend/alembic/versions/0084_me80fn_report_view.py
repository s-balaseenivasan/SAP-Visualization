"""Join ME80FN purchasing items to their verified header selection fields."""

from alembic import op

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE VIEW materials_management.me80fn_report WITH (security_invoker = true) AS
        SELECT i.fact_id, i.dataset_version_id, i.t_code, i.company_code,
               i.purchasing_document_number, i.purchasing_document_item_number,
               h.document_date, h.document_status_code, h.vendor_number AS vendor_code,
               i.material_number AS material_code, i.item_short_text, i.plant_code,
               i.order_quantity, i.net_order_value, h.currency_code
          FROM materials_management.me80fn i
          JOIN materials_management.me80fn_purchase_order h
            ON h.dataset_version_id = i.dataset_version_id
           AND h.purchasing_document_number = i.purchasing_document_number
           AND h.company_code = i.company_code
    """)
    op.execute("GRANT SELECT ON materials_management.me80fn_report TO sap_app, sap_reporting")


def downgrade() -> None:
    op.execute("DROP VIEW materials_management.me80fn_report")
