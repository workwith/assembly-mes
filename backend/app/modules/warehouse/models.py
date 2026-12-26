from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class SpareCategory(Base):
    __tablename__ = "spare_category"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)


class SpareStock(Base):
    __tablename__ = "spare_stock"
    __table_args__ = (
        CheckConstraint("quantity >= 0 AND revision > 0", name="ck_spare_stock_values"),
        Index("uq_spare_stock_location", "name", "specification", "rack", "level", "slot",
              unique=True, postgresql_where=text("name <> '' AND catalog_id IS NULL")),
        Index("ix_spare_stock_category_id", "category_id"),
        UniqueConstraint("catalog_id", "rack", "level", "slot", name="uq_catalog_location"),
        Index("ix_spare_stock_rack", "rack"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("spare_category.id"))
    name: Mapped[str] = mapped_column(String(160))
    specification: Mapped[str] = mapped_column(String(240))
    rack: Mapped[str] = mapped_column(String(60))
    level: Mapped[str] = mapped_column(String(30))
    slot: Mapped[str] = mapped_column(String(30))
    catalog_id: Mapped[int | None] = mapped_column(ForeignKey("stock_catalog.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    revision: Mapped[int]
    object_key: Mapped[str | None] = mapped_column(String(180), unique=True)
    content_type: Mapped[str | None] = mapped_column(String(60))
    size: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Arrival(Base):
    __tablename__ = "warehouse_arrival"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_arrival_quantity"),
        UniqueConstraint("operator_id", "request_key", name="uq_arrival_request"),
        Index("ix_arrival_time", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    specification: Mapped[str] = mapped_column(String(240))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    unit: Mapped[str] = mapped_column(String(30))
    supplier: Mapped[str] = mapped_column(String(160))
    tracking_number: Mapped[str] = mapped_column(String(100))
    note: Mapped[str] = mapped_column(String(1000))
    operator_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    operator_name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    request_key: Mapped[str] = mapped_column(String(36))
    fingerprint: Mapped[str] = mapped_column(String(64))


class ArrivalPhoto(Base):
    __tablename__ = "warehouse_arrival_photo"

    id: Mapped[int] = mapped_column(primary_key=True)
    arrival_id: Mapped[int] = mapped_column(ForeignKey("warehouse_arrival.id"), index=True)
    object_key: Mapped[str] = mapped_column(String(180), unique=True)
    content_type: Mapped[str] = mapped_column(String(60))
    size: Mapped[int]


class PickRecord(Base):
    __tablename__ = "pick_record"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND quantity < 'Infinity'::numeric", name="ck_pick_quantity"),
        CheckConstraint("kind IN ('pick','short')", name="ck_pick_kind"),
        UniqueConstraint("actor_id", "request_key", name="uq_pick_request"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    requirement_id: Mapped[int] = mapped_column(ForeignKey("unit_material_requirement.id"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    actor_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    partner_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    request_key: Mapped[str] = mapped_column(String(36))
    fingerprint: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(String(500))
    object_key: Mapped[str | None] = mapped_column(String(160))
    content_type: Mapped[str | None] = mapped_column(String(30))
    size: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StockCatalog(Base):
    __tablename__ = "stock_catalog"

    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int | None] = mapped_column(ForeignKey("material.id"), unique=True)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    drawing: Mapped[str] = mapped_column(String(200))
    specification: Mapped[str] = mapped_column(String(240))
    grade: Mapped[str] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(30))
    sourcing: Mapped[str] = mapped_column(String(30))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("spare_category.id"))
    note: Mapped[str] = mapped_column(String(500))


class StockDocument(Base):
    __tablename__ = "stock_document"
    __table_args__ = (
        UniqueConstraint("operator_id", "request_key", name="uq_stock_request"),
        CheckConstraint("kind IN ('in','out','opening','adjust')", name="ck_document_kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(String(80))
    reference: Mapped[str] = mapped_column(String(120))
    note: Mapped[str] = mapped_column(String(500))
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    operator_name: Mapped[str] = mapped_column(String(80))
    request_key: Mapped[str | None] = mapped_column(String(36))
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StockLine(Base):
    __tablename__ = "stock_line"
    __table_args__ = (
        CheckConstraint("balance >= 0 AND balance - delta >= 0 AND delta <> 0", name="ck_line_balance"),
    )

    document_id: Mapped[int] = mapped_column(ForeignKey("stock_document.id"), primary_key=True)
    stock_id: Mapped[int] = mapped_column(ForeignKey("spare_stock.id"), primary_key=True, index=True)
    delta: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    balance: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    code: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(160))
    specification: Mapped[str] = mapped_column(String(240))
    location: Mapped[str] = mapped_column(String(180))
    unit: Mapped[str] = mapped_column(String(30))
