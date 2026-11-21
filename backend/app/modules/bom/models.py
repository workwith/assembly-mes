from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Numeric, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ProductModel(Base):
    __tablename__ = "product_model"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class Material(Base):
    __tablename__ = "material"

    id: Mapped[int] = mapped_column(primary_key=True)
    identity_key: Mapped[str] = mapped_column(String(64), unique=True)
    code: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    specification: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(40))


class BomVersion(Base):
    __tablename__ = "bom_version"
    __table_args__ = (
        UniqueConstraint("product_model_id", "version_code", name="uq_bom_model_version"),
        CheckConstraint("(status = 'draft' AND published_at IS NULL AND published_by IS NULL) OR "
                        "(status = 'published' AND published_at IS NOT NULL AND published_by IS NOT NULL)",
                        name="ck_bom_version_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_model_id: Mapped[int] = mapped_column(ForeignKey("product_model.id"))
    version_code: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16))
    source_filename: Mapped[str] = mapped_column(Text)
    mapping: Mapped[dict] = mapped_column(JSONB)
    report: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    published_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BomItem(Base):
    __tablename__ = "bom_item"
    __table_args__ = (
        UniqueConstraint("version_id", "id", name="uq_bom_item_version_id"),
        UniqueConstraint("version_id", "position_key", name="uq_bom_item_position"),
        UniqueConstraint("version_id", "source_row", name="uq_bom_item_source_row"),
        ForeignKeyConstraint(("version_id", "parent_id"), ("bom_item.version_id", "bom_item.id"),
                             deferrable=True, initially="DEFERRED", name="fk_bom_item_parent"),
        CheckConstraint("level BETWEEN 0 AND 63 AND (level = 0) = (parent_id IS NULL) "
                        "AND (parent_id IS NULL OR parent_id <> id)", name="ck_bom_item_level"),
        CheckConstraint("quantity > 0 AND cumulative_quantity > 0 AND unit_quantity > 0 "
                        "AND (source_total IS NULL OR source_total > 0)", name="ck_bom_item_quantity"),
        Index("ix_bom_item_parent", "version_id", "parent_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("bom_version.id", ondelete="CASCADE"))
    parent_id: Mapped[int | None]
    material_id: Mapped[int] = mapped_column(ForeignKey("material.id"), index=True)
    source_row: Mapped[int]
    source_cells: Mapped[dict] = mapped_column(JSONB)
    position_key: Mapped[str] = mapped_column(Text)
    level: Mapped[int]
    code: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    specification: Mapped[str | None] = mapped_column(Text)
    material_grade: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    cumulative_quantity: Mapped[Decimal] = mapped_column(Numeric)
    unit_quantity: Mapped[Decimal] = mapped_column(Numeric)
    source_total: Mapped[Decimal | None] = mapped_column(Numeric)
    instruction: Mapped[str | None] = mapped_column(Text)


class Attachment(Base):
    __tablename__ = "attachment"
    __table_args__ = (
        UniqueConstraint("version_id", "id", name="uq_attachment_version_id"),
        Index("uq_bom_source_attachment", "version_id", unique=True,
              postgresql_where=text("kind = 'source'")),
        CheckConstraint("kind IN ('source', 'image', 'instruction', 'drawing', 'other') AND size > 0",
                        name="ck_attachment_kind_size"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("bom_version.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String(120))
    object_key: Mapped[str] = mapped_column(String(160), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(BigInteger)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))


class BomItemMedia(Base):
    __tablename__ = "bom_item_media"
    __table_args__ = (
        ForeignKeyConstraint(("version_id", "item_id"), ("bom_item.version_id", "bom_item.id"),
                             ondelete="CASCADE", name="fk_bom_media_item"),
        ForeignKeyConstraint(("version_id", "attachment_id"), ("attachment.version_id", "attachment.id"),
                             ondelete="CASCADE", name="fk_bom_media_attachment"),
        UniqueConstraint("item_id", "ordinal", name="uq_bom_media_ordinal"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("bom_version.id", ondelete="CASCADE"))
    item_id: Mapped[int]
    attachment_id: Mapped[int] = mapped_column(index=True)
    source_cell: Mapped[str | None] = mapped_column(String(12))
    ordinal: Mapped[int]
