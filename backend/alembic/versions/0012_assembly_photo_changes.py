"""Record photo removals and replacements without rewriting assembly history."""

from alembic import op
import sqlalchemy as sa


revision = "0012_assembly_photo_changes"
down_revision = "0011_delete_order_drafts"
branch_labels = None
depends_on = None

INSTALL = (
    "(kind = 'install' AND quantity > 0 AND quantity < 'Infinity'::numeric AND quantity IS NOT NULL "
    "AND requirement_id IS NOT NULL AND position_key IS NOT NULL)"
)
FINISH = "(kind IN ('finish','inspect') AND quantity IS NULL AND requirement_id IS NULL AND position_key IS NULL)"


def replace_record_check(evidence_kinds: str) -> None:
    op.drop_constraint("ck_assembly_record_kind", "assembly_record", type_="check")
    op.create_check_constraint(
        "ck_assembly_record_kind", "assembly_record",
        f"{INSTALL} OR (kind IN ({evidence_kinds}) AND quantity IS NULL "
        f"AND (requirement_id IS NULL) = (position_key IS NULL)) OR {FINISH}",
    )


def upgrade() -> None:
    replace_record_check("'evidence','remove_photo','replace_photo'")
    op.create_table(
        "assembly_photo_change",
        sa.Column("photo_id", sa.Integer(), sa.ForeignKey("assembly_photo.id"), primary_key=True, autoincrement=False),
        sa.Column("record_id", sa.Integer(), sa.ForeignKey("assembly_record.id"), nullable=False, unique=True),
    )
    op.execute("""
        CREATE TRIGGER protect_history BEFORE UPDATE OR DELETE ON assembly_photo_change
            FOR EACH ROW EXECUTE FUNCTION protect_production_history();
        CREATE TRIGGER prohibit_truncate BEFORE TRUNCATE ON assembly_photo_change
            FOR EACH STATEMENT EXECUTE FUNCTION protect_production_history();
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM assembly_photo_change) THEN
                RAISE EXCEPTION 'Assembly photo change history must be preserved';
            END IF;
        END $$;
    """)
    op.drop_table("assembly_photo_change")
    replace_record_check("'evidence'")
