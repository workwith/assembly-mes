"""Apply published route revisions to pending tasks in a paused order."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0007_route_revision"
down_revision = "0006_direct_completion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "work_order_route_revision",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("order_id", sa.Integer, sa.ForeignKey("work_order.id"), nullable=False),
        sa.Column("source_route_id", sa.Integer, sa.ForeignKey("process_route.id"), nullable=False),
        sa.Column("target_route_id", sa.Integer, sa.ForeignKey("process_route.id"), nullable=False),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("preview", postgresql.JSONB, nullable=False),
        sa.Column("transaction_id", sa.BigInteger, server_default=sa.text("txid_current()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("source_route_id <> target_route_id", name="ck_work_order_route_revision_distinct"),
    )
    op.create_index("ix_work_order_route_revision_order", "work_order_route_revision", ["order_id", "id"])
    op.execute("""
        CREATE TRIGGER immutable_production_history BEFORE UPDATE OR DELETE ON work_order_route_revision
          FOR EACH ROW EXECUTE FUNCTION protect_production_history();
        CREATE TRIGGER prohibit_production_truncate BEFORE TRUNCATE ON work_order_route_revision
          FOR EACH STATEMENT EXECUTE FUNCTION protect_production_history();

        CREATE FUNCTION protect_revision_task_history() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
          pending_task bigint;
          target_route integer;
        BEGIN
          IF TG_TABLE_NAME = 'execution_task' THEN
            IF TG_OP = 'UPDATE' AND (to_jsonb(OLD) - ARRAY['status','assigned_user_id']) =
                                    (to_jsonb(NEW) - ARRAY['status','assigned_user_id']) THEN
              RETURN NEW;
            END IF;
            IF TG_OP <> 'UPDATE' OR OLD.status <> 'pending' OR NEW.status <> 'pending' OR
               ROW(OLD.id, OLD.unit_id, OLD.operation_key) IS DISTINCT FROM ROW(NEW.id, NEW.unit_id, NEW.operation_key) THEN
              RAISE EXCEPTION 'production snapshot is immutable';
            END IF;
            pending_task := OLD.id;
            target_route := NEW.route_id;
          ELSE
            IF TG_OP <> 'DELETE' THEN RAISE EXCEPTION 'production snapshot is immutable'; END IF;
            pending_task := OLD.task_id;
          END IF;

          IF EXISTS (
              SELECT FROM execution_task t JOIN production_unit u ON u.id=t.unit_id
              JOIN work_order w ON w.id=u.work_order_id
              JOIN work_order_route_revision rev ON rev.order_id=w.id
              WHERE t.id=pending_task AND t.status='pending' AND w.status='paused'
                AND u.assembly_status<>'completed' AND rev.transaction_id=txid_current()
                AND (target_route IS NULL OR target_route=rev.target_route_id)
                AND NOT EXISTS (SELECT FROM assembly_record r WHERE r.task_id=t.id)
          ) THEN
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
          END IF;
          RAISE EXCEPTION 'production snapshot is immutable';
        END;
        $$;
    """)
    switch_task_guards("protect_revision_task_history")


def switch_task_guards(function: str) -> None:
    for table in ("execution_task", "execution_dependency", "execution_material"):
        op.execute(f"""
            DROP TRIGGER immutable_production_history ON {table};
            CREATE TRIGGER immutable_production_history BEFORE UPDATE OR DELETE ON {table}
              FOR EACH ROW EXECUTE FUNCTION {function}();
        """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM work_order_route_revision)
              THEN RAISE EXCEPTION 'Published route changes were applied; preserve the work order history'; END IF;
        END $$;
    """)
    switch_task_guards("protect_production_history")
    op.execute("DROP FUNCTION protect_revision_task_history()")
    op.drop_table("work_order_route_revision")
