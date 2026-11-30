"""Plan and apply revisions to a paused work order's unstarted tasks."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, localcontext
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.modules.assembly.models import AssemblyAllocation
from app.modules.audit.service import log_event
from app.modules.identity.models import User
from app.modules.identity.schemas import execution_role
from app.modules.identity.security import fail
from app.modules.routing.models import ProcessRoute, RouteAsset
from app.modules.routing.schemas import Operation
from app.modules.routing.service import route_view, validate

from .models import (
    ExecutionDependency, ExecutionMaterial, ExecutionTask, ProductionUnit, UnitMaterialRequirement,
    WorkOrder, WorkOrderRouteRevision,
)
from .schemas import RevisionOperationView, RevisionUnitView, RouteRevisionApply, RouteRevisionPreview
from .service import operation_snapshot_rows, source_route


@dataclass
class DeviceRevision:
    unit: ProductionUnit
    tasks: dict[UUID, ExecutionTask]
    requirements: dict[int, UnitMaterialRequirement]
    revised: dict[UUID, Operation]


def conflict(code: str, message: str):
    raise HTTPException(409, detail={"code": code, "message": message})


def active_route(db: Session, order: WorkOrder) -> ProcessRoute:
    route_id = db.scalar(select(WorkOrderRouteRevision.target_route_id)
        .where(WorkOrderRouteRevision.order_id == order.id).order_by(WorkOrderRouteRevision.id.desc()).limit(1))
    return db.get(ProcessRoute, route_id or order.route_id)


def equivalent_snapshot(old: dict, new: dict, assets: dict[int, str]) -> bool:
    def normalize(snapshot):
        return {**snapshot, "media": [
            (item["source"], assets.get(item["id"], item["id"]) if item["source"] == "upload" else item["id"],
             item["name"], item["kind"]) for item in snapshot.get("media", [])
        ]}
    return normalize(old) == normalize(new)


def task_view(item: ExecutionTask, operation: Operation | None = None):
    return RevisionOperationView(
        code=operation.code if operation else item.snapshot["code"],
        name=operation.name if operation else item.snapshot["name"],
        prior_name=item.snapshot["name"] if operation else None,
    )


def plan_device(db: Session, unit: ProductionUnit, operations: dict[UUID, Operation], snapshots: dict,
                object_keys: dict[int, str]):
    tasks = {row.operation_key: row for row in db.scalars(
        select(ExecutionTask).where(ExecutionTask.unit_id == unit.id).order_by(ExecutionTask.sequence, ExecutionTask.id)
    )}
    view = RevisionUnitView(serial_no=unit.serial_no, added=[], updated=[], retained=[])
    requirements = {row.bom_item_id: row for row in db.scalars(
        select(UnitMaterialRequirement).where(UnitMaterialRequirement.unit_id == unit.id)
    )}
    plan = DeviceRevision(unit, tasks, requirements, {})
    if unit.assembly_status == "completed" or unit.release_status == "released":
        view.retained.extend(task_view(task) for task in tasks.values())
        return plan, view, []

    removed = [item.snapshot["code"] for key, item in tasks.items() if key not in operations]
    if removed:
        conflict("ROUTE_APPLY_REMOVAL", f"设备 {unit.serial_no} 的工序 {', '.join(removed)} 在目标版本中缺失。")

    keys_by_id = {task.id: task.operation_key for task in tasks.values()}
    before_dependencies = defaultdict(set)
    for task_id, predecessor_id in db.execute(select(ExecutionDependency.task_id, ExecutionDependency.predecessor_id)
            .where(ExecutionDependency.unit_id == unit.id)):
        before_dependencies[keys_by_id[task_id]].add(keys_by_id[predecessor_id])
    previous_materials = defaultdict(dict)
    by_requirement = {row.id: row for row in requirements.values()}
    for task_id, requirement, purpose, quantity, critical, photo_required, instruction in db.execute(select(
        ExecutionMaterial.task_id, ExecutionMaterial.requirement_id, ExecutionMaterial.purpose,
        ExecutionMaterial.quantity, ExecutionMaterial.critical, ExecutionMaterial.photo_required, ExecutionMaterial.instruction,
    ).where(ExecutionMaterial.unit_id == unit.id)):
        previous_materials[keys_by_id[task_id]][by_requirement[requirement].bom_item_id] = (
            purpose, quantity, critical, photo_required, instruction)

    graph = {}
    new_materials = {}
    codes = set()
    for key, operation in operations.items():
        task = tasks.get(key)
        code = task.snapshot["code"] if task and task.status != "pending" else operation.code
        if code in codes:
            conflict("ROUTE_APPLY_DUPLICATE_CODE", f"设备 {unit.serial_no} 合并后的工序编号 {code} 重复。")
        codes.add(code)
        expected_dependencies = set(operation.depends_on)
        expected_materials = {
            x.bom_item_id: (x.purpose, x.quantity, x.critical, x.photo_required, x.instruction) for x in operation.materials
        }
        if task is None or task.status == "pending":
            graph[key] = expected_dependencies
            new_materials[key] = expected_materials
            if task is None:
                plan.revised[key] = operation
                view.added.append(RevisionOperationView(code=operation.code, name=operation.name))
            elif (task.sequence != operation.sequence or execution_role(task.role_code) != execution_role(operation.role_code)
                    or not equivalent_snapshot(task.snapshot, snapshots[key]["snapshot"], object_keys)
                    or before_dependencies[key] != expected_dependencies or previous_materials[key] != expected_materials):
                plan.revised[key] = operation
                view.updated.append(task_view(task, operation))
            else:
                view.retained.append(task_view(task))
        else:
            if before_dependencies[key] != expected_dependencies:
                conflict("ROUTE_APPLY_STARTED_DEPENDENCY",
                    f"设备 {unit.serial_no} 的工序 {task.snapshot['code']} 已开工，修订改变了它的前置依赖。")
            graph[key] = before_dependencies[key]
            new_materials[key] = previous_materials[key]
            view.retained.append(task_view(task))
    try:
        tuple(TopologicalSorter(graph).static_order())
    except CycleError:
        conflict("ROUTE_APPLY_CYCLE", f"设备 {unit.serial_no} 的现有工序与修订合并后出现循环依赖。")

    allocated = defaultdict(Decimal)
    configuration = list(db.execute(select(AssemblyAllocation.id, AssemblyAllocation.requirement_id, AssemblyAllocation.quantity)
        .where(AssemblyAllocation.unit_id == unit.id).order_by(AssemblyAllocation.id)))
    with localcontext() as context:
        context.prec = 1800
        for rows in new_materials.values():
            for bom_id, (purpose, quantity, *_) in rows.items():
                if purpose == "install":
                    allocated[bom_id] += quantity
        configured = defaultdict(Decimal)
        for _, requirement_id, quantity in configuration:
            configured[by_requirement[requirement_id].bom_item_id] += quantity
        for bom_id, quantity in allocated.items():
            requirement = requirements[bom_id]
            if quantity > requirement.base_quantity or quantity + configured[bom_id] > requirement.effective_quantity:
                conflict("ROUTE_APPLY_OVER_ALLOCATION",
                    f"设备 {unit.serial_no} 安装位置 {requirement.position_key} 的安装分配超过生效需求。")
    signature = [
        [(task.id, task.route_id, task.status, task.assigned_user_id) for task in tasks.values()],
        sorted((item.id, str(item.effective_quantity)) for item in requirements.values()),
        [(idx, req, str(qty)) for idx, req, qty in configuration],
    ]
    return plan, view, signature


def prepare_revision(db: Session, order: WorkOrder, route_id: int):
    if order.status != "paused":
        fail(409, "ROUTE_APPLY_REQUIRES_PAUSE")
    origin = active_route(db, order)
    target = source_route(db, order.product_model_id, order.bom_version_id, route_id)
    if target.code != origin.code or target.id == origin.id:
        fail(422, "ROUTE_APPLY_WRONG_VERSION")
    route = route_view(db, target)
    if validate(db, target, route.operations).errors:
        fail(409, "ORDER_SNAPSHOT_INVALID")
    operations = {item.key: item for item in route.operations}
    snapshots = operation_snapshot_rows(route)
    plans, views, signatures = [], [], []
    units = list(db.scalars(select(ProductionUnit).where(ProductionUnit.work_order_id == order.id)
                           .order_by(ProductionUnit.ordinal)))
    sources = select(ExecutionTask.route_id).where(ExecutionTask.unit_id.in_([unit.id for unit in units]))
    object_keys = dict(db.execute(select(RouteAsset.id, RouteAsset.object_key).where(
        (RouteAsset.route_id == target.id) | RouteAsset.route_id.in_(sources),
    )).all())
    if len(units) * sum(1 + len(x.depends_on) + len(x.materials) for x in operations.values()) > 150_000:
        fail(422, "ORDER_SNAPSHOT_TOO_LARGE")
    for unit in units:
        plan, view, signature = plan_device(db, unit, operations, snapshots, object_keys)
        plans.append(plan)
        views.append(view)
        signatures.append((unit.id, unit.assembly_status, signature))
    if not any(plan.revised for plan in plans):
        fail(409, "ROUTE_APPLY_NO_CHANGES")
    token = sha256(json.dumps([order.id, order.revision, origin.id, target.id, signatures,
        [view.model_dump() for view in views]], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return origin, target, snapshots, plans, RouteRevisionPreview(
        token=token, from_version=origin.version_code, to_version=target.version_code, devices=views,
    )


def apply_revision(db: Session, order: WorkOrder, body: RouteRevisionApply, actor: User):
    origin, target, snapshots, plans, preview = prepare_revision(db, order, body.route_id)
    if preview.token != body.token:
        fail(409, "ROUTE_APPLY_STALE_PREVIEW")
    record = WorkOrderRouteRevision(order_id=order.id, source_route_id=origin.id, target_route_id=target.id,
        actor_id=actor.id, reason=body.reason, preview=preview.model_dump(mode="json"))
    db.add(record)
    db.flush()
    for plan in plans:
        if not plan.revised:
            continue
        updated_ids = [plan.tasks[key].id for key in plan.revised if key in plan.tasks]
        if updated_ids:
            for model in (ExecutionMaterial, ExecutionDependency):
                db.execute(delete(model).where(model.unit_id == plan.unit.id, model.task_id.in_(updated_ids)))
        for key, operation in plan.revised.items():
            row = snapshots[key]
            if key in plan.tasks:
                task = plan.tasks[key]
                task.route_id, task.sequence, task.role_code, task.snapshot = (
                    row["route_id"], row["sequence"], row["role_code"], row["snapshot"],
                )
            else:
                task = ExecutionTask(unit_id=plan.unit.id, **row)
                plan.tasks[key] = task
                db.add(task)
        db.flush()
        for key, operation in plan.revised.items():
            task = plan.tasks[key]
            db.add_all([
                ExecutionDependency(unit_id=plan.unit.id, task_id=task.id, predecessor_id=plan.tasks[ref].id)
                for ref in operation.depends_on
            ])
            db.add_all([
                ExecutionMaterial(unit_id=plan.unit.id, task_id=task.id, requirement_id=plan.requirements[link.bom_item_id].id,
                    purpose=link.purpose, quantity=link.quantity, critical=link.critical, photo_required=link.photo_required,
                    instruction=link.instruction)
                for link in operation.materials
            ])
    log_event(db, actor.id, "production.route_revision_applied", "work_order", order.id,
        application_id=record.id, source_route_id=origin.id, target_route_id=target.id, reason=body.reason)
    db.commit()
    return preview
