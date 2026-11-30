from collections import defaultdict
from decimal import Decimal, localcontext
from uuid import uuid4

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.modules.assembly.models import AssemblyAllocation
from app.modules.bom.models import Attachment, BomItem, BomItemMedia, BomVersion, ProductModel
from app.modules.bom.schemas import MediaView
from app.modules.identity.models import User
from app.modules.identity.schemas import execution_role
from app.modules.identity.security import fail
from app.modules.routing.models import ProcessRoute
from app.modules.routing.service import route_view, valid_bom, validate

from .models import (
    ExecutionDependency, ExecutionMaterial, ExecutionTask, ProductionUnit, UnitConfigChange,
    UnitMaterialRequirement, WorkOrder, WorkOrderRouteRevision,
)
from .schemas import (
    AdminDeviceDetail, ChangeView, DeviceDetail, MyTask, OrderFields, OrderView, Progress,
    RequirementSnapshot, RequirementView, TaskMaterialView, TaskSnapshot, TaskView, UnitView,
)


def source_route(db: Session, model_id: int, bom_id: int, route_id: int) -> ProcessRoute:
    if not valid_bom(db, model_id, bom_id):
        fail(422, "ORDER_BOM_INVALID")
    route = db.get(ProcessRoute, route_id)
    if (route is None or route.status != "published" or route.product_model_id != model_id
            or route.bom_version_id != bom_id):
        fail(422, "ORDER_ROUTE_INVALID")
    return route


def validate_sources(db: Session, fields: OrderFields) -> None:
    source_route(db, fields.product_model_id, fields.bom_version_id, fields.route_id)


def bom_requirements(db: Session, bom_id: int):
    nodes = list(db.scalars(select(BomItem).where(BomItem.version_id == bom_id)
                            .order_by(BomItem.level, BomItem.id)))
    if not nodes:
        fail(409, "ORDER_SNAPSHOT_INVALID")
    media = defaultdict(list)
    for link, attachment in db.execute(
        select(BomItemMedia, Attachment).join(Attachment, Attachment.id == BomItemMedia.attachment_id)
        .where(BomItemMedia.version_id == bom_id, Attachment.kind != "source").order_by(BomItemMedia.ordinal)
    ):
        media[link.item_id].append(MediaView(id=link.id, kind=attachment.kind, title=attachment.filename,
            content_type=attachment.content_type, source_cell=link.source_cell,
            url=f"/api/v1/bom/versions/{bom_id}/nodes/{link.item_id}/media/{link.id}"))
    quantities: dict[int, Decimal] = {}
    with localcontext() as ctx:
        ctx.prec = 1800
        for node in nodes:
            if node.parent_id is not None and node.parent_id not in quantities:
                fail(409, "ORDER_SNAPSHOT_INVALID")
            quantity = node.quantity * (quantities[node.parent_id] if node.parent_id is not None else Decimal(1))
            if quantity <= 0 or quantity != node.unit_quantity or quantity != node.cumulative_quantity:
                fail(409, "ORDER_SNAPSHOT_INVALID")
            quantities[node.id] = quantity
    return [
        {
            "bom_item_id": node.id, "position_key": node.position_key,
            "base_quantity": quantities[node.id], "effective_quantity": quantities[node.id],
            "snapshot": RequirementSnapshot(
                name=node.name, code=node.code, specification=node.specification, material_grade=node.material_grade, unit=node.unit,
                level=node.level, parent_bom_item_id=node.parent_id, local_quantity=node.quantity,
                instruction=node.instruction, media=media[node.id],
            ).model_dump(mode="json"),
        } for node in nodes
    ]


def operation_snapshot_rows(route):
    assets = {(item.source, item.id): item for item in route.assets}
    return {op.key: {
        "route_id": route.id, "operation_key": op.key, "sequence": op.sequence,
        "role_code": op.role_code, "status": "pending", "snapshot": TaskSnapshot(
            code=op.code, name=op.name, description=op.description, workstation=op.workstation,
            instruction=op.instruction, quantity_confirmation=op.quantity_confirmation,
            photo_required=op.photo_required, min_photos=op.min_photos, inspection_required=op.inspection_required,
            media=[assets[link.source, link.id] for link in op.media],
        ).model_dump(mode="json"),
    } for op in route.operations}


def generate_units(db: Session, order: WorkOrder) -> None:
    source = source_route(db, order.product_model_id, order.bom_version_id, order.route_id)
    route = route_view(db, source)
    if validate(db, source, route.operations).errors:
        fail(409, "ORDER_SNAPSHOT_INVALID")
    requirements = bom_requirements(db, order.bom_version_id)
    rows_per_unit = 1 + len(requirements) + sum(
        1 + len(task.materials) + len(task.depends_on) for task in route.operations
    )
    if rows_per_unit * order.planned_count > 150_000:
        fail(422, "ORDER_SNAPSHOT_TOO_LARGE")
    task_rows = list(operation_snapshot_rows(route).values())

    units = list(db.scalars(insert(ProductionUnit).returning(ProductionUnit.id), [
        {"work_order_id": order.id, "ordinal": ordinal, "serial_no": f"{order.code}-{ordinal:03d}",
         "qr_id": uuid4(), "assembly_status": "not_started", "experiment_status": "not_run",
         "release_status": "pending"} for ordinal in range(1, order.planned_count + 1)
    ]))
    for unit_id in units:
        req_ids = dict(db.execute(insert(UnitMaterialRequirement).returning(
            UnitMaterialRequirement.bom_item_id, UnitMaterialRequirement.id,
        ), [{**row, "unit_id": unit_id} for row in requirements]).all())
        task_ids = dict(db.execute(insert(ExecutionTask).returning(
            ExecutionTask.operation_key, ExecutionTask.id,
        ), [{**row, "unit_id": unit_id} for row in task_rows]).all())
        edges = [
            {"unit_id": unit_id, "task_id": task_ids[op.key], "predecessor_id": task_ids[key]}
            for op in route.operations for key in op.depends_on
        ]
        allocations = [
            {"unit_id": unit_id, "task_id": task_ids[op.key], "requirement_id": req_ids[link.bom_item_id],
             "purpose": link.purpose, "quantity": link.quantity, "critical": link.critical,
             "photo_required": link.photo_required, "instruction": link.instruction}
            for op in route.operations for link in op.materials
        ]
        if edges:
            db.execute(insert(ExecutionDependency), edges)
        if allocations:
            db.execute(insert(ExecutionMaterial), allocations)


def progress(total: int, done: int) -> Progress:
    return Progress(total_tasks=total, completed_tasks=done, percent=(done * 100 // total) if total else 0)


def order_views(db: Session, orders: list[WorkOrder]) -> list[OrderView]:
    if not orders:
        return []
    ids = [item.id for item in orders]
    source = dict((item[0], item[1:]) for item in db.execute(
        select(WorkOrder.id, ProductModel.name, BomVersion.version_code, ProcessRoute.code, ProcessRoute.version_code)
        .join(ProductModel, ProductModel.id == WorkOrder.product_model_id)
        .join(BomVersion, BomVersion.id == WorkOrder.bom_version_id)
        .join(ProcessRoute, ProcessRoute.id == WorkOrder.route_id).where(WorkOrder.id.in_(ids))
    ))
    latest = (select(WorkOrderRouteRevision.target_route_id)
              .where(WorkOrderRouteRevision.order_id == WorkOrder.id)
              .order_by(WorkOrderRouteRevision.id.desc()).limit(1).correlate(WorkOrder).scalar_subquery())
    active_routes = {key: (route_id, version) for key, route_id, version in db.execute(
        select(WorkOrder.id, ProcessRoute.id, ProcessRoute.version_code)
        .join(ProcessRoute, ProcessRoute.id == func.coalesce(latest, WorkOrder.route_id))
        .where(WorkOrder.id.in_(ids))
    )}
    units = {key: (total, done) for key, total, done in db.execute(
        select(ProductionUnit.work_order_id, func.count(), func.count().filter(ProductionUnit.assembly_status == "completed"))
        .where(ProductionUnit.work_order_id.in_(ids)).group_by(ProductionUnit.work_order_id)
    )}
    tasks = {key: (total, done) for key, total, done in db.execute(
        select(ProductionUnit.work_order_id, func.count(), func.count().filter(ExecutionTask.status == "completed"))
        .join(ExecutionTask, ExecutionTask.unit_id == ProductionUnit.id)
        .where(ProductionUnit.work_order_id.in_(ids)).group_by(ProductionUnit.work_order_id)
    )}
    result = []
    for item in orders:
        name, bom, code, version = source[item.id]
        unit_total, unit_done = units.get(item.id, (0, 0))
        active_id, active_version = active_routes[item.id]
        result.append(OrderView(
                **{key: getattr(item, key) for key in (
                    "id", "code", "name", "note", "product_model_id", "bom_version_id", "route_id",
                    "planned_count", "status", "revision", "created_at", "issued_at", "closed_at", "close_reason",
                )},
                product_name=name, bom_code=bom, route_code=code, route_version=version,
                active_route_id=active_id, active_route_version=active_version,
                unit_count=unit_total, completed_units=unit_done, progress=progress(*tasks.get(item.id, (0, 0))),
            ))
    return result


def unit_views(db: Session, order: WorkOrder, units: list[ProductionUnit]) -> list[UnitView]:
    if not units:
        return []
    counts = {key: (total, done) for key, total, done in db.execute(
        select(ExecutionTask.unit_id, func.count(), func.count().filter(ExecutionTask.status == "completed"))
        .where(ExecutionTask.unit_id.in_([unit.id for unit in units])).group_by(ExecutionTask.unit_id)
    )}
    return [
        UnitView(
            id=unit.id, work_order_id=order.id, ordinal=unit.ordinal, serial_no=unit.serial_no, qr_id=unit.qr_id,
            assembly_status=unit.assembly_status, experiment_status=unit.experiment_status,
            release_status=unit.release_status, order_code=order.code, order_status=order.status,
            progress=progress(*counts.get(unit.id, (0, 0))),
        ) for unit in units
    ]


def unit_tasks(db: Session, unit_id: int) -> list[TaskView]:
    predecessors = defaultdict(list)
    materials = defaultdict(list)
    for task_id, predecessor in db.execute(
        select(ExecutionDependency.task_id, ExecutionDependency.predecessor_id)
        .where(ExecutionDependency.unit_id == unit_id).order_by(ExecutionDependency.predecessor_id)
    ):
        predecessors[task_id].append(predecessor)
    for material in db.scalars(select(ExecutionMaterial).where(ExecutionMaterial.unit_id == unit_id)
                               .order_by(ExecutionMaterial.requirement_id)):
        materials[material.task_id].append(TaskMaterialView.model_validate(material))
    return [
        TaskView(id=task.id, unit_id=unit_id, status=task.status, sequence=task.sequence, role_code=execution_role(task.role_code),
                 assigned_user_id=task.assigned_user_id, assigned_user_name=name, snapshot=task.snapshot,
                 predecessor_ids=predecessors[task.id], materials=materials[task.id])
        for task, name in db.execute(
            select(ExecutionTask, User.display_name).outerjoin(User, User.id == ExecutionTask.assigned_user_id)
            .where(ExecutionTask.unit_id == unit_id).order_by(ExecutionTask.sequence, ExecutionTask.id)
        )
    ]


def unit_requirements(db: Session, unit_id: int) -> list[RequirementView]:
    allocated = dict(db.execute(
        select(ExecutionMaterial.requirement_id, func.sum(ExecutionMaterial.quantity))
        .where(ExecutionMaterial.unit_id == unit_id, ExecutionMaterial.purpose == "install")
        .group_by(ExecutionMaterial.requirement_id)
    ).all())
    configured = dict(db.execute(
        select(AssemblyAllocation.requirement_id, func.sum(AssemblyAllocation.quantity))
        .where(AssemblyAllocation.unit_id == unit_id).group_by(AssemblyAllocation.requirement_id)
    ).all())
    return [
        RequirementView(id=row.id, bom_item_id=row.bom_item_id, position_key=row.position_key,
                        base_quantity=row.base_quantity, effective_quantity=row.effective_quantity,
                        allocated_quantity=allocated.get(row.id, Decimal(0)),
                        configured_quantity=configured.get(row.id, Decimal(0)), snapshot=row.snapshot)
        for row in db.scalars(select(UnitMaterialRequirement).where(UnitMaterialRequirement.unit_id == unit_id)
                              .order_by(UnitMaterialRequirement.id))
    ]


def device_detail(db: Session, order: WorkOrder, unit: ProductionUnit, *, admin: bool = False):
    summary = unit_views(db, order, [unit])[0]
    fields = {**summary.model_dump(), "tasks": unit_tasks(db, unit.id), "materials": unit_requirements(db, unit.id)}
    if not admin:
        return DeviceDetail(**fields)
    changes = list(db.scalars(select(UnitConfigChange).where(UnitConfigChange.unit_id == unit.id)
                              .order_by(UnitConfigChange.id.desc())))
    return AdminDeviceDetail(**fields, changes=[ChangeView.model_validate(item) for item in changes])


def my_tasks(db: Session, can_execute: bool, after: int) -> list[MyTask]:
    predecessor = ExecutionTask.__table__.alias("prerequisite")
    blocked = select(ExecutionDependency.task_id).join(
        predecessor, predecessor.c.id == ExecutionDependency.predecessor_id
    ).where(ExecutionDependency.task_id == ExecutionTask.id, predecessor.c.status != "completed").exists()
    statement = select(ExecutionTask, ProductionUnit, WorkOrder, blocked).join(
        ProductionUnit, ProductionUnit.id == ExecutionTask.unit_id
    ).join(WorkOrder, WorkOrder.id == ProductionUnit.work_order_id).where(
        ExecutionTask.id > after, ExecutionTask.status.in_(("pending", "in_progress")),
        WorkOrder.status.in_(("issued", "paused")),
    ).order_by(ExecutionTask.id).limit(100)
    return [
        MyTask(task_id=task.id, unit_id=unit.id, serial_no=unit.serial_no, qr_id=unit.qr_id,
               order_code=order.code, order_status=order.status, status=task.status,
               code=task.snapshot["code"], name=task.snapshot["name"], workstation=task.snapshot["workstation"],
               ready=can_execute and order.status == "issued" and not is_blocked)
        for task, unit, order, is_blocked in db.execute(statement)
    ]
