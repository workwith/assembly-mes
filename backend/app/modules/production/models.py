from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class WorkOrder(Base):
    __tablename__ = "work_order"
    __table_args__ = (
        ForeignKeyConstraint(("route_id", "bom_version_id"), ("process_route.id", "process_route.bom_version_id"),
                             name="fk_work_order_route_bom"),
        CheckConstraint("planned_count BETWEEN 1 AND 100 AND revision > 0", name="ck_work_order_plan"),
        CheckConstraint(
            "(status = 'draft' AND issued_at IS NULL AND issued_by IS NULL AND closed_at IS NULL "
            "AND closed_by IS NULL AND close_reason IS NULL) OR "
            "(status IN ('issued','paused') AND issued_at IS NOT NULL AND issued_by IS NOT NULL "
            "AND closed_at IS NULL AND closed_by IS NULL AND close_reason IS NULL) OR "
            "(status = 'closed' AND issued_at IS NOT NULL AND issued_by IS NOT NULL "
            "AND closed_at IS NOT NULL AND closed_by IS NOT NULL AND close_reason IS NOT NULL)",
            name="ck_work_order_state",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    note: Mapped[str] = mapped_column(Text)
    product_model_id: Mapped[int] = mapped_column(ForeignKey("product_model.id"), index=True)
    bom_version_id: Mapped[int] = mapped_column(ForeignKey("bom_version.id"))
    route_id: Mapped[int]
    planned_count: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int]
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    issued_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_reason: Mapped[str | None] = mapped_column(Text)


class WorkOrderRouteRevision(Base):
    __tablename__ = "work_order_route_revision"
    __table_args__ = (
        CheckConstraint("source_route_id <> target_route_id", name="ck_work_order_route_revision_distinct"),
        Index("ix_work_order_route_revision_order", "order_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("work_order.id"))
    source_route_id: Mapped[int] = mapped_column(ForeignKey("process_route.id"))
    target_route_id: Mapped[int] = mapped_column(ForeignKey("process_route.id"))
    actor_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    reason: Mapped[str] = mapped_column(Text)
    preview: Mapped[dict] = mapped_column(JSONB)
    transaction_id: Mapped[int] = mapped_column(BigInteger, server_default=text("txid_current()"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProductionUnit(Base):
    __tablename__ = "production_unit"
    __table_args__ = (
        UniqueConstraint("work_order_id", "ordinal", name="uq_production_unit_ordinal"),
        CheckConstraint("ordinal > 0", name="ck_production_unit_ordinal"),
        CheckConstraint("assembly_status IN ('not_started','in_progress','completed')", name="ck_unit_assembly_status"),
        CheckConstraint("experiment_status IN ('not_run','in_progress','passed','failed')", name="ck_unit_experiment_status"),
        CheckConstraint("release_status IN ('pending','released','blocked') AND "
                        "(release_status <> 'released' OR (assembly_status = 'completed' AND experiment_status = 'passed'))",
                        name="ck_unit_release_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    work_order_id: Mapped[int] = mapped_column(ForeignKey("work_order.id"))
    ordinal: Mapped[int]
    serial_no: Mapped[str] = mapped_column(String(85), unique=True)
    qr_id: Mapped[UUID] = mapped_column(unique=True)
    assembly_status: Mapped[str] = mapped_column(String(16))
    experiment_status: Mapped[str] = mapped_column(String(16))
    release_status: Mapped[str] = mapped_column(String(16))


class ExecutionTask(Base):
    __tablename__ = "execution_task"
    __table_args__ = (
        UniqueConstraint("unit_id", "id", name="uq_task_unit_id"),
        UniqueConstraint("unit_id", "operation_key", name="uq_task_operation"),
        ForeignKeyConstraint(("route_id", "operation_key"), ("process_operation.route_id", "process_operation.key"),
                             name="fk_task_source_operation"),
        CheckConstraint("status IN ('pending','in_progress','completed') AND sequence > 0", name="ck_task_state"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("production_unit.id"))
    route_id: Mapped[int]
    operation_key: Mapped[UUID]
    sequence: Mapped[int]
    role_code: Mapped[str] = mapped_column(ForeignKey("sys_role.code"))
    status: Mapped[str] = mapped_column(String(24))
    assigned_user_id: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"), index=True)
    snapshot: Mapped[dict] = mapped_column(JSONB)


class ExecutionDependency(Base):
    __tablename__ = "execution_dependency"
    __table_args__ = (
        ForeignKeyConstraint(("unit_id", "task_id"), ("execution_task.unit_id", "execution_task.id"), name="fk_execution_dependency_task"),
        ForeignKeyConstraint(("unit_id", "predecessor_id"), ("execution_task.unit_id", "execution_task.id"), name="fk_execution_dependency_pred"),
        CheckConstraint("task_id <> predecessor_id", name="ck_execution_no_self_dependency"),
    )

    unit_id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(primary_key=True)
    predecessor_id: Mapped[int] = mapped_column(primary_key=True)


class UnitMaterialRequirement(Base):
    __tablename__ = "unit_material_requirement"
    __table_args__ = (
        UniqueConstraint("unit_id", "id", name="uq_unit_requirement_scope"),
        UniqueConstraint("unit_id", "bom_item_id", name="uq_unit_requirement_node"),
        UniqueConstraint("unit_id", "position_key", name="uq_unit_requirement_position"),
        CheckConstraint("base_quantity > 0 AND effective_quantity >= 0 AND effective_quantity < 'Infinity'::numeric",
                        name="ck_unit_requirement_quantity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("production_unit.id"))
    bom_item_id: Mapped[int] = mapped_column(ForeignKey("bom_item.id"))
    position_key: Mapped[str] = mapped_column(Text)
    base_quantity: Mapped[Decimal] = mapped_column(Numeric)
    effective_quantity: Mapped[Decimal] = mapped_column(Numeric)
    snapshot: Mapped[dict] = mapped_column(JSONB)


class ExecutionMaterial(Base):
    __tablename__ = "execution_material"
    __table_args__ = (
        ForeignKeyConstraint(("unit_id", "task_id"), ("execution_task.unit_id", "execution_task.id"), name="fk_execution_material_task"),
        ForeignKeyConstraint(("unit_id", "requirement_id"), ("unit_material_requirement.unit_id", "unit_material_requirement.id"),
                             name="fk_execution_material_requirement"),
        CheckConstraint("(purpose = 'install' AND quantity IS NOT NULL AND quantity > 0) OR "
                        "(purpose IN ('reference','inspect') AND quantity IS NULL)", name="ck_execution_material_purpose"),
        CheckConstraint("NOT photo_required OR purpose = 'install'", name="ck_execution_material_photo"),
        Index("ix_execution_material_requirement", "unit_id", "requirement_id"),
    )

    unit_id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(primary_key=True)
    requirement_id: Mapped[int] = mapped_column(primary_key=True)
    purpose: Mapped[str] = mapped_column(String(16))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric)
    critical: Mapped[bool]
    photo_required: Mapped[bool] = mapped_column(server_default=text("false"))
    instruction: Mapped[str] = mapped_column(Text, server_default=text("''"))


class UnitConfigChange(Base):
    __tablename__ = "unit_config_change"
    __table_args__ = (
        ForeignKeyConstraint(("unit_id", "requirement_id"), ("unit_material_requirement.unit_id", "unit_material_requirement.id"),
                             name="fk_unit_change_requirement"),
        Index("uq_unit_pending_change", "unit_id", "requirement_id", unique=True,
              postgresql_where=text("status = 'pending'")),
        CheckConstraint("requested_quantity >= 0 AND requested_quantity < 'Infinity'::numeric "
                        "AND before_quantity >= 0 AND requested_quantity <> before_quantity", name="ck_unit_change_quantity"),
        CheckConstraint(
            "(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL AND review_note IS NULL) OR "
            "(status IN ('approved','rejected') AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND review_note IS NOT NULL)",
            name="ck_unit_change_state",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    unit_id: Mapped[int]
    requirement_id: Mapped[int]
    before_quantity: Mapped[Decimal] = mapped_column(Numeric)
    requested_quantity: Mapped[Decimal] = mapped_column(Numeric)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    requested_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)

class WorkOrderIssue(Base):
    __tablename__ = "work_order_issue"
    __table_args__ = (
        CheckConstraint("status IN ('pending','in_progress','resolved') AND revision > 0", name="ck_work_order_issue_state"),
        Index("ix_work_order_issue_schedule", "status", "due_on", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("work_order.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    due_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int]
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    updated_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
