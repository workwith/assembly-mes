from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Numeric, String, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ProcessRoute(Base):
    __tablename__ = "process_route"
    __table_args__ = (
        UniqueConstraint("product_model_id", "code", "version_code", name="uq_route_version"),
        UniqueConstraint("id", "bom_version_id", name="uq_route_bom"),
        CheckConstraint(
            "(status = 'draft' AND published_at IS NULL AND published_by IS NULL) OR "
            "(status = 'published' AND published_at IS NOT NULL AND published_by IS NOT NULL)",
            name="ck_route_status",
        ),
        CheckConstraint("revision > 0", name="ck_route_revision"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_model_id: Mapped[int] = mapped_column(ForeignKey("product_model.id"))
    bom_version_id: Mapped[int] = mapped_column(ForeignKey("bom_version.id"), index=True)
    code: Mapped[str] = mapped_column(String(80))
    version_code: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int]
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    published_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProcessOperation(Base):
    __tablename__ = "process_operation"
    __table_args__ = (
        UniqueConstraint("route_id", "code", name="uq_operation_code"),
        CheckConstraint("sequence > 0", name="ck_operation_sequence"),
        CheckConstraint(
            "(photo_required AND min_photos BETWEEN 1 AND 50) OR "
            "(NOT photo_required AND min_photos = 0)", name="ck_operation_photos",
        ),
    )

    route_id: Mapped[int] = mapped_column(ForeignKey("process_route.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    workstation: Mapped[str] = mapped_column(String(120))
    role_code: Mapped[str] = mapped_column(ForeignKey("sys_role.code"))
    instruction: Mapped[str] = mapped_column(Text)
    sequence: Mapped[int]
    quantity_confirmation: Mapped[bool]
    photo_required: Mapped[bool]
    min_photos: Mapped[int]
    inspection_required: Mapped[bool]


class OperationMaterial(Base):
    __tablename__ = "operation_material"
    __table_args__ = (
        ForeignKeyConstraint(("route_id", "operation_key"), ("process_operation.route_id", "process_operation.key"),
                             ondelete="CASCADE", name="fk_operation_material_operation"),
        ForeignKeyConstraint(("route_id", "bom_version_id"), ("process_route.id", "process_route.bom_version_id"),
                             name="fk_operation_material_route_bom"),
        ForeignKeyConstraint(("bom_version_id", "bom_item_id"), ("bom_item.version_id", "bom_item.id"),
                             name="fk_operation_material_bom_item"),
        CheckConstraint("(purpose = 'install' AND quantity IS NOT NULL AND quantity > 0 AND quantity < 'Infinity'::numeric) OR "
                        "(purpose IN ('reference', 'inspect') AND quantity IS NULL)", name="ck_operation_material_purpose"),
        CheckConstraint("NOT photo_required OR purpose = 'install'", name="ck_operation_material_photo"),
        Index("ix_operation_material_node", "bom_version_id", "bom_item_id"),
    )

    route_id: Mapped[int] = mapped_column(primary_key=True)
    operation_key: Mapped[UUID] = mapped_column(primary_key=True)
    bom_item_id: Mapped[int] = mapped_column(primary_key=True)
    bom_version_id: Mapped[int]
    purpose: Mapped[str] = mapped_column(String(16))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric)
    critical: Mapped[bool]
    photo_required: Mapped[bool] = mapped_column(server_default=text("false"))
    instruction: Mapped[str] = mapped_column(Text, server_default=text("''"))


class OperationDependency(Base):
    __tablename__ = "operation_dependency"
    __table_args__ = (
        ForeignKeyConstraint(("route_id", "operation_key"), ("process_operation.route_id", "process_operation.key"),
                             ondelete="CASCADE", name="fk_dependency_operation"),
        ForeignKeyConstraint(("route_id", "predecessor_key"), ("process_operation.route_id", "process_operation.key"),
                             ondelete="CASCADE", name="fk_dependency_predecessor"),
        CheckConstraint("operation_key <> predecessor_key", name="ck_operation_no_self_dependency"),
    )

    route_id: Mapped[int] = mapped_column(primary_key=True)
    operation_key: Mapped[UUID] = mapped_column(primary_key=True)
    predecessor_key: Mapped[UUID] = mapped_column(primary_key=True)


class RouteAsset(Base):
    __tablename__ = "route_asset"
    __table_args__ = (
        UniqueConstraint("route_id", "id", name="uq_route_asset_scope"),
        CheckConstraint("kind IN ('image', 'file') AND size > 0", name="ck_route_asset_kind_size"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    route_id: Mapped[int] = mapped_column(ForeignKey("process_route.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    object_key: Mapped[str] = mapped_column(String(160))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int]
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))


class OperationMedia(Base):
    __tablename__ = "operation_media"
    __table_args__ = (
        ForeignKeyConstraint(("route_id", "operation_key"), ("process_operation.route_id", "process_operation.key"),
                             ondelete="CASCADE", name="fk_operation_media_operation"),
        ForeignKeyConstraint(("route_id", "asset_id"), ("route_asset.route_id", "route_asset.id"),
                             name="fk_operation_media_route_asset"),
        CheckConstraint("(bom_media_id IS NULL) <> (asset_id IS NULL)", name="ck_operation_media_source"),
    )

    route_id: Mapped[int] = mapped_column(primary_key=True)
    operation_key: Mapped[UUID] = mapped_column(primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    bom_media_id: Mapped[int | None] = mapped_column(ForeignKey("bom_item_media.id"))
    asset_id: Mapped[int | None]
