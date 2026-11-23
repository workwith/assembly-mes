"""Freeze per-installation photo requirements and allow scoped evidence."""

from alembic import op
import sqlalchemy as sa


revision = "0010_part_photos"
down_revision = "0009_workbench_schedule"
branch_labels = None
depends_on = None

RULE_TABLES = (
    ("operation_material", "ck_operation_material_photo"),
    ("execution_material", "ck_execution_material_photo"),
)
INSTALL = (
    "(kind = 'install' AND quantity > 0 AND quantity < 'Infinity'::numeric AND quantity IS NOT NULL "
    "AND requirement_id IS NOT NULL AND position_key IS NOT NULL)"
)


def upgrade() -> None:
    for table, name in RULE_TABLES:
        op.add_column(table, sa.Column("photo_required", sa.Boolean(), nullable=False, server_default=sa.false()))
        op.create_check_constraint(name, table, "NOT photo_required OR purpose = 'install'")
    op.drop_constraint("ck_assembly_record_kind", "assembly_record", type_="check")
    op.create_check_constraint(
        "ck_assembly_record_kind", "assembly_record",
        INSTALL + " OR (kind = 'evidence' AND quantity IS NULL AND (requirement_id IS NULL) = (position_key IS NULL)) OR "
        "(kind IN ('finish','inspect') AND quantity IS NULL AND requirement_id IS NULL AND position_key IS NULL)",
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM operation_material WHERE photo_required)
                OR EXISTS (SELECT 1 FROM execution_material WHERE photo_required)
                OR EXISTS (SELECT 1 FROM assembly_record WHERE kind = 'evidence' AND requirement_id IS NOT NULL)
            THEN RAISE EXCEPTION 'Per-installation photo rules or evidence must be preserved';
            END IF;
        END $$;
    """)
    op.drop_constraint("ck_assembly_record_kind", "assembly_record", type_="check")
    op.create_check_constraint(
        "ck_assembly_record_kind", "assembly_record",
        INSTALL + " OR (kind IN ('evidence','finish','inspect') AND quantity IS NULL "
        "AND requirement_id IS NULL AND position_key IS NULL)",
    )
    for table, name in RULE_TABLES:
        op.drop_constraint(name, table, type_="check")
        op.drop_column(table, "photo_required")
