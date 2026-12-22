"""Append-only material picking against issued device requirements."""
from alembic import op

revision = "0016_picking"
down_revision = "0015_warehouse_arrivals"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE pick_record (
            id SERIAL PRIMARY KEY,
            requirement_id INTEGER NOT NULL REFERENCES unit_material_requirement(id),
            kind VARCHAR(8) NOT NULL CONSTRAINT ck_pick_kind CHECK(kind IN ('pick','short')),
            quantity NUMERIC NOT NULL CONSTRAINT ck_pick_quantity CHECK(quantity > 0 AND quantity < 'Infinity'::numeric),
            actor_id INTEGER NOT NULL REFERENCES sys_user(id),
            partner_id INTEGER NOT NULL REFERENCES sys_user(id),
            request_key VARCHAR(36) NOT NULL, fingerprint VARCHAR(64) NOT NULL,
            note VARCHAR(500) NOT NULL, object_key VARCHAR(160), content_type VARCHAR(30), size INTEGER,
            created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
            CONSTRAINT uq_pick_request UNIQUE(actor_id, request_key)
        )
    """)
    op.create_index("ix_pick_record_requirement_id", "pick_record", ["requirement_id"])
    op.execute("""CREATE FUNCTION protect_pick() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'immutable pick record'; END; $$""")
    op.execute("CREATE TRIGGER immutable_pick BEFORE UPDATE OR DELETE ON pick_record FOR EACH ROW EXECUTE FUNCTION protect_pick()")


def downgrade() -> None:
    op.execute("LOCK TABLE pick_record IN ACCESS EXCLUSIVE MODE")
    op.execute("DO $$ BEGIN IF EXISTS (SELECT FROM pick_record) THEN RAISE EXCEPTION 'pick records exist'; END IF; END $$")
    op.drop_table("pick_record")
    op.execute("DROP FUNCTION protect_pick()")
