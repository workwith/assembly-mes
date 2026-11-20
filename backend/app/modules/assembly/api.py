from decimal import Decimal, localcontext
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.modules.audit.service import log_event
from app.modules.bom.api import stream_attachment
from app.modules.identity.security import Db, fail, permissions
from app.modules.production.api import Approver, Worker, WRITE, get_unit, requirement_for
from app.modules.production.models import ExecutionTask, ProductionUnit

from .models import AssemblyAllocation, AssemblyPhoto, AssemblyRecord
from .schemas import Action, AllocationInput, AssemblyTaskView, Receipt, ScanView, TaskListItem
from .service import ACTIVE, can_view_unit, get_task_view, lookup_unit, perform, read_photos, receipt_query, task_for, task_items

router = APIRouter(prefix="/assembly", tags=["现场装配"])


@router.get("/devices/resolve", response_model=ScanView)
def resolve_device(actor: Worker, db: Db, identifier: Annotated[str, Query(min_length=1, max_length=100)]):
    unit = lookup_unit(db, identifier.strip())
    grants = permissions(db, actor)
    if not can_view_unit(db, actor, unit, grants):
        fail(404, "UNIT_NOT_FOUND")
    order, unit = get_unit(db, unit.id)
    device, tasks = task_items(db, order, unit, actor, grants)
    return ScanView(device=device, tasks=tasks)


@router.get("/my-tasks", response_model=list[TaskListItem])
def my_tasks(actor: Worker, db: Db, after: Annotated[int, Query(ge=0)] = 0):
    grants = permissions(db, actor)
    visible = ExecutionTask.assigned_user_id == actor.id
    if "inspection.perform" in grants:
        visible |= ExecutionTask.status == "awaiting_inspection"
    rows = list(db.execute(select(ExecutionTask.id, ExecutionTask.unit_id).where(
        visible, ExecutionTask.id > after,
    ).order_by(ExecutionTask.id).limit(50)))
    cached = {}
    result = []
    for task_id, unit_id in rows:
        if unit_id not in cached:
            order, unit = get_unit(db, unit_id)
            cached[unit_id] = {item.task.id: item for item in task_items(db, order, unit, actor, grants)[1]}
        result.append(cached[unit_id][task_id])
    return result


@router.get("/devices/{unit_id}/tasks/{task_id}", response_model=AssemblyTaskView)
def detail(unit_id: int, task_id: int, actor: Worker, db: Db):
    order, unit = get_unit(db, unit_id)
    grants = permissions(db, actor)
    if not can_view_unit(db, actor, unit, grants):
        fail(404, "UNIT_NOT_FOUND")
    return get_task_view(db, order, unit, task_id, actor, grants)


@router.post("/devices/{unit_id}/tasks/{task_id}/commands", response_model=Receipt, dependencies=WRITE)
def command(unit_id: int, task_id: int, actor: Worker, db: Db,
    request_key: Annotated[UUID, Form()], action: Annotated[Action, Form()],
    requirement_id: Annotated[int | None, Form(gt=0)] = None,
    quantity: Annotated[Decimal | None, Form(gt=0, max_digits=1600, decimal_places=384)] = None,
    note: Annotated[str | None, Form(max_length=2000)] = None,
    photos: Annotated[list[UploadFile] | None, File()] = None,
):
    note = note.strip() if note else None
    if action == "install":
        if requirement_id is None or quantity is None or note:
            fail(422, "ASSEMBLY_COMMAND_INVALID")
    elif requirement_id is not None or quantity is not None:
        fail(422, "ASSEMBLY_COMMAND_INVALID")
    if ((action == "inspect" and (not note or photos))
            or (action == "evidence" and not photos)
            or (action != "inspect" and note)):
        fail(422, "ASSEMBLY_COMMAND_INVALID")
    return perform(db, unit_id, task_id, actor, request_key=request_key, action=action,
                   requirement_id=requirement_id, quantity=quantity, note=note, photos=read_photos(photos or []))


@router.get("/devices/{unit_id}/tasks/{task_id}/commands/{request_key}", response_model=Receipt)
def receipt(unit_id: int, task_id: int, request_key: UUID, actor: Worker, db: Db):
    prior = db.scalar(receipt_query(task_id, request_key).where(
        AssemblyRecord.actor_id == actor.id, AssemblyRecord.unit_id == unit_id,
    ))
    if prior is None:
        fail(404, "ASSEMBLY_RECEIPT_NOT_FOUND")
    return Receipt.model_validate(prior)


@router.get("/devices/{unit_id}/tasks/{task_id}/photos/{photo_id}", response_class=StreamingResponse)
def photo(unit_id: int, task_id: int, photo_id: int, actor: Worker, db: Db):
    _, unit = get_unit(db, unit_id)
    if not can_view_unit(db, actor, unit, permissions(db, actor)):
        fail(404, "UNIT_NOT_FOUND")
    saved = db.scalar(select(AssemblyPhoto).join(AssemblyRecord, AssemblyRecord.id == AssemblyPhoto.record_id).where(
        AssemblyPhoto.id == photo_id, AssemblyRecord.unit_id == unit_id, AssemblyRecord.task_id == task_id,
    ))
    if not saved:
        fail(404, "ASSEMBLY_PHOTO_NOT_FOUND")
    return stream_attachment(saved)


@router.post("/devices/{unit_id}/allocations", status_code=201, dependencies=WRITE)
def allocate_configuration(unit_id: int, body: AllocationInput, actor: Approver, db: Db):
    order, _ = get_unit(db, unit_id, edit=True)
    if order.status != "paused":
        fail(409, "CONFIG_REQUIRES_PAUSE")
    task = task_for(db, unit_id, body.task_id)
    if task.status not in ACTIVE:
        fail(409, "ASSEMBLY_TASK_STATE")
    requirement = requirement_for(db, unit_id, body.requirement_id, edit=True)
    allocated = db.scalar(select(func.sum(AssemblyAllocation.quantity)).where(
        AssemblyAllocation.unit_id == unit_id, AssemblyAllocation.requirement_id == requirement.id,
    )) or Decimal(0)
    with localcontext() as context:
        context.prec = 1800
        if body.quantity <= 0 or body.quantity > requirement.effective_quantity - requirement.base_quantity - allocated:
            fail(422, "ASSEMBLY_ALLOCATION_INVALID")
    row = AssemblyAllocation(unit_id=unit_id, task_id=task.id, requirement_id=requirement.id, quantity=body.quantity,
                             reason=body.reason, actor_id=actor.id)
    db.add(row)
    db.flush()
    log_event(db, actor.id, "assembly.allocate", "execution_task", task.id, allocation_id=row.id, unit_id=unit_id,
              position=requirement.position_key, quantity=str(body.quantity), reason=body.reason)
    result = {"id": row.id}
    db.commit()
    return result
