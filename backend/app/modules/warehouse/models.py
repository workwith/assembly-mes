from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, func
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
        UniqueConstraint("name", "specification", "rack", "level", "slot", name="uq_spare_stock_location"),
        Index("ix_spare_stock_category_id", "category_id"),
        Index("ix_spare_stock_rack", "rack"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("spare_category.id"))
    name: Mapped[str] = mapped_column(String(160))
    specification: Mapped[str] = mapped_column(String(240))
    rack: Mapped[str] = mapped_column(String(60))
    level: Mapped[str] = mapped_column(String(30))
    slot: Mapped[str] = mapped_column(String(30))
    quantity: Mapped[int]
    revision: Mapped[int]
    object_key: Mapped[str | None] = mapped_column(String(180), unique=True)
    content_type: Mapped[str | None] = mapped_column(String(60))
    size: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
