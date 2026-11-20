"""BOM versions, material positions, attachments and permissions"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0002_bom'
down_revision = '0001_identity_audit'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('material',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('identity_key', sa.String(length=64), nullable=False),
        sa.Column('code', sa.Text(), nullable=True),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('specification', sa.Text(), nullable=True),
        sa.Column('unit', sa.String(length=40), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('identity_key')
    )
    op.create_table('product_model',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(length=200), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code')
    )
    op.create_table('bom_version',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('product_model_id', sa.Integer(), nullable=False),
        sa.Column('version_code', sa.String(length=200), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('source_filename', sa.Text(), nullable=False),
        sa.Column('mapping', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('report', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('published_by', sa.Integer(), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(status = 'draft' AND published_at IS NULL AND published_by IS NULL) OR (status = 'published' AND published_at IS NOT NULL AND published_by IS NOT NULL)", name='ck_bom_version_status'),
        sa.ForeignKeyConstraint(['created_by'], ['sys_user.id'], ),
        sa.ForeignKeyConstraint(['product_model_id'], ['product_model.id'], ),
        sa.ForeignKeyConstraint(['published_by'], ['sys_user.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('product_model_id', 'version_code', name='uq_bom_model_version')
    )
    op.create_table('attachment',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('version_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('filename', sa.Text(), nullable=False),
        sa.Column('content_type', sa.String(length=120), nullable=False),
        sa.Column('object_key', sa.String(length=160), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('size', sa.BigInteger(), nullable=False),
        sa.Column('uploaded_by', sa.Integer(), nullable=False),
        sa.CheckConstraint("kind IN ('source', 'image', 'instruction', 'drawing', 'other') AND size > 0", name='ck_attachment_kind_size'),
        sa.ForeignKeyConstraint(['uploaded_by'], ['sys_user.id'], ),
        sa.ForeignKeyConstraint(['version_id'], ['bom_version.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('object_key'),
        sa.UniqueConstraint('version_id', 'id', name='uq_attachment_version_id')
    )
    op.create_index('uq_bom_source_attachment', 'attachment', ['version_id'], unique=True, postgresql_where=sa.text("kind = 'source'"))
    op.create_table('bom_item',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('version_id', sa.Integer(), nullable=False),
        sa.Column('parent_id', sa.Integer(), nullable=True),
        sa.Column('material_id', sa.Integer(), nullable=False),
        sa.Column('source_row', sa.Integer(), nullable=False),
        sa.Column('source_cells', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('position_key', sa.Text(), nullable=False),
        sa.Column('level', sa.Integer(), nullable=False),
        sa.Column('code', sa.Text(), nullable=True),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('specification', sa.Text(), nullable=True),
        sa.Column('unit', sa.String(length=40), nullable=False),
        sa.Column('quantity', sa.Numeric(), nullable=False),
        sa.Column('cumulative_quantity', sa.Numeric(), nullable=False),
        sa.Column('unit_quantity', sa.Numeric(), nullable=False),
        sa.Column('source_total', sa.Numeric(), nullable=True),
        sa.Column('instruction', sa.Text(), nullable=True),
        sa.CheckConstraint('level BETWEEN 0 AND 63 AND (level = 0) = (parent_id IS NULL) AND (parent_id IS NULL OR parent_id <> id)', name='ck_bom_item_level'),
        sa.CheckConstraint('quantity > 0 AND cumulative_quantity > 0 AND unit_quantity > 0 AND (source_total IS NULL OR source_total > 0)', name='ck_bom_item_quantity'),
        sa.ForeignKeyConstraint(['material_id'], ['material.id'], ),
        sa.ForeignKeyConstraint(['version_id', 'parent_id'], ['bom_item.version_id', 'bom_item.id'], name='fk_bom_item_parent', initially='DEFERRED', deferrable=True),
        sa.ForeignKeyConstraint(['version_id'], ['bom_version.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('version_id', 'id', name='uq_bom_item_version_id'),
        sa.UniqueConstraint('version_id', 'position_key', name='uq_bom_item_position'),
        sa.UniqueConstraint('version_id', 'source_row', name='uq_bom_item_source_row')
    )
    op.create_index(op.f('ix_bom_item_material_id'), 'bom_item', ['material_id'], unique=False)
    op.create_index('ix_bom_item_parent', 'bom_item', ['version_id', 'parent_id'], unique=False)
    op.create_table('bom_item_media',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('version_id', sa.Integer(), nullable=False),
        sa.Column('item_id', sa.Integer(), nullable=False),
        sa.Column('attachment_id', sa.Integer(), nullable=False),
        sa.Column('source_cell', sa.String(length=12), nullable=True),
        sa.Column('ordinal', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['version_id', 'attachment_id'], ['attachment.version_id', 'attachment.id'], name='fk_bom_media_attachment', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['version_id', 'item_id'], ['bom_item.version_id', 'bom_item.id'], name='fk_bom_media_item', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['version_id'], ['bom_version.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('item_id', 'ordinal', name='uq_bom_media_ordinal')
    )
    op.create_index(op.f('ix_bom_item_media_attachment_id'), 'bom_item_media', ['attachment_id'], unique=False)
    op.alter_column("sys_user", "username", existing_type=sa.VARCHAR(length=64),
                    type_=sa.Text(), existing_nullable=False)
    op.drop_constraint("sys_user_username_key", "sys_user", type_="unique")
    op.add_column("sys_user", sa.Column("username_digest", sa.LargeBinary(length=32),
                  sa.Computed("sha256(username::bytea)", persisted=True), nullable=False))
    op.create_unique_constraint("sys_user_username_digest_key", "sys_user", ["username_digest"])
    op.execute("INSERT INTO sys_permission (code) VALUES ('bom.read'), ('bom.manage')")
    op.execute("""
        INSERT INTO sys_role_permission (role_code, permission_code)
        VALUES ('administrator', 'bom.read'), ('administrator', 'bom.manage'),
               ('assembler', 'bom.read'), ('inspector', 'bom.read')
    """)
    op.execute("""
        CREATE FUNCTION reject_published_bom() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status = 'published' THEN
                RAISE EXCEPTION 'published BOM is immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER immutable_bom_version BEFORE UPDATE OR DELETE ON bom_version
        FOR EACH ROW EXECUTE FUNCTION reject_published_bom()
    """)
    op.execute("""
        CREATE FUNCTION protect_bom_content() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_status text;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT status INTO current_status FROM bom_version WHERE id = OLD.version_id FOR SHARE;
                IF current_status = 'published' THEN
                    RAISE EXCEPTION 'published BOM is immutable';
                END IF;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT status INTO current_status FROM bom_version WHERE id = NEW.version_id FOR SHARE;
                IF current_status = 'published' THEN
                    RAISE EXCEPTION 'published BOM is immutable';
                END IF;
                RETURN NEW;
            END IF;
            RETURN OLD;
        END;
        $$
    """)
    for table in ("attachment", "bom_item", "bom_item_media"):
        op.execute(f"""
            CREATE TRIGGER immutable_bom_content BEFORE INSERT OR UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION protect_bom_content()
        """)


def downgrade() -> None:
    op.execute("DELETE FROM sys_role_permission WHERE permission_code IN ('bom.read', 'bom.manage')")
    op.execute("DELETE FROM sys_permission WHERE code IN ('bom.read', 'bom.manage')")
    op.drop_constraint("sys_user_username_digest_key", "sys_user", type_="unique")
    op.drop_column("sys_user", "username_digest")
    op.alter_column("sys_user", "username", existing_type=sa.Text(),
                    type_=sa.VARCHAR(length=64), existing_nullable=False)
    op.create_unique_constraint("sys_user_username_key", "sys_user", ["username"])
    op.drop_index(op.f('ix_bom_item_media_attachment_id'), table_name='bom_item_media')
    op.drop_table('bom_item_media')
    op.drop_index('ix_bom_item_parent', table_name='bom_item')
    op.drop_index(op.f('ix_bom_item_material_id'), table_name='bom_item')
    op.drop_table('bom_item')
    op.drop_index('uq_bom_source_attachment', table_name='attachment', postgresql_where=sa.text("kind = 'source'"))
    op.drop_table('attachment')
    op.drop_table('bom_version')
    op.drop_table('product_model')
    op.drop_table('material')
    op.execute("DROP FUNCTION protect_bom_content()")
    op.execute("DROP FUNCTION reject_published_bom()")
