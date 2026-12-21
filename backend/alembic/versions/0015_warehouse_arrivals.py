"""Allow unclassified stock and record arrivals independently of inventory."""
from alembic import op
import sqlalchemy as sa

revision = "0015_warehouse_arrivals"
down_revision = "0014_material_instruction"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("spare_stock", "category_id", nullable=True)
    op.drop_constraint("uq_spare_stock_location", "spare_stock", type_="unique")
    op.create_index("uq_spare_stock_location", "spare_stock", ["name", "specification", "rack", "level", "slot"],
                    unique=True, postgresql_where=sa.text("name <> ''"))
    op.execute("INSERT INTO sys_role (code, label) VALUES ('warehouse', '库房人员')")
    op.execute("INSERT INTO sys_role_permission (role_code, permission_code) VALUES ('warehouse', 'warehouse.manage')")
    op.create_table(
        "warehouse_arrival",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("specification", sa.String(240), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 6)),
        sa.Column("unit", sa.String(30), nullable=False),
        sa.Column("supplier", sa.String(160), nullable=False),
        sa.Column("tracking_number", sa.String(100), nullable=False),
        sa.Column("note", sa.String(1000), nullable=False),
        sa.Column("operator_id", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("operator_name", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("request_key", sa.String(36), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_arrival_quantity"),
        sa.UniqueConstraint("operator_id", "request_key", name="uq_arrival_request"),
    )
    op.create_index("ix_arrival_time", "warehouse_arrival", ["created_at", "id"])
    op.create_table(
        "warehouse_arrival_photo",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("arrival_id", sa.Integer(), sa.ForeignKey("warehouse_arrival.id"), nullable=False),
        sa.Column("object_key", sa.String(180), nullable=False, unique=True),
        sa.Column("content_type", sa.String(60), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
    )
    op.create_index("ix_warehouse_arrival_photo_arrival_id", "warehouse_arrival_photo", ["arrival_id"])


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM warehouse_arrival)
               OR EXISTS (SELECT 1 FROM spare_stock WHERE category_id IS NULL OR name = '')
               OR EXISTS (SELECT 1 FROM sys_user_role WHERE role_code = 'warehouse') THEN
                RAISE EXCEPTION 'Preserve warehouse data before downgrade';
            END IF;
        END $$;
    """)
    op.drop_table("warehouse_arrival_photo")
    op.drop_table("warehouse_arrival")
    op.execute("DELETE FROM sys_role_permission WHERE role_code = 'warehouse'")
    op.execute("DELETE FROM sys_role WHERE code = 'warehouse'")
    op.drop_index("uq_spare_stock_location", table_name="spare_stock")
    op.create_unique_constraint("uq_spare_stock_location", "spare_stock", ["name", "specification", "rack", "level", "slot"])
    op.alter_column("spare_stock", "category_id", nullable=False)
