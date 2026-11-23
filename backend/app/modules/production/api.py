from datetime import UTC, datetime
from decimal import Decimal, localcontext
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.modules.assembly.models import AssemblyAllocation
from app.modules.audit.service import log_event
from app.modules.bom.schemas import MediaView
from app.modules.identity.models import User
from app.modules.identity.security import Db, can_view_assembly, fail, is_assembler, protect_write, require

from .models import (
    ExecutionMaterial, ExecutionTask, ProductionUnit, UnitConfigChange, UnitMaterialRequirement, WorkOrder, WorkOrderIssue,
)
from .schemas import (
    AdminDeviceDetail, ChangeView, ConfigProposal, ConfigReview, DeviceDetail, MyTask,
    OrderAction, OrderCreate, OrderUpdate, OrderView, RouteRevisionApply, RouteRevisionInput, RouteRevisionPreview, RequirementSnapshot, RequirementView, TaskView, UnitView,
)
from .route_revision import apply_revision, prepare_revision
from .service import device_detail, generate_units, my_tasks, order_views, unit_requirements, unit_tasks, unit_views, validate_sources

router = APIRouter(prefix="/production", tags=["生产工单"])
Manager = Annotated[User, Depends(require("production.manage"))]
Approver = Annotated[User, Depends(require("production.approve"))]
Worker = Annotated[User, Depends(require("production.mobile.read"))]
WRITE = [Depends(protect_write)]


def get_order(db: Db, order_id: int, *, edit: bool = False) -> WorkOrder:
    order = db.get(WorkOrder, order_id, with_for_update=True if edit else None)
    if order is None:
        fail(404, "ORDER_NOT_FOUND")
    return order


def get_unit(db: Db, unit_id: int, *, edit: bool = False):
    unit = db.get(ProductionUnit, unit_id)
    if unit is None:
        fail(404, "UNIT_NOT_FOUND")
    return get_order(db, unit.work_order_id, edit=edit), unit


def require_revision(order: WorkOrder, revision: int):
    if order.revision != revision:
        fail(409, "ORDER_STALE_REVISION")


def changed(db: Db, order: WorkOrder, actor: User, action: str, **details) -> OrderView:
    order.revision += 1
    log_event(db, actor.id, action, "work_order", order.id, status=order.status, **details)
    db.flush()
    result = order_views(db, [order])[0]
    db.commit()
    return result


@router.get("/orders", response_model=list[OrderView])
def list_orders(_: Manager, db: Db, after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)):
    orders = list(db.scalars(select(WorkOrder).where(WorkOrder.id > after).order_by(WorkOrder.id).limit(limit)))
    return order_views(db, orders)


@router.post("/orders", response_model=OrderView, dependencies=WRITE, status_code=201)
def create_order(body: OrderCreate, actor: Manager, db: Db):
    validate_sources(db, body)
    order = WorkOrder(**body.model_dump(), created_by=actor.id, status="draft", revision=1)
    db.add(order)
    try:
        db.flush()
    except IntegrityError:
        fail(409, "ORDER_CODE_EXISTS")
    log_event(db, actor.id, "production.order_created", "work_order", order.id, code=order.code)
    result = order_views(db, [order])[0]
    db.commit()
    return result


@router.get("/orders/{order_id}", response_model=OrderView)
def order_detail(order_id: int, _: Manager, db: Db):
    return order_views(db, [get_order(db, order_id)])[0]


@router.put("/orders/{order_id}", response_model=OrderView, dependencies=WRITE)
def update_order(order_id: int, body: OrderUpdate, actor: Manager, db: Db):
    order = get_order(db, order_id, edit=True)
    if order.status != "draft":
        fail(409, "ORDER_INVALID_STATE")
    require_revision(order, body.revision)
    validate_sources(db, body)
    for key, value in body.model_dump(exclude={"revision"}).items():
        setattr(order, key, value)
    return changed(db, order, actor, "production.order_updated")


@router.delete("/orders/{order_id}", status_code=204, dependencies=WRITE)
def delete_order(order_id: int, revision: Annotated[int, Query(gt=0)], actor: Manager, db: Db):
    order = get_order(db, order_id, edit=True)
    if order.status != "draft":
        fail(409, "ORDER_DELETE_DRAFT_ONLY")
    require_revision(order, revision)
    if db.scalar(select(WorkOrderIssue.id).where(WorkOrderIssue.order_id == order_id).limit(1)) is not None:
        fail(409, "ORDER_DELETE_HAS_ISSUES")
    log_event(db, actor.id, "production.draft_deleted", "work_order", order.id, code=order.code, name=order.name)
    db.delete(order)
    db.commit()


@router.post("/orders/{order_id}/issue", response_model=OrderView, dependencies=WRITE)
def issue_order(order_id: int, body: OrderAction, actor: Manager, db: Db):
    order = get_order(db, order_id, edit=True)
    if order.status != "draft":
        return order_views(db, [order])[0]
    require_revision(order, body.revision)
    generate_units(db, order)
    order.status = "issued"
    order.issued_at = datetime.now(UTC)
    order.issued_by = actor.id
    return changed(db, order, actor, "production.order_issued", generated_units=order.planned_count)


@router.post("/orders/{order_id}/pause", response_model=OrderView, dependencies=WRITE)
def pause_order(order_id: int, body: OrderAction, actor: Manager, db: Db):
    order = get_order(db, order_id, edit=True)
    require_revision(order, body.revision)
    if order.status != "issued":
        fail(409, "ORDER_INVALID_STATE")
    order.status = "paused"
    return changed(db, order, actor, "production.order_paused", reason=body.reason)


@router.post("/orders/{order_id}/resume", response_model=OrderView, dependencies=WRITE)
def resume_order(order_id: int, body: OrderAction, actor: Manager, db: Db):
    order = get_order(db, order_id, edit=True)
    require_revision(order, body.revision)
    if order.status != "paused":
        fail(409, "ORDER_INVALID_STATE")
    order.status = "issued"
    return changed(db, order, actor, "production.order_resumed", reason=body.reason)


@router.post("/orders/{order_id}/close", response_model=OrderView, dependencies=WRITE)
def close_order(order_id: int, body: OrderAction, actor: Manager, db: Db):
    order = get_order(db, order_id, edit=True)
    require_revision(order, body.revision)
    if order.status not in {"issued", "paused"}:
        fail(409, "ORDER_INVALID_STATE")
    if not body.reason:
        fail(422, "ORDER_CLOSE_REASON_REQUIRED")
    if db.scalar(select(UnitConfigChange.id).join(ProductionUnit, ProductionUnit.id == UnitConfigChange.unit_id)
                 .where(ProductionUnit.work_order_id == order.id, UnitConfigChange.status == "pending").limit(1)):
        fail(409, "ORDER_PENDING_CHANGES")
    order.status = "closed"
    order.closed_at = datetime.now(UTC)
    order.closed_by = actor.id
    order.close_reason = body.reason
    return changed(db, order, actor, "production.order_closed", reason=body.reason)


@router.post("/orders/{order_id}/route-revision/preview", response_model=RouteRevisionPreview, dependencies=WRITE)
def preview_order_route_revision(order_id: int, body: RouteRevisionInput, _: Approver, db: Db):
    return prepare_revision(db, get_order(db, order_id, edit=True), body.route_id)[-1]


@router.post("/orders/{order_id}/route-revision/apply", response_model=RouteRevisionPreview, dependencies=WRITE)
def apply_order_route_revision(order_id: int, body: RouteRevisionApply, actor: Approver, db: Db):
    return apply_revision(db, get_order(db, order_id, edit=True), body, actor)


@router.get("/orders/{order_id}/units", response_model=list[UnitView])
def order_units(order_id: int, _: Manager, db: Db):
    order = get_order(db, order_id)
    units = list(db.scalars(select(ProductionUnit).where(ProductionUnit.work_order_id == order.id)
                            .order_by(ProductionUnit.ordinal)))
    return unit_views(db, order, units)


@router.get("/units/{unit_id}", response_model=AdminDeviceDetail)
def admin_device(unit_id: int, _: Manager, db: Db):
    order, unit = get_unit(db, unit_id)
    return device_detail(db, order, unit, admin=True)


def requirement_for(db: Db, unit_id: int, requirement_id: int, *, edit: bool = False):
    item = db.get(UnitMaterialRequirement, requirement_id, with_for_update=True if edit else None)
    if item is None or item.unit_id != unit_id:
        fail(404, "REQUIREMENT_NOT_FOUND")
    return item


def validate_adjustment(db: Db, requirement: UnitMaterialRequirement, quantity: Decimal):
    if requirement.effective_quantity == quantity:
        fail(422, "CONFIG_QUANTITY_UNCHANGED")
    allocated = db.scalar(select(func.sum(ExecutionMaterial.quantity)).where(
        ExecutionMaterial.unit_id == requirement.unit_id, ExecutionMaterial.requirement_id == requirement.id,
        ExecutionMaterial.purpose == "install",
    )) or Decimal(0)
    configured = db.scalar(select(func.sum(AssemblyAllocation.quantity)).where(
        AssemblyAllocation.unit_id == requirement.unit_id, AssemblyAllocation.requirement_id == requirement.id,
    )) or Decimal(0)
    with localcontext() as context:
        context.prec = 1800
        if quantity < allocated or (configured and quantity < requirement.base_quantity + configured):
            fail(422, "CONFIG_BELOW_ALLOCATION")
        if quantity > max(requirement.base_quantity + configured, requirement.effective_quantity) and not db.scalar(
            select(ExecutionTask.id).where(ExecutionTask.unit_id == requirement.unit_id,
                ExecutionTask.status.in_(("pending", "in_progress"))).limit(1)
        ):
            fail(409, "ASSEMBLY_NO_OPEN_TASK")


@router.post("/units/{unit_id}/changes", response_model=ChangeView, dependencies=WRITE, status_code=201)
def propose_change(unit_id: int, body: ConfigProposal, actor: Manager, db: Db):
    order, _ = get_unit(db, unit_id, edit=True)
    if order.status not in {"issued", "paused"}:
        fail(409, "ORDER_INVALID_STATE")
    requirement = requirement_for(db, unit_id, body.requirement_id, edit=True)
    validate_adjustment(db, requirement, body.quantity)
    change = UnitConfigChange(unit_id=unit_id, requirement_id=requirement.id,
        before_quantity=requirement.effective_quantity, requested_quantity=body.quantity,
        reason=body.reason, status="pending", requested_by=actor.id)
    db.add(change)
    try:
        db.flush()
    except IntegrityError:
        fail(409, "CONFIG_PENDING_EXISTS")
    log_event(db, actor.id, "production.config_requested", "unit_config_change", change.id,
              unit_id=unit_id, position_key=requirement.position_key, requested=str(body.quantity))
    result = ChangeView.model_validate(change)
    db.commit()
    return result


@router.post("/units/{unit_id}/changes/{change_id}/review", response_model=ChangeView, dependencies=WRITE)
def review_change(unit_id: int, change_id: int, body: ConfigReview, actor: Approver, db: Db):
    order, _ = get_unit(db, unit_id, edit=True)
    change = db.get(UnitConfigChange, change_id, with_for_update=True)
    if change is None or change.unit_id != unit_id:
        fail(404, "CONFIG_CHANGE_NOT_FOUND")
    if change.status != "pending" or order.status not in {"issued", "paused"}:
        fail(409, "ORDER_INVALID_STATE")
    if body.decision == "approve":
        if order.status != "paused":
            fail(409, "CONFIG_REQUIRES_PAUSE")
        requirement = requirement_for(db, unit_id, change.requirement_id, edit=True)
        if requirement.effective_quantity != change.before_quantity:
            fail(409, "CONFIG_STALE_QUANTITY")
        validate_adjustment(db, requirement, change.requested_quantity)
        requirement.effective_quantity = change.requested_quantity
        change.status = "approved"
    else:
        change.status = "rejected"
    change.reviewed_by = actor.id
    change.reviewed_at = datetime.now(UTC)
    change.review_note = body.note
    log_event(db, actor.id, "production.config_reviewed", "unit_config_change", change.id,
              unit_id=unit_id, status=change.status, from_quantity=str(change.before_quantity),
              to_quantity=str(change.requested_quantity))
    result = ChangeView.model_validate(change)
    db.commit()
    return result


def mobile_unit(db: Db, actor: User, identifier: str):
    try:
        qr_id = UUID(identifier)
    except ValueError:
        qr_id = None
    query = select(ProductionUnit).where(
        (ProductionUnit.qr_id == qr_id) | (ProductionUnit.serial_no == identifier) if qr_id
        else ProductionUnit.serial_no == identifier
    )
    if not can_view_assembly(db, actor):
        fail(403, "FORBIDDEN")
    unit = db.scalar(query)
    if unit is None:
        fail(404, "UNIT_NOT_FOUND")
    return get_order(db, unit.work_order_id), unit


@router.get("/mobile/my-tasks", response_model=list[MyTask])
def mobile_tasks(actor: Worker, db: Db, after: int = Query(0, ge=0)):
    if not can_view_assembly(db, actor):
        fail(403, "FORBIDDEN")
    return my_tasks(db, is_assembler(actor), after)


@router.get("/mobile/devices/{identifier}", response_model=DeviceDetail)
def mobile_device(identifier: str, actor: Worker, db: Db):
    order, unit = mobile_unit(db, actor, identifier)
    return device_detail(db, order, unit)


@router.get("/mobile/devices/{identifier}/tasks", response_model=list[TaskView])
def mobile_device_tasks(identifier: str, actor: Worker, db: Db):
    _, unit = mobile_unit(db, actor, identifier)
    return unit_tasks(db, unit.id)


@router.get("/mobile/devices/{identifier}/materials", response_model=list[RequirementView])
def mobile_device_materials(identifier: str, actor: Worker, db: Db):
    _, unit = mobile_unit(db, actor, identifier)
    return unit_requirements(db, unit.id)


@router.get("/mobile/devices/{identifier}/materials/{requirement_id}/media", response_model=list[MediaView])
def mobile_material_media(identifier: str, requirement_id: int, actor: Worker, db: Db):
    _, unit = mobile_unit(db, actor, identifier)
    item = requirement_for(db, unit.id, requirement_id)
    return RequirementSnapshot.model_validate(item.snapshot).media
