"""Add work order issue scheduling and the operation date index."""

from alembic import op
import sqlalchemy as sa


revision = "0009_workbench_schedule"
down_revision = "0008_bom_material_grade"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "work_order_issue",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("order_id", sa.Integer, sa.ForeignKey("work_order.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("due_on", sa.Date, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("updated_by", sa.Integer, sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('pending','in_progress','resolved') AND revision > 0",
                           name="ck_work_order_issue_state"),
    )
    op.create_index("ix_work_order_issue_order_id", "work_order_issue", ["order_id"])
    op.create_index("ix_work_order_issue_schedule", "work_order_issue", ["status", "due_on", "id"])
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM work_order_issue) THEN
                RAISE EXCEPTION 'Scheduled issues exist; preserve scheduling data before downgrading';
            END IF;
        END $$;
    """)
    op.drop_index("ix_audit_log_created_at", table_name="audit_log")
    op.drop_table("work_order_issue")
