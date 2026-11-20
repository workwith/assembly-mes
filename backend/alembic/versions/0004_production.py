"""Work orders and unit execution snapshots"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0004_production'
down_revision = '0003_routing'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('work_order',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(length=80), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('product_model_id', sa.Integer(), nullable=False),
        sa.Column('bom_version_id', sa.Integer(), nullable=False),
        sa.Column('route_id', sa.Integer(), nullable=False),
        sa.Column('planned_count', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('issued_by', sa.Integer(), nullable=True),
        sa.Column('issued_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('closed_by', sa.Integer(), nullable=True),
        sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('close_reason', sa.Text(), nullable=True),
        sa.CheckConstraint("(status = 'draft' AND issued_at IS NULL AND issued_by IS NULL AND closed_at IS NULL AND closed_by IS NULL AND close_reason IS NULL) OR (status IN ('issued','paused') AND issued_at IS NOT NULL AND issued_by IS NOT NULL AND closed_at IS NULL AND closed_by IS NULL AND close_reason IS NULL) OR (status = 'closed' AND issued_at IS NOT NULL AND issued_by IS NOT NULL AND closed_at IS NOT NULL AND closed_by IS NOT NULL AND close_reason IS NOT NULL)", name='ck_work_order_state'),
        sa.CheckConstraint('planned_count BETWEEN 1 AND 100 AND revision > 0', name='ck_work_order_plan'),
        sa.ForeignKeyConstraint(['bom_version_id'], ['bom_version.id'], ),
        sa.ForeignKeyConstraint(['closed_by'], ['sys_user.id'], ),
        sa.ForeignKeyConstraint(['created_by'], ['sys_user.id'], ),
        sa.ForeignKeyConstraint(['issued_by'], ['sys_user.id'], ),
        sa.ForeignKeyConstraint(['product_model_id'], ['product_model.id'], ),
        sa.ForeignKeyConstraint(['route_id', 'bom_version_id'], ['process_route.id', 'process_route.bom_version_id'], name='fk_work_order_route_bom'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code')
    )
    op.create_index(op.f('ix_work_order_product_model_id'), 'work_order', ['product_model_id'], unique=False)
    op.create_table('production_unit',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('work_order_id', sa.Integer(), nullable=False),
        sa.Column('ordinal', sa.Integer(), nullable=False),
        sa.Column('serial_no', sa.String(length=85), nullable=False),
        sa.Column('qr_id', sa.Uuid(), nullable=False),
        sa.Column('assembly_status', sa.String(length=16), nullable=False),
        sa.Column('experiment_status', sa.String(length=16), nullable=False),
        sa.Column('release_status', sa.String(length=16), nullable=False),
        sa.CheckConstraint("assembly_status IN ('not_started','in_progress','completed')", name='ck_unit_assembly_status'),
        sa.CheckConstraint("experiment_status IN ('not_run','in_progress','passed','failed')", name='ck_unit_experiment_status'),
        sa.CheckConstraint("release_status IN ('pending','released','blocked') AND (release_status <> 'released' OR (assembly_status = 'completed' AND experiment_status = 'passed'))", name='ck_unit_release_status'),
        sa.CheckConstraint('ordinal > 0', name='ck_production_unit_ordinal'),
        sa.ForeignKeyConstraint(['work_order_id'], ['work_order.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('qr_id'),
        sa.UniqueConstraint('serial_no'),
        sa.UniqueConstraint('work_order_id', 'ordinal', name='uq_production_unit_ordinal')
    )
    op.create_table('execution_task',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('unit_id', sa.Integer(), nullable=False),
        sa.Column('route_id', sa.Integer(), nullable=False),
        sa.Column('operation_key', sa.Uuid(), nullable=False),
        sa.Column('sequence', sa.Integer(), nullable=False),
        sa.Column('role_code', sa.String(length=40), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('assigned_user_id', sa.Integer(), nullable=True),
        sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("status IN ('pending','in_progress','completed') AND sequence > 0", name='ck_task_state'),
        sa.ForeignKeyConstraint(['assigned_user_id'], ['sys_user.id'], ),
        sa.ForeignKeyConstraint(['role_code'], ['sys_role.code'], ),
        sa.ForeignKeyConstraint(['route_id', 'operation_key'], ['process_operation.route_id', 'process_operation.key'], name='fk_task_source_operation'),
        sa.ForeignKeyConstraint(['unit_id'], ['production_unit.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('unit_id', 'id', name='uq_task_unit_id'),
        sa.UniqueConstraint('unit_id', 'operation_key', name='uq_task_operation')
    )
    op.create_index(op.f('ix_execution_task_assigned_user_id'), 'execution_task', ['assigned_user_id'], unique=False)
    op.create_table('unit_material_requirement',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('unit_id', sa.Integer(), nullable=False),
        sa.Column('bom_item_id', sa.Integer(), nullable=False),
        sa.Column('position_key', sa.Text(), nullable=False),
        sa.Column('base_quantity', sa.Numeric(), nullable=False),
        sa.Column('effective_quantity', sa.Numeric(), nullable=False),
        sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("base_quantity > 0 AND effective_quantity >= 0 AND effective_quantity < 'Infinity'::numeric", name='ck_unit_requirement_quantity'),
        sa.ForeignKeyConstraint(['bom_item_id'], ['bom_item.id'], ),
        sa.ForeignKeyConstraint(['unit_id'], ['production_unit.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('unit_id', 'bom_item_id', name='uq_unit_requirement_node'),
        sa.UniqueConstraint('unit_id', 'id', name='uq_unit_requirement_scope'),
        sa.UniqueConstraint('unit_id', 'position_key', name='uq_unit_requirement_position')
    )
    op.create_table('execution_dependency',
        sa.Column('unit_id', sa.Integer(), nullable=False),
        sa.Column('task_id', sa.Integer(), nullable=False),
        sa.Column('predecessor_id', sa.Integer(), nullable=False),
        sa.CheckConstraint('task_id <> predecessor_id', name='ck_execution_no_self_dependency'),
        sa.ForeignKeyConstraint(['unit_id', 'predecessor_id'], ['execution_task.unit_id', 'execution_task.id'], name='fk_execution_dependency_pred'),
        sa.ForeignKeyConstraint(['unit_id', 'task_id'], ['execution_task.unit_id', 'execution_task.id'], name='fk_execution_dependency_task'),
        sa.PrimaryKeyConstraint('unit_id', 'task_id', 'predecessor_id')
    )
    op.create_table('execution_material',
        sa.Column('unit_id', sa.Integer(), nullable=False),
        sa.Column('task_id', sa.Integer(), nullable=False),
        sa.Column('requirement_id', sa.Integer(), nullable=False),
        sa.Column('purpose', sa.String(length=16), nullable=False),
        sa.Column('quantity', sa.Numeric(), nullable=True),
        sa.Column('critical', sa.Boolean(), nullable=False),
        sa.CheckConstraint("(purpose = 'install' AND quantity IS NOT NULL AND quantity > 0) OR (purpose IN ('reference','inspect') AND quantity IS NULL)", name='ck_execution_material_purpose'),
        sa.ForeignKeyConstraint(['unit_id', 'requirement_id'], ['unit_material_requirement.unit_id', 'unit_material_requirement.id'], name='fk_execution_material_requirement'),
        sa.ForeignKeyConstraint(['unit_id', 'task_id'], ['execution_task.unit_id', 'execution_task.id'], name='fk_execution_material_task'),
        sa.PrimaryKeyConstraint('unit_id', 'task_id', 'requirement_id')
    )
    op.create_index('ix_execution_material_requirement', 'execution_material', ['unit_id', 'requirement_id'], unique=False)
    op.create_table('unit_config_change',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('unit_id', sa.Integer(), nullable=False),
        sa.Column('requirement_id', sa.Integer(), nullable=False),
        sa.Column('before_quantity', sa.Numeric(), nullable=False),
        sa.Column('requested_quantity', sa.Numeric(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('requested_by', sa.Integer(), nullable=False),
        sa.Column('requested_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('reviewed_by', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('review_note', sa.Text(), nullable=True),
        sa.CheckConstraint("(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL AND review_note IS NULL) OR (status IN ('approved','rejected') AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND review_note IS NOT NULL)", name='ck_unit_change_state'),
        sa.CheckConstraint("requested_quantity >= 0 AND requested_quantity < 'Infinity'::numeric AND before_quantity >= 0 AND requested_quantity <> before_quantity", name='ck_unit_change_quantity'),
        sa.ForeignKeyConstraint(['requested_by'], ['sys_user.id'], ),
        sa.ForeignKeyConstraint(['reviewed_by'], ['sys_user.id'], ),
        sa.ForeignKeyConstraint(['unit_id', 'requirement_id'], ['unit_material_requirement.unit_id', 'unit_material_requirement.id'], name='fk_unit_change_requirement'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_unit_pending_change', 'unit_config_change', ['unit_id', 'requirement_id'], unique=True, postgresql_where=sa.text("status = 'pending'"))

    op.execute("""
        INSERT INTO sys_permission (code)
        VALUES ('production.manage'), ('production.approve'), ('production.mobile.read')
    """)
    op.execute("""
        INSERT INTO sys_role_permission (role_code, permission_code)
        VALUES ('administrator', 'production.manage'), ('administrator', 'production.approve'),
               ('administrator', 'production.mobile.read'), ('assembler', 'production.mobile.read'),
               ('inspector', 'production.mobile.read')
    """)
    op.execute("""
        CREATE FUNCTION protect_work_order() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'work order history cannot be deleted';
            ELSIF TG_OP = 'INSERT' THEN
                IF NEW.status <> 'draft' THEN RAISE EXCEPTION 'work order must start as a draft'; END IF;
            ELSE
                IF NEW.code IS DISTINCT FROM OLD.code OR OLD.status = 'closed' OR NOT (
                    (OLD.status = 'draft' AND NEW.status IN ('draft','issued')) OR
                    (OLD.status = 'issued' AND NEW.status IN ('paused','closed')) OR
                    (OLD.status = 'paused' AND NEW.status IN ('issued','closed'))
                ) THEN
                    RAISE EXCEPTION 'invalid work order transition';
                END IF;
                IF OLD.status <> 'draft' AND
                    ROW(OLD.name, OLD.note, OLD.product_model_id, OLD.bom_version_id, OLD.route_id, OLD.planned_count,
                        OLD.issued_by, OLD.issued_at)
                    IS DISTINCT FROM ROW(NEW.name, NEW.note, NEW.product_model_id, NEW.bom_version_id, NEW.route_id,
                        NEW.planned_count, NEW.issued_by, NEW.issued_at)
                THEN
                    RAISE EXCEPTION 'issued work order source is immutable';
                END IF;
            END IF;
            IF NOT EXISTS (
                SELECT FROM process_route r JOIN bom_version b ON b.id = r.bom_version_id
                WHERE r.id = NEW.route_id AND r.bom_version_id = NEW.bom_version_id
                AND r.product_model_id = NEW.product_model_id AND b.product_model_id = NEW.product_model_id
                AND r.status = 'published' AND b.status = 'published'
            ) THEN RAISE EXCEPTION 'work order requires matching published sources'; END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER work_order_transition BEFORE INSERT OR UPDATE OR DELETE ON work_order
        FOR EACH ROW EXECUTE FUNCTION protect_work_order()
    """)
    op.execute("""
        CREATE FUNCTION protect_production_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP IN ('DELETE','TRUNCATE') THEN
                RAISE EXCEPTION 'production history cannot be deleted';
            END IF;
            IF TG_TABLE_NAME = 'execution_task' THEN
                IF (to_jsonb(OLD) - ARRAY['status','assigned_user_id'])
                   = (to_jsonb(NEW) - ARRAY['status','assigned_user_id']) THEN RETURN NEW; END IF;
            ELSIF TG_TABLE_NAME = 'production_unit' THEN
                IF (to_jsonb(OLD) - ARRAY['assembly_status','experiment_status','release_status'])
                   = (to_jsonb(NEW) - ARRAY['assembly_status','experiment_status','release_status']) THEN
                    RETURN NEW;
                END IF;
            ELSIF TG_TABLE_NAME = 'unit_material_requirement' THEN
                IF (to_jsonb(OLD) - 'effective_quantity') = (to_jsonb(NEW) - 'effective_quantity')
                   AND EXISTS (
                       SELECT FROM production_unit u JOIN work_order w ON w.id = u.work_order_id
                       WHERE u.id = NEW.unit_id AND w.status = 'paused'
                   )
                   AND NEW.effective_quantity >= COALESCE((
                       SELECT SUM(quantity) FROM execution_material
                       WHERE unit_id = NEW.unit_id AND requirement_id = NEW.id AND purpose = 'install'
                   ), 0)
                THEN RETURN NEW; END IF;
            ELSIF TG_TABLE_NAME = 'unit_config_change' THEN
                IF OLD.status = 'pending' AND NEW.status IN ('approved','rejected') AND
                   (to_jsonb(OLD) - ARRAY['status','reviewed_by','reviewed_at','review_note'])
                   = (to_jsonb(NEW) - ARRAY['status','reviewed_by','reviewed_at','review_note'])
                THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'production snapshot is immutable';
        END;
        $$
    """)
    snapshots = ("production_unit", "execution_task", "unit_material_requirement",
                 "execution_dependency", "execution_material", "unit_config_change")
    for table in snapshots:
        op.execute(f"""
            CREATE TRIGGER immutable_production_history BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION protect_production_history()
        """)
    for table in ("work_order", *snapshots):
        op.execute(f"""
            CREATE TRIGGER prohibit_production_truncate BEFORE TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION protect_production_history()
        """)


def downgrade() -> None:
    op.execute("DELETE FROM sys_role_permission WHERE permission_code LIKE 'production.%'")
    op.execute("DELETE FROM sys_permission WHERE code LIKE 'production.%'")
    op.drop_index('uq_unit_pending_change', table_name='unit_config_change', postgresql_where=sa.text("status = 'pending'"))
    op.drop_table('unit_config_change')
    op.drop_index('ix_execution_material_requirement', table_name='execution_material')
    op.drop_table('execution_material')
    op.drop_table('execution_dependency')
    op.drop_table('unit_material_requirement')
    op.drop_index(op.f('ix_execution_task_assigned_user_id'), table_name='execution_task')
    op.drop_table('execution_task')
    op.drop_table('production_unit')
    op.drop_index(op.f('ix_work_order_product_model_id'), table_name='work_order')
    op.drop_table('work_order')
    op.execute("DROP FUNCTION protect_production_history()")
    op.execute("DROP FUNCTION protect_work_order()")
