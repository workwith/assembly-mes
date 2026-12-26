"""Stock catalog, signed movements and preserved opening balances."""
from alembic import op

revision = "0017_inventory"
down_revision = "0016_picking"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE stock_catalog (
            id serial PRIMARY KEY, material_id integer UNIQUE REFERENCES material(id),
            code varchar(80) NOT NULL UNIQUE, name varchar(160) NOT NULL,
            drawing varchar(200) NOT NULL, specification varchar(240) NOT NULL,
            grade varchar(100) NOT NULL, unit varchar(30) NOT NULL, sourcing varchar(30) NOT NULL,
            category_id integer REFERENCES spare_category(id), note varchar(500) NOT NULL
        );
        ALTER TABLE spare_stock ALTER COLUMN quantity TYPE numeric(18,6),
            ADD COLUMN catalog_id integer REFERENCES stock_catalog(id),
            ADD CONSTRAINT uq_catalog_location UNIQUE(catalog_id,rack,level,slot);
        DROP INDEX uq_spare_stock_location;
        CREATE UNIQUE INDEX uq_spare_stock_location ON spare_stock(name,specification,rack,level,slot)
            WHERE name <> '' AND catalog_id IS NULL;
        CREATE TABLE stock_document (
            id serial PRIMARY KEY, kind varchar(12) NOT NULL, reason varchar(80) NOT NULL,
            reference varchar(120) NOT NULL, note varchar(500) NOT NULL,
            operator_id integer REFERENCES sys_user(id), operator_name varchar(80) NOT NULL,
            request_key varchar(36), fingerprint varchar(64), created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_stock_request UNIQUE(operator_id,request_key),
            CONSTRAINT ck_document_kind CHECK(kind IN ('in','out','opening','adjust'))
        );
        CREATE TABLE stock_line (
            document_id integer REFERENCES stock_document(id), stock_id integer REFERENCES spare_stock(id),
            delta numeric(18,6) NOT NULL, balance numeric(18,6) NOT NULL,
            code varchar(80) NOT NULL, name varchar(160) NOT NULL, specification varchar(240) NOT NULL,
            location varchar(180) NOT NULL, unit varchar(30) NOT NULL, PRIMARY KEY(document_id,stock_id),
            CONSTRAINT ck_line_balance CHECK(balance >= 0 AND balance - delta >= 0 AND delta <> 0)
        );
        CREATE INDEX ix_stock_line_stock_id ON stock_line(stock_id);
        WITH opening AS (
            INSERT INTO stock_document(kind,reason,reference,note,operator_name)
            SELECT 'opening','历史余额结转','','迁移时点库存','系统'
            WHERE EXISTS (SELECT FROM spare_stock WHERE quantity > 0) RETURNING id
        )
        INSERT INTO stock_line SELECT opening.id,s.id,s.quantity,s.quantity,'',s.name,s.specification,
            concat_ws(' / ',nullif(rack,'') || '架',nullif(level,'') || '层',nullif(slot,'') || '号'),'件'
            FROM spare_stock s CROSS JOIN opening WHERE quantity > 0;
        CREATE FUNCTION protect_stock_history() RETURNS trigger LANGUAGE plpgsql AS $$
          BEGIN RAISE EXCEPTION 'immutable stock history'; END; $$;
        CREATE TRIGGER immutable_document BEFORE UPDATE OR DELETE ON stock_document
            FOR EACH ROW EXECUTE FUNCTION protect_stock_history();
        CREATE TRIGGER immutable_line BEFORE UPDATE OR DELETE ON stock_line
            FOR EACH ROW EXECUTE FUNCTION protect_stock_history()
    """)


def downgrade() -> None:
    op.execute("""
        LOCK TABLE spare_stock,stock_catalog,stock_document IN ACCESS EXCLUSIVE MODE;
        DO $$ BEGIN
            IF EXISTS (SELECT FROM stock_catalog) OR EXISTS (SELECT FROM stock_document WHERE operator_id IS NOT NULL)
            THEN RAISE EXCEPTION 'Preserve inventory records'; END IF;
        END $$;
        DROP TABLE stock_line,stock_document;
        DROP FUNCTION protect_stock_history();
        ALTER TABLE spare_stock DROP COLUMN catalog_id, ALTER COLUMN quantity TYPE integer;
        CREATE UNIQUE INDEX uq_spare_stock_location ON spare_stock(name,specification,rack,level,slot) WHERE name <> '';
        DROP TABLE stock_catalog
    """)
