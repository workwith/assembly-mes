"""Store installation guidance on route materials and their execution snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "0014_material_instruction"
down_revision = "0013_warehouse"
branch_labels = None
depends_on = None

TABLES = ("operation_material", "execution_material")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("instruction", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM operation_material WHERE instruction <> '')
                OR EXISTS (SELECT 1 FROM execution_material WHERE instruction <> '') THEN
                RAISE EXCEPTION 'Installation guidance must be preserved';
            END IF;
        END $$;
    """)
    for table in reversed(TABLES):
        op.drop_column(table, "instruction")
