"""Process route versions, operations, dependencies and assets"""

from alembic import op
import sqlalchemy as sa


revision = '0003_routing'
down_revision = '0002_bom'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('process_route',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('product_model_id', sa.Integer(), nullable=False),
        sa.Column('bom_version_id', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(length=80), nullable=False),
        sa.Column('version_code', sa.String(length=80), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('published_by', sa.Integer(), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(status = 'draft' AND published_at IS NULL AND published_by IS NULL) OR (status = 'published' AND published_at IS NOT NULL AND published_by IS NOT NULL)", name='ck_route_status'),
        sa.CheckConstraint('revision > 0', name='ck_route_revision'),
        sa.ForeignKeyConstraint(['bom_version_id'], ['bom_version.id'], ),
        sa.ForeignKeyConstraint(['created_by'], ['sys_user.id'], ),
        sa.ForeignKeyConstraint(['product_model_id'], ['product_model.id'], ),
        sa.ForeignKeyConstraint(['published_by'], ['sys_user.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'bom_version_id', name='uq_route_bom'),
        sa.UniqueConstraint('product_model_id', 'code', 'version_code', name='uq_route_version')
    )
    op.create_index(op.f('ix_process_route_bom_version_id'), 'process_route', ['bom_version_id'], unique=False)
    op.create_table('process_operation',
        sa.Column('route_id', sa.Integer(), nullable=False),
        sa.Column('key', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=80), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('workstation', sa.String(length=120), nullable=False),
        sa.Column('role_code', sa.String(length=40), nullable=False),
        sa.Column('instruction', sa.Text(), nullable=False),
        sa.Column('sequence', sa.Integer(), nullable=False),
        sa.Column('quantity_confirmation', sa.Boolean(), nullable=False),
        sa.Column('photo_required', sa.Boolean(), nullable=False),
        sa.Column('min_photos', sa.Integer(), nullable=False),
        sa.Column('inspection_required', sa.Boolean(), nullable=False),
        sa.CheckConstraint('(photo_required AND min_photos BETWEEN 1 AND 50) OR (NOT photo_required AND min_photos = 0)', name='ck_operation_photos'),
        sa.CheckConstraint('sequence > 0', name='ck_operation_sequence'),
        sa.ForeignKeyConstraint(['role_code'], ['sys_role.code'], ),
        sa.ForeignKeyConstraint(['route_id'], ['process_route.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('route_id', 'key'),
        sa.UniqueConstraint('route_id', 'code', name='uq_operation_code')
    )
    op.create_table('route_asset',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('route_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('filename', sa.String(length=255), nullable=False),
        sa.Column('content_type', sa.String(length=120), nullable=False),
        sa.Column('object_key', sa.String(length=160), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('uploaded_by', sa.Integer(), nullable=False),
        sa.CheckConstraint("kind IN ('image', 'file') AND size > 0", name='ck_route_asset_kind_size'),
        sa.ForeignKeyConstraint(['route_id'], ['process_route.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['uploaded_by'], ['sys_user.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('route_id', 'id', name='uq_route_asset_scope')
    )
    op.create_table('operation_dependency',
        sa.Column('route_id', sa.Integer(), nullable=False),
        sa.Column('operation_key', sa.Uuid(), nullable=False),
        sa.Column('predecessor_key', sa.Uuid(), nullable=False),
        sa.CheckConstraint('operation_key <> predecessor_key', name='ck_operation_no_self_dependency'),
        sa.ForeignKeyConstraint(['route_id', 'operation_key'], ['process_operation.route_id', 'process_operation.key'], name='fk_dependency_operation', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['route_id', 'predecessor_key'], ['process_operation.route_id', 'process_operation.key'], name='fk_dependency_predecessor', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('route_id', 'operation_key', 'predecessor_key')
    )
    op.create_table('operation_material',
        sa.Column('route_id', sa.Integer(), nullable=False),
        sa.Column('operation_key', sa.Uuid(), nullable=False),
        sa.Column('bom_item_id', sa.Integer(), nullable=False),
        sa.Column('bom_version_id', sa.Integer(), nullable=False),
        sa.Column('purpose', sa.String(length=16), nullable=False),
        sa.Column('quantity', sa.Numeric(), nullable=True),
        sa.Column('critical', sa.Boolean(), nullable=False),
        sa.CheckConstraint("(purpose = 'install' AND quantity IS NOT NULL AND quantity > 0 AND quantity < 'Infinity'::numeric) OR (purpose IN ('reference', 'inspect') AND quantity IS NULL)", name='ck_operation_material_purpose'),
        sa.ForeignKeyConstraint(['bom_version_id', 'bom_item_id'], ['bom_item.version_id', 'bom_item.id'], name='fk_operation_material_bom_item'),
        sa.ForeignKeyConstraint(['route_id', 'bom_version_id'], ['process_route.id', 'process_route.bom_version_id'], name='fk_operation_material_route_bom'),
        sa.ForeignKeyConstraint(['route_id', 'operation_key'], ['process_operation.route_id', 'process_operation.key'], name='fk_operation_material_operation', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('route_id', 'operation_key', 'bom_item_id')
    )
    op.create_index('ix_operation_material_node', 'operation_material', ['bom_version_id', 'bom_item_id'], unique=False)
    op.create_table('operation_media',
        sa.Column('route_id', sa.Integer(), nullable=False),
        sa.Column('operation_key', sa.Uuid(), nullable=False),
        sa.Column('ordinal', sa.Integer(), nullable=False),
        sa.Column('bom_media_id', sa.Integer(), nullable=True),
        sa.Column('asset_id', sa.Integer(), nullable=True),
        sa.CheckConstraint('(bom_media_id IS NULL) <> (asset_id IS NULL)', name='ck_operation_media_source'),
        sa.ForeignKeyConstraint(['bom_media_id'], ['bom_item_media.id'], ),
        sa.ForeignKeyConstraint(['route_id', 'asset_id'], ['route_asset.route_id', 'route_asset.id'], name='fk_operation_media_route_asset'),
        sa.ForeignKeyConstraint(['route_id', 'operation_key'], ['process_operation.route_id', 'process_operation.key'], name='fk_operation_media_operation', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('route_id', 'operation_key', 'ordinal')
    )

    op.execute("INSERT INTO sys_permission (code) VALUES ('routing.read'), ('routing.manage')")
    op.execute("""
        INSERT INTO sys_role_permission (role_code, permission_code)
        VALUES ('administrator', 'routing.read'), ('administrator', 'routing.manage'),
               ('assembler', 'routing.read'), ('inspector', 'routing.read')
    """)
    op.execute("""
        CREATE FUNCTION protect_route_version() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                IF OLD.status = 'published' THEN
                    RAISE EXCEPTION 'published process route is immutable';
                END IF;
                IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
                IF ROW(OLD.id, OLD.product_model_id, OLD.bom_version_id, OLD.code, OLD.version_code)
                   IS DISTINCT FROM ROW(NEW.id, NEW.product_model_id, NEW.bom_version_id, NEW.code, NEW.version_code) THEN
                    RAISE EXCEPTION 'process route identity and BOM binding are immutable';
                END IF;
            ELSIF NEW.status <> 'draft' THEN
                RAISE EXCEPTION 'a process route must be created as a draft';
            END IF;
            IF NOT EXISTS (
                SELECT FROM bom_version
                WHERE id = NEW.bom_version_id AND product_model_id = NEW.product_model_id AND status = 'published'
            ) THEN
                RAISE EXCEPTION 'process route requires a published BOM for the same product';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER immutable_route_version BEFORE INSERT OR UPDATE OR DELETE ON process_route
        FOR EACH ROW EXECUTE FUNCTION protect_route_version()
    """)
    op.execute("""
        CREATE FUNCTION protect_route_content() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_status text;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT status INTO current_status FROM process_route WHERE id = OLD.route_id FOR SHARE;
                IF current_status = 'published' THEN RAISE EXCEPTION 'published process route is immutable'; END IF;
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            SELECT status INTO current_status FROM process_route WHERE id = NEW.route_id FOR SHARE;
            IF current_status = 'published' THEN RAISE EXCEPTION 'published process route is immutable'; END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE FUNCTION reject_route_truncate() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'process route data cannot be truncated'; END;
        $$
    """)
    family = ("process_operation", "operation_material", "operation_dependency", "route_asset", "operation_media")
    for table in family:
        op.execute(f"""
            CREATE TRIGGER immutable_route_content BEFORE INSERT OR UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION protect_route_content()
        """)
    for table in ("process_route", *family):
        op.execute(f"""
            CREATE TRIGGER prohibit_route_truncate BEFORE TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION reject_route_truncate()
        """)


def downgrade() -> None:
    op.execute("DELETE FROM sys_role_permission WHERE permission_code IN ('routing.read', 'routing.manage')")
    op.execute("DELETE FROM sys_permission WHERE code IN ('routing.read', 'routing.manage')")
    op.drop_table('operation_media')
    op.drop_index('ix_operation_material_node', table_name='operation_material')
    op.drop_table('operation_material')
    op.drop_table('operation_dependency')
    op.drop_table('route_asset')
    op.drop_table('process_operation')
    op.drop_index(op.f('ix_process_route_bom_version_id'), table_name='process_route')
    op.drop_table('process_route')
    op.execute("DROP FUNCTION reject_route_truncate()")
    op.execute("DROP FUNCTION protect_route_content()")
    op.execute("DROP FUNCTION protect_route_version()")
