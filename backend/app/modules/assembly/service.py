from collections import defaultdict
from decimal import Decimal, localcontext
from hashlib import sha256
from io import BytesIO
import json
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.audit.service import log_event
from app.modules.bom import storage
from app.modules.identity.models import User, UserRole
from app.modules.identity.security import fail, permissions
from app.modules.production.models import ExecutionMaterial, ExecutionTask, ProductionUnit, UnitMaterialRequirement, WorkOrder
from app.modules.production.service import unit_requirements, unit_tasks, unit_views

from .models import AssemblyAllocation, AssemblyPhoto, AssemblyRecord
from .schemas import AssemblyTaskView, DependencyView, PartView, PhotoView, Receipt, TaskListItem, Totals

ZERO = Decimal(0)
ACTIVE = {"pending", "in_progress"}
PHOTO_MAX = 4 * 1024 * 1024
PHOTO_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def lookup_unit(db: Session, identifier: str):
    conditions = ProductionUnit.serial_no == identifier.upper()
    try:
        conditions |= ProductionUnit.qr_id == UUID(identifier)
    except ValueError:
        pass
    unit = db.scalar(select(ProductionUnit).where(conditions))
    if unit is None:
        fail(404, "UNIT_NOT_FOUND")
    return unit


def task_for(db: Session, unit_id: int, task_id: int):
    task = db.get(ExecutionTask, task_id)
    if task is None or task.unit_id != unit_id:
        fail(404, "TASK_NOT_FOUND")
    return task


def can_inspect(db: Session, actor: User, task: ExecutionTask, grants: list[str]) -> bool:
    if "inspection.perform" not in grants or task.status != "awaiting_inspection":
        return False
    finisher = db.scalar(select(AssemblyRecord.actor_id).where(
        AssemblyRecord.task_id == task.id, AssemblyRecord.kind == "finish",
    ))
    return finisher is not None and finisher != actor.id


def can_view_unit(db: Session, actor: User, unit: ProductionUnit, grants: list[str]) -> bool:
    if "production.manage" in grants:
        return True
    return bool(db.scalar(select(ExecutionTask.id).where(
        ExecutionTask.unit_id == unit.id,
        (ExecutionTask.assigned_user_id == actor.id)
        | ((ExecutionTask.status == "awaiting_inspection") if "inspection.perform" in grants else False),
    ).limit(1)))


def task_items(db: Session, order: WorkOrder, unit: ProductionUnit, actor: User, grants: list[str]):
    device = unit_views(db, order, [unit])[0]
    tasks = unit_tasks(db, unit.id)
    roles = set(db.scalars(select(UserRole.role_code).where(UserRole.user_id == actor.id)))
    tasks_by_id = {task.id: task for task in tasks}
    completed = {task.id for task in tasks if task.status == "completed"}
    can_review = set()
    if "inspection.perform" in grants:
        can_review = set(db.scalars(select(AssemblyRecord.task_id).where(
            AssemblyRecord.unit_id == unit.id, AssemblyRecord.kind == "finish", AssemblyRecord.actor_id != actor.id,
        )))
    return device, [
        TaskListItem(task=task, device=device, dependency_ready=set(task.predecessor_ids) <= completed,
            prerequisites=[DependencyView(code=tasks_by_id[item].snapshot.code, name=tasks_by_id[item].snapshot.name,
                status=tasks_by_id[item].status) for item in task.predecessor_ids],
            can_execute=(order.status == "issued" and "assembly.execute" in grants and task.status in ACTIVE
                         and task.assigned_user_id == actor.id and task.role_code in roles),
            can_inspect=order.status == "issued" and task.status == "awaiting_inspection" and task.id in can_review)
        for task in tasks
    ]


def allocations(db: Session, unit_id: int):
    amounts = defaultdict(Decimal)
    for task, requirement, quantity in db.execute(select(
        ExecutionMaterial.task_id, ExecutionMaterial.requirement_id, ExecutionMaterial.quantity,
    ).where(ExecutionMaterial.unit_id == unit_id, ExecutionMaterial.purpose == "install")):
        amounts[task, requirement] += quantity
    for task, requirement, quantity in db.execute(select(
        AssemblyAllocation.task_id, AssemblyAllocation.requirement_id, func.sum(AssemblyAllocation.quantity),
    ).where(AssemblyAllocation.unit_id == unit_id).group_by(AssemblyAllocation.task_id, AssemblyAllocation.requirement_id)):
        amounts[task, requirement] += quantity
    return amounts


def installation_sums(db: Session, unit_id: int):
    return {(task, requirement): quantity for task, requirement, quantity in db.execute(select(
        AssemblyRecord.task_id, AssemblyRecord.requirement_id, func.sum(AssemblyRecord.quantity),
    ).where(AssemblyRecord.unit_id == unit_id, AssemblyRecord.kind == "install")
      .group_by(AssemblyRecord.task_id, AssemblyRecord.requirement_id))}


def totals(required: Decimal, installed: Decimal) -> Totals:
    return Totals(required=required, installed=installed, remaining=max(required - installed, ZERO))


def frozen_gaps(requirements):
    return [row.position_key for row in requirements
            if row.effective_quantity > row.base_quantity + row.configured_quantity]


def photo_rows(db: Session, task_id: int):
    return list(db.execute(select(AssemblyPhoto, AssemblyRecord.requirement_id)
                           .join(AssemblyRecord, AssemblyRecord.id == AssemblyPhoto.record_id)
                           .where(AssemblyRecord.task_id == task_id).order_by(AssemblyPhoto.id)))


def get_task_view(db: Session, order: WorkOrder, unit: ProductionUnit, task_id: int, actor: User, grants: list[str]):
    _, items = task_items(db, order, unit, actor, grants)
    selected = next((item for item in items if item.task.id == task_id), None)
    if selected is None:
        fail(404, "TASK_NOT_FOUND")
    requirements = unit_requirements(db, unit.id)
    requirements_by_bom = {value.bom_item_id: value for value in requirements}
    with localcontext() as ctx:
        ctx.prec = 1800
        amounts = allocations(db, unit.id)
        installed = installation_sums(db, unit.id)
        finished_by_requirement = defaultdict(Decimal)
        for (_, requirement_id), quantity in installed.items():
            finished_by_requirement[requirement_id] += quantity
        links = {item.requirement_id: (item.purpose, item.critical) for item in selected.task.materials}
        for (task, requirement_id), quantity in amounts.items():
            if task == task_id and quantity > ZERO:
                links[requirement_id] = ("install", links.get(requirement_id, ("install", False))[1])
        relevant = [row for row in requirements if row.id in links]
        bom_ids = [row.bom_item_id for row in relevant]
        all_units = select(ProductionUnit.id).where(ProductionUnit.work_order_id == order.id)
        order_required = dict(db.execute(select(
            UnitMaterialRequirement.bom_item_id, func.sum(UnitMaterialRequirement.effective_quantity),
        ).where(UnitMaterialRequirement.unit_id.in_(all_units), UnitMaterialRequirement.bom_item_id.in_(bom_ids))
          .group_by(UnitMaterialRequirement.bom_item_id)).all())
        order_installed = dict(db.execute(select(
            UnitMaterialRequirement.bom_item_id, func.sum(AssemblyRecord.quantity),
        ).join(AssemblyRecord, AssemblyRecord.requirement_id == UnitMaterialRequirement.id)
          .where(AssemblyRecord.kind == "install", UnitMaterialRequirement.unit_id.in_(all_units),
                 UnitMaterialRequirement.bom_item_id.in_(bom_ids)).group_by(UnitMaterialRequirement.bom_item_id)).all())
        parts = []
        for row in relevant:
            position = row
            hierarchy = [position.snapshot.name]
            while position.snapshot.parent_bom_item_id in requirements_by_bom:
                position = requirements_by_bom[position.snapshot.parent_bom_item_id]
                hierarchy.append(position.snapshot.name)
            purpose, critical = links[row.id]
            parts.append(PartView(requirement=row, purpose=purpose, critical=critical,
                unit=totals(row.effective_quantity, finished_by_requirement[row.id]),
                order=totals(order_required[row.bom_item_id], order_installed.get(row.bom_item_id, ZERO)),
                task=totals(amounts[task_id, row.id], installed.get((task_id, row.id), ZERO)) if purpose == "install" else None,
                hierarchy=list(reversed(hierarchy))))
        gaps = frozen_gaps(requirements)
        photos = [PhotoView(id=photo.id, requirement_id=req, url=f"/api/v1/assembly/devices/{unit.id}/tasks/{task_id}/photos/{photo.id}")
                  for photo, req in photo_rows(db, task_id)]
        return AssemblyTaskView(**selected.model_dump(), parts=parts, unallocated=gaps, photos=photos,
            can_finish=(selected.can_execute and selected.dependency_ready and not gaps
                        and all(part.task is None or part.task.remaining == ZERO for part in parts)))


def read_photos(uploads: list[UploadFile]):
    if len(uploads) > 8:
        fail(422, "ASSEMBLY_PHOTO_LIMIT")
    result = []
    for incoming in uploads:
        content = incoming.file.read(PHOTO_MAX + 1)
        if len(content) > PHOTO_MAX:
            fail(413, "ASSEMBLY_PHOTO_LIMIT")
        try:
            with Image.open(BytesIO(content)) as image:
                content_type = PHOTO_TYPES.get(image.format)
                if not content_type or image.width * image.height > 32_000_000:
                    fail(422, "ASSEMBLY_PHOTO_INVALID")
                image.verify()
            with Image.open(BytesIO(content)) as image:
                image.load()
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            fail(422, "ASSEMBLY_PHOTO_INVALID")
        result.append((content, sha256(content).hexdigest(), content_type))
    return result


def receipt_query(task_id: int, request_key: UUID):
    return select(AssemblyRecord).where(AssemblyRecord.task_id == task_id, AssemblyRecord.request_key == request_key)


def perform(db: Session, unit_id: int, task_id: int, actor: User, *, request_key, action, requirement_id,
            quantity, note, photos):
    digest = sha256(json.dumps([action, requirement_id, note, [photo[1] for photo in photos]]).encode()).hexdigest()
    unit = db.get(ProductionUnit, unit_id)
    if unit is None:
        fail(404, "UNIT_NOT_FOUND")
    order = db.get(WorkOrder, unit.work_order_id, with_for_update={"read": True})
    unit = db.get(ProductionUnit, unit_id, with_for_update=True, populate_existing=True)
    task = task_for(db, unit.id, task_id)
    prior = db.scalar(receipt_query(task_id, request_key))
    if prior:
        if prior.actor_id != actor.id or prior.fingerprint != digest or prior.quantity != quantity:
            fail(409, "ASSEMBLY_KEY_CONFLICT")
        return Receipt.model_validate(prior)
    grants = permissions(db, actor)
    if action == "inspect":
        if not can_inspect(db, actor, task, grants):
            fail(403, "ASSEMBLY_INSPECTION_FORBIDDEN")
    elif ("assembly.execute" not in grants or task.assigned_user_id != actor.id
          or db.get(UserRole, (actor.id, task.role_code)) is None):
        fail(403, "ASSEMBLY_TASK_FORBIDDEN")
    if order.status != "issued":
        fail(409, "ASSEMBLY_ORDER_NOT_ACTIVE")
    if action != "inspect" and task.status not in ACTIVE:
        fail(409, "ASSEMBLY_TASK_STATE")
    item = next(value for value in unit_tasks(db, unit.id) if value.id == task.id)
    if item.predecessor_ids and db.scalar(select(ExecutionTask.id).where(
            ExecutionTask.id.in_(item.predecessor_ids), ExecutionTask.status != "completed").limit(1)):
        fail(409, "ASSEMBLY_DEPENDENCY")
    existing = [record for record, _ in photo_rows(db, task_id)] if photos or action == "finish" else []
    hashes = [photo.sha256 for photo in existing] + [photo[1] for photo in photos]
    if len(set(hashes)) != len(hashes):
        fail(422, "ASSEMBLY_PHOTO_DUPLICATE")
    if len(hashes) > 64:
        fail(422, "ASSEMBLY_PHOTO_LIMIT")
    requirement = None
    outcome = "in_progress"
    with localcontext() as ctx:
        ctx.prec = 1800
        if action in {"install", "finish"}:
            amounts = allocations(db, unit_id)
            installed = installation_sums(db, unit_id)
        if action == "install":
            requirement = db.get(UnitMaterialRequirement, requirement_id)
            if requirement is None or requirement.unit_id != unit_id or (task_id, requirement_id) not in amounts:
                fail(422, "ASSEMBLY_PART_NOT_ALLOCATED")
            total_installed = sum(value for (_, req), value in installed.items() if req == requirement_id)
            if (quantity + installed.get((task_id, requirement_id), ZERO) > amounts[task_id, requirement_id]
                    or quantity + total_installed > requirement.effective_quantity):
                fail(409, "ASSEMBLY_OVER_QUANTITY")
        elif action == "finish":
            if frozen_gaps(unit_requirements(db, unit_id)):
                fail(409, "ASSEMBLY_UNALLOCATED")
            if any(value != installed.get((task_id, req), ZERO) for (task, req), value in amounts.items() if task == task_id):
                fail(409, "ASSEMBLY_QUANTITY_INCOMPLETE")
            if item.snapshot.photo_required and len(hashes) < item.snapshot.min_photos:
                fail(409, "ASSEMBLY_PHOTOS_REQUIRED")
            outcome = "awaiting_inspection" if item.snapshot.inspection_required else "completed"
        elif action == "inspect":
            if frozen_gaps(unit_requirements(db, unit_id)):
                fail(409, "ASSEMBLY_UNALLOCATED")
            outcome = "completed"

    record = AssemblyRecord(unit_id=unit_id, task_id=task_id, requirement_id=requirement_id,
        position_key=requirement.position_key if requirement else None, kind=action, request_key=request_key,
        fingerprint=digest, quantity=quantity, actor_id=actor.id, execution_round=1, result_status=outcome, note=note)
    uploaded = []
    try:
        db.add(record)
        db.flush()
        if photos:
            storage.ensure_bucket()
        for content, photo_hash, content_type in photos:
            key = f"assembly/{unit_id}/{task_id}/{uuid4().hex}"
            uploaded.append(key)
            storage.put(key, content, content_type)
            db.add(AssemblyPhoto(record_id=record.id, object_key=key, sha256=photo_hash,
                filename=f"assembly-{photo_hash[:12]}.{content_type.split('/')[1]}", content_type=content_type, size=len(content)))
        task.status = outcome
        db.flush()
        open_task = db.scalar(select(ExecutionTask.id).where(
            ExecutionTask.unit_id == unit_id, ExecutionTask.status != "completed").limit(1))
        unit.assembly_status = "in_progress" if open_task else "completed"
        log_event(db, actor.id, f"assembly.{action}", "execution_task", task_id, record_id=record.id,
            unit_id=unit_id, position=record.position_key, quantity=str(quantity) if quantity is not None else None,
            execution_round=record.execution_round, photo_count=len(photos), status=outcome)
        db.flush()
    except (BotoCoreError, ClientError, storage.StorageUnavailable):
        storage.remove(uploaded)
        fail(503, "ASSEMBLY_STORAGE_UNAVAILABLE")
    except Exception:
        storage.remove(uploaded)
        raise
    result = Receipt.model_validate(record)
    db.commit()
    return result
