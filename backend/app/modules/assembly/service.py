from collections import defaultdict
from decimal import Decimal, localcontext
from hashlib import sha256
from io import BytesIO
import json
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.audit.service import log_event
from app.modules.bom import storage
from app.modules.identity.models import User, UserRole
from app.modules.identity.security import fail
from app.modules.production.models import ExecutionMaterial, ExecutionTask, ProductionUnit, UnitMaterialRequirement, WorkOrder
from app.modules.production.service import unit_requirements, unit_tasks, unit_views

from .models import AssemblyAllocation, AssemblyPhoto, AssemblyPhotoChange, AssemblyRecord
from .schemas import AssemblyTaskView, DependencyView, PartNote, PartView, PhotoView, Receipt, TaskListItem, Totals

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


def task_items(db: Session, order: WorkOrder, unit: ProductionUnit, can_execute: bool):
    device = unit_views(db, order, [unit])[0]
    tasks = unit_tasks(db, unit.id)
    tasks_by_id = {task.id: task for task in tasks}
    completed = {task.id for task in tasks if task.status == "completed"}
    return device, [
        TaskListItem(task=task, device=device, dependency_ready=set(task.predecessor_ids) <= completed,
            prerequisites=[DependencyView(code=tasks_by_id[item].snapshot.code, name=tasks_by_id[item].snapshot.name,
                status=tasks_by_id[item].status) for item in task.predecessor_ids],
            can_execute=can_execute and order.status == "issued" and task.status in ACTIVE)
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
                           .outerjoin(AssemblyPhotoChange, AssemblyPhotoChange.photo_id == AssemblyPhoto.id)
                           .where(AssemblyRecord.task_id == task_id, AssemblyPhotoChange.photo_id.is_(None))
                           .order_by(AssemblyPhoto.id)))


def photo_status(db: Session, task, rows):
    required = {link.requirement_id for link in task.materials if link.photo_required}
    latest_photo = {}
    whole_operation = 0
    for photo, requirement_id in rows:
        if requirement_id is None:
            whole_operation += 1
        else:
            latest_photo[requirement_id] = max(latest_photo.get(requirement_id, 0), photo.record_id)
    last_installation = db.execute(select(AssemblyRecord.requirement_id, func.max(AssemblyRecord.id))
        .where(AssemblyRecord.task_id == task.id, AssemblyRecord.kind == "install",
               AssemblyRecord.requirement_id.in_(latest_photo))
        .group_by(AssemblyRecord.requirement_id)) if latest_photo else []
    covered = {requirement_id for requirement_id, record_id in last_installation
               if latest_photo[requirement_id] >= record_id}
    # Legacy tasks and tasks with only optional positions retain the existing operation-wide count.
    return required, covered, whole_operation if required else len(rows)


def get_task_view(db: Session, order: WorkOrder, unit: ProductionUnit, task_id: int, can_execute: bool):
    _, items = task_items(db, order, unit, can_execute)
    selected = next((item for item in items if item.task.id == task_id), None)
    if selected is None:
        fail(404, "TASK_NOT_FOUND")
    requirements = unit_requirements(db, unit.id)
    requirements_by_bom = {value.bom_item_id: value for value in requirements}
    rows = photo_rows(db, task_id)
    required_photos, covered_photos, operation_count = photo_status(db, selected.task, rows)
    notes = defaultdict(list)
    for position, record_id, text, created_at, author in db.execute(select(
            AssemblyRecord.requirement_id, AssemblyRecord.id, AssemblyRecord.note,
            AssemblyRecord.created_at, User.display_name)
            .join(User, User.id == AssemblyRecord.actor_id)
            .where(AssemblyRecord.task_id == task_id, AssemblyRecord.kind == "evidence",
                   AssemblyRecord.requirement_id.is_not(None), AssemblyRecord.note.is_not(None))
            .order_by(AssemblyRecord.id.desc())):
        notes[position].append(PartNote(id=record_id, text=text, author=author, created_at=created_at))
    with localcontext() as ctx:
        ctx.prec = 1800
        amounts = allocations(db, unit.id)
        installed = installation_sums(db, unit.id)
        finished_by_requirement = defaultdict(Decimal)
        for (_, requirement_id), quantity in installed.items():
            finished_by_requirement[requirement_id] += quantity
        links = {item.requirement_id: (item.purpose, item.critical, item.instruction) for item in selected.task.materials}
        for (task, requirement_id), quantity in amounts.items():
            if task == task_id and quantity > ZERO:
                _, critical, instruction = links.get(requirement_id, ("install", False, ""))
                links[requirement_id] = ("install", critical, instruction)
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
            purpose, critical, instruction = links[row.id]
            parts.append(PartView(requirement=row, purpose=purpose, critical=critical,
                photo_required=row.id in required_photos, has_completion_photo=row.id in covered_photos, instruction=instruction,
                unit=totals(row.effective_quantity, finished_by_requirement[row.id]),
                order=totals(order_required[row.bom_item_id], order_installed.get(row.bom_item_id, ZERO)),
                task=totals(amounts[task_id, row.id], installed.get((task_id, row.id), ZERO)) if purpose == "install" else None,
                hierarchy=list(reversed(hierarchy)), notes=notes[row.id]))
        gaps = frozen_gaps(requirements)
        photos = [PhotoView(id=photo.id, requirement_id=req, url=f"/api/v1/assembly/devices/{unit.id}/tasks/{task_id}/photos/{photo.id}")
                  for photo, req in rows]
        can_change_evidence = can_execute and (selected.task.status == "completed"
                                               or (selected.can_execute and selected.dependency_ready))
        return AssemblyTaskView(**selected.model_dump(), parts=parts, unallocated=gaps, photos=photos,
            operation_photo_count=operation_count,
            can_change_photos=can_change_evidence, can_add_part_notes=can_change_evidence,
            can_finish=(selected.can_execute and selected.dependency_ready and not gaps
                        and required_photos <= covered_photos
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
            quantity, photos, photo_id=None, note: str | None = None):
    fingerprint_fields = [action, requirement_id, photo_id, [photo[1] for photo in photos]]
    if note is not None:
        fingerprint_fields.append(note)
    digest = sha256(json.dumps(fingerprint_fields).encode()).hexdigest()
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
    if not db.scalar(select(User.id).join(UserRole, UserRole.user_id == User.id).where(
        User.id == actor.id, User.active, ~User.must_change_password, UserRole.role_code == "assembler",
    )):
        fail(403, "ASSEMBLY_TASK_FORBIDDEN")
    completed_evidence = task.status == "completed" and (
        action == "replace_photo" or (action == "evidence" and note is not None and not photos)
    )
    if not completed_evidence and order.status != "issued":
        fail(409, "ASSEMBLY_ORDER_NOT_ACTIVE")
    if not completed_evidence and task.status not in ACTIVE:
        fail(409, "ASSEMBLY_TASK_STATE")
    item = next(value for value in unit_tasks(db, unit.id) if value.id == task.id)
    if item.predecessor_ids and db.scalar(select(ExecutionTask.id).where(
            ExecutionTask.id.in_(item.predecessor_ids), ExecutionTask.status != "completed").limit(1)):
        fail(409, "ASSEMBLY_DEPENDENCY")
    existing = photo_rows(db, task_id) if photos or action == "finish" or photo_id is not None else []
    if photo_id is not None:
        original = next((row for row in existing if row[0].id == photo_id), None)
        if original is None:
            fail(409, "ASSEMBLY_PHOTO_CHANGED")
        requirement_id = original[1]
        existing.remove(original)
    if photos:
        hashes = [photo.sha256 for photo, _ in existing] + [photo[1] for photo in photos]
        if len(set(hashes)) != len(hashes):
            fail(422, "ASSEMBLY_PHOTO_DUPLICATE")
        if sum(target == requirement_id for _, target in existing) + len(photos) > 64:
            fail(422, "ASSEMBLY_PHOTO_LIMIT")
    requirement = None
    preserve_status = photo_id is not None or completed_evidence
    outcome = task.status if preserve_status else "in_progress"
    with localcontext() as ctx:
        ctx.prec = 1800
        if action in {"install", "finish"} or requirement_id is not None:
            amounts = allocations(db, unit_id)
            installed = installation_sums(db, unit_id)
        if requirement_id is not None:
            requirement = db.get(UnitMaterialRequirement, requirement_id)
            if requirement is None or requirement.unit_id != unit_id or (task_id, requirement_id) not in amounts:
                fail(422, "ASSEMBLY_PART_NOT_ALLOCATED")
        if action == "install":
            total_installed = sum(value for (_, req), value in installed.items() if req == requirement_id)
            if (quantity + installed.get((task_id, requirement_id), ZERO) > amounts[task_id, requirement_id]
                    or quantity + total_installed > requirement.effective_quantity):
                fail(409, "ASSEMBLY_OVER_QUANTITY")
        elif action == "evidence" and requirement_id is not None:
            if installed.get((task_id, requirement_id), ZERO) <= ZERO:
                fail(409, "ASSEMBLY_PART_NOT_INSTALLED")
        elif action == "finish":
            requirements = unit_requirements(db, unit_id)
            if frozen_gaps(requirements):
                fail(409, "ASSEMBLY_UNALLOCATED")
            if any(value != installed.get((task_id, req), ZERO) for (task, req), value in amounts.items() if task == task_id):
                fail(409, "ASSEMBLY_QUANTITY_INCOMPLETE")
            required_photos, covered_photos, operation_count = photo_status(db, item, existing)
            missing = required_photos - covered_photos
            if missing:
                labels = [f"{row.position_key} {row.snapshot.name}".strip() for row in requirements if row.id in missing]
                suffix = f" 等 {len(labels)} 个位置" if len(labels) > 5 else ""
                raise HTTPException(409, detail={"code": "ASSEMBLY_PART_PHOTOS_REQUIRED",
                    "message": f"请补拍装齐后的零件照片：{'、'.join(labels[:5])}{suffix}"})
            if operation_count + len(photos) < max(1, item.snapshot.min_photos):
                fail(409, "ASSEMBLY_PHOTOS_REQUIRED")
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
        if photo_id is not None:
            db.add(AssemblyPhotoChange(photo_id=photo_id, record_id=record.id))
        if not preserve_status:
            task.status = outcome
        db.flush()
        if not preserve_status:
            open_task = db.scalar(select(ExecutionTask.id).where(
                ExecutionTask.unit_id == unit_id, ExecutionTask.status != "completed").limit(1))
            unit.assembly_status = "in_progress" if open_task else "completed"
        log_event(db, actor.id, f"assembly.{action}", "execution_task", task_id, record_id=record.id,
            unit_id=unit_id, position=record.position_key, quantity=str(quantity) if quantity is not None else None,
              execution_round=record.execution_round, photo_count=len(photos), status=outcome,
              **({"has_note": True} if note is not None else {}),
              **({"previous_photo_id": photo_id} if photo_id is not None else {}))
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
