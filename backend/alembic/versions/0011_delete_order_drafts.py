"""Allow deleting drafts without weakening work order history protection."""

from alembic import op


revision = "0011_delete_order_drafts"
down_revision = "0010_part_photos"
branch_labels = None
depends_on = None


def replace_transition_trigger(events: str) -> None:
    op.execute("DROP TRIGGER work_order_transition ON work_order")
    op.execute(f"""
        CREATE TRIGGER work_order_transition BEFORE {events} ON work_order
            FOR EACH ROW EXECUTE FUNCTION protect_work_order()
    """)


def upgrade() -> None:
    replace_transition_trigger("INSERT OR UPDATE")
    op.execute("""
        CREATE FUNCTION protect_work_order_deletion() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status <> 'draft' THEN
                RAISE EXCEPTION 'work order history cannot be deleted';
            END IF;
            RETURN OLD;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER protect_work_order_deletion BEFORE DELETE ON work_order
            FOR EACH ROW EXECUTE FUNCTION protect_work_order_deletion()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER protect_work_order_deletion ON work_order")
    op.execute("DROP FUNCTION protect_work_order_deletion()")
    replace_transition_trigger("INSERT OR UPDATE OR DELETE")
