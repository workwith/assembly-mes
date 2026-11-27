from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AssemblyAllocation(Base):
    __tablename__ = "assembly_allocation"
    __table_args__ = (
        ForeignKeyConstraint(("unit_id", "task_id"), ("execution_task.unit_id", "execution_task.id"),
                             name="fk_assembly_allocation_task"),
        ForeignKeyConstraint(("unit_id", "requirement_id"), ("unit_material_requirement.unit_id", "unit_material_requirement.id"),
                             name="fk_assembly_allocation_requirement"),
        CheckConstraint("quantity > 0 AND quantity < 'Infinity'::numeric", name="ck_assembly_allocation_quantity"),
        Index("ix_assembly_allocation_requirement", "unit_id", "requirement_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int]
    task_id: Mapped[int]
    requirement_id: Mapped[int]
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    reason: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AssemblyRecord(Base):
    __tablename__ = "assembly_record"
    __table_args__ = (
        ForeignKeyConstraint(("unit_id", "task_id"), ("execution_task.unit_id", "execution_task.id"),
                             name="fk_assembly_record_task"),
        ForeignKeyConstraint(("unit_id", "requirement_id"), ("unit_material_requirement.unit_id", "unit_material_requirement.id"),
                             name="fk_assembly_record_requirement"),
        UniqueConstraint("task_id", "request_key", name="uq_assembly_record_key"),
        CheckConstraint(
            "(kind = 'install' AND quantity > 0 AND quantity < 'Infinity'::numeric AND quantity IS NOT NULL "
            "AND requirement_id IS NOT NULL AND position_key IS NOT NULL) OR "
            "(kind IN ('evidence','remove_photo','replace_photo') AND quantity IS NULL "
            "AND (requirement_id IS NULL) = (position_key IS NULL)) OR "
            "(kind IN ('finish','inspect') AND quantity IS NULL AND requirement_id IS NULL AND position_key IS NULL)",
            name="ck_assembly_record_kind",
        ),
        CheckConstraint("execution_round > 0", name="ck_assembly_record_round"),
        Index("ix_assembly_record_requirement", "unit_id", "requirement_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int]
    task_id: Mapped[int]
    requirement_id: Mapped[int | None]
    position_key: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    request_key: Mapped[UUID]
    fingerprint: Mapped[str] = mapped_column(String(64))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric)
    actor_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    execution_round: Mapped[int]
    result_status: Mapped[str] = mapped_column(String(24))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AssemblyPhoto(Base):
    kind = "image"
    __tablename__ = "assembly_photo"

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("assembly_record.id"), index=True)
    object_key: Mapped[str] = mapped_column(String(180), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(60))
    size: Mapped[int]


class AssemblyPhotoChange(Base):
    __tablename__ = "assembly_photo_change"

    photo_id: Mapped[int] = mapped_column(ForeignKey("assembly_photo.id"), primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("assembly_record.id"), unique=True)
