"""Add administrator-managed spare stock and warehouse categories."""

from alembic import op
import sqlalchemy as sa

revision = "0013_warehouse"
down_revision = "0012_assembly_photo_changes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "spare_category",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False, unique=True),
    )
    op.create_table(
        "spare_stock",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("spare_category.id"), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("specification", sa.String(240), nullable=False),
        sa.Column("rack", sa.String(60), nullable=False),
        sa.Column("level", sa.String(30), nullable=False),
        sa.Column("slot", sa.String(30), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("object_key", sa.String(180), unique=True),
        sa.Column("content_type", sa.String(60)),
        sa.Column("size", sa.Integer()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("quantity >= 0 AND revision > 0", name="ck_spare_stock_values"),
        sa.UniqueConstraint("name", "specification", "rack", "level", "slot", name="uq_spare_stock_location"),
    )
    op.create_index("ix_spare_stock_category_id", "spare_stock", ["category_id"])
    op.create_index("ix_spare_stock_rack", "spare_stock", ["rack"])
    op.execute("INSERT INTO sys_permission (code) VALUES ('warehouse.manage')")
    op.execute("INSERT INTO sys_role_permission (role_code, permission_code) VALUES ('administrator', 'warehouse.manage')")


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM spare_stock) OR EXISTS (SELECT 1 FROM spare_category) THEN
                RAISE EXCEPTION 'Warehouse data must be preserved';
            END IF;
        END $$;
    """)
    op.execute("DELETE FROM sys_role_permission WHERE permission_code = 'warehouse.manage'")
    op.execute("DELETE FROM sys_permission WHERE code = 'warehouse.manage'")
    op.drop_table("spare_stock")
    op.drop_table("spare_category")
