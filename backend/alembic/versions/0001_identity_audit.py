"""Identity, RBAC, sessions and audit foundation."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_identity_audit"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("sys_team", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("name", sa.String(80), nullable=False, unique=True))
    roles = op.create_table("sys_role", sa.Column("code", sa.String(40), primary_key=True),
                            sa.Column("label", sa.String(80), nullable=False))
    permissions = op.create_table(
        "sys_permission", sa.Column("code", sa.String(60), primary_key=True),
    )
    grants = op.create_table(
        "sys_role_permission",
        sa.Column("role_code", sa.String(40), sa.ForeignKey("sys_role.code"), primary_key=True),
        sa.Column("permission_code", sa.String(60), sa.ForeignKey("sys_permission.code"), primary_key=True),
    )
    op.create_table(
        "sys_user",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(64), nullable=False, unique=True),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("must_change_password", sa.Boolean(), nullable=False),
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("sys_team.id")),
    )
    op.create_index("ix_sys_user_team_id", "sys_user", ["team_id"])
    op.create_table(
        "sys_user_role",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("sys_user.id"), primary_key=True),
        sa.Column("role_code", sa.String(40), sa.ForeignKey("sys_role.code"), primary_key=True),
    )
    op.create_table(
        "auth_session",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("sys_user.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_auth_session_expires_at", "auth_session", ["expires_at"])
    op.create_index("ix_auth_session_user_id", "auth_session", ["user_id"])
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("sys_user.id")),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_type", sa.String(40), nullable=False),
        sa.Column("target_id", sa.Integer()),
        sa.Column("detail", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_audit_target", "audit_log", ["target_type", "target_id", "id"])
    op.create_index("ix_audit_log_actor_id", "audit_log", ["actor_id"])
    op.execute("""
        CREATE FUNCTION reject_audit_rewrite() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'audit records are append-only'; END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
        FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_rewrite()
    """)
    op.bulk_insert(roles, [
        {"code": "administrator", "label": "管理员"},
        {"code": "assembler", "label": "装配工"},
        {"code": "inspector", "label": "质检员"},
    ])
    role_grants = {
        "administrator": ("personnel.manage", "audit.read"),
        "assembler": ("assembly.execute",),
        "inspector": ("inspection.perform",),
    }
    op.bulk_insert(permissions, [
        {"code": code} for codes in role_grants.values() for code in codes
    ])
    op.bulk_insert(grants, [
        {"role_code": role, "permission_code": code}
        for role, codes in role_grants.items() for code in codes
    ])


def downgrade() -> None:
    for table in (
        "audit_log", "auth_session", "sys_user_role", "sys_user",
        "sys_role_permission", "sys_permission", "sys_role", "sys_team",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION reject_audit_rewrite()")
