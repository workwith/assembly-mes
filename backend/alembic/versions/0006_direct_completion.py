"""Complete assembly directly and consolidate personnel roles."""

from alembic import op


revision = "0006_direct_completion"
down_revision = "0005_assembly"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO audit_log (action, target_type, target_id, detail)
        SELECT 'assembly.role_converted', 'user', user_id,
               jsonb_build_object('from', 'inspector', 'to', 'assembler')
        FROM sys_user_role WHERE role_code = 'inspector';

        INSERT INTO sys_user_role (user_id, role_code)
        SELECT user_id, 'assembler' FROM sys_user_role WHERE role_code = 'inspector'
        ON CONFLICT DO NOTHING;

        DELETE FROM sys_user_role WHERE role_code = 'inspector';

        UPDATE sys_role SET label = '装配员' WHERE code = 'assembler';

        INSERT INTO sys_role_permission (role_code, permission_code)
        VALUES ('administrator', 'assembly.execute');

        DROP TRIGGER assembly_task_transition ON execution_task;

        WITH legacy AS (
            SELECT t.id, t.unit_id,
                EXISTS (
                    SELECT FROM assembly_record r WHERE r.task_id = t.id AND r.kind = 'finish'
                ) AND (
                    SELECT count(*) FROM assembly_photo p
                    JOIN assembly_record r ON r.id = p.record_id WHERE r.task_id = t.id
                ) >= GREATEST(1, (t.snapshot ->> 'min_photos')::integer) AS has_evidence
            FROM execution_task t WHERE t.status = 'awaiting_inspection'
        ), changed AS (
            UPDATE execution_task t
            SET status = CASE WHEN legacy.has_evidence THEN 'completed' ELSE 'in_progress' END
            FROM legacy WHERE t.id = legacy.id
            RETURNING t.id, t.unit_id, t.status
        )
        INSERT INTO audit_log (action, target_type, target_id, detail)
        SELECT 'assembly.direct_completion_migrated', 'execution_task', id,
            jsonb_build_object('unit_id', unit_id, 'from', 'awaiting_inspection', 'to', status)
        FROM changed;

        UPDATE production_unit u
        SET assembly_status = CASE WHEN EXISTS (
            SELECT FROM execution_task t WHERE t.unit_id = u.id AND t.status <> 'completed'
        ) THEN 'in_progress' ELSE 'completed' END
        WHERE EXISTS (
            SELECT FROM audit_log a
            WHERE a.action = 'assembly.direct_completion_migrated'
              AND (a.detail ->> 'unit_id')::integer = u.id
        );

        CREATE TRIGGER assembly_task_transition BEFORE UPDATE OF status ON execution_task
            FOR EACH ROW EXECUTE FUNCTION enforce_assembly_task_transition();
    """)
    op.drop_constraint("ck_task_state", "execution_task", type_="check")
    op.create_check_constraint("ck_task_state", "execution_task",
        "status IN ('pending','in_progress','completed') AND sequence > 0")


def downgrade() -> None:
    # Keep completed tasks, surviving role memberships and audit entries intact.
    op.drop_constraint("ck_task_state", "execution_task", type_="check")
    op.create_check_constraint("ck_task_state", "execution_task",
        "status IN ('pending','in_progress','awaiting_inspection','completed') AND sequence > 0")
    op.execute("""
        UPDATE sys_role SET label = '装配工' WHERE code = 'assembler';
        DELETE FROM sys_role_permission
        WHERE role_code = 'administrator' AND permission_code = 'assembly.execute'
    """)
