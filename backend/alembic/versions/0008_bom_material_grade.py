"""Store imported material grades on BOM installation positions."""

from alembic import op
import sqlalchemy as sa


revision = "0008_bom_material_grade"
down_revision = "0007_route_revision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("bom_item", sa.Column("material_grade", sa.Text(), nullable=True))


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM bom_item WHERE material_grade IS NOT NULL) THEN
                RAISE EXCEPTION 'BOM material grades exist; preserve them before downgrading';
            END IF;
        END $$;
    """)
    op.drop_column("bom_item", "material_grade")
