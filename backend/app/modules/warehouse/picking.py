"""Derive picking lists from issued requirements. Only movements are persisted."""
from collections import defaultdict
from decimal import Decimal, localcontext
from hashlib import sha256
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, Form, UploadFile
from sqlalchemy import func, select

from app.modules.audit.service import log_event
from app.modules.bom import storage
from app.modules.bom.api import stream_attachment
from app.modules.bom.models import Attachment, BomItem, BomItemMedia, BomVersion
from app.modules.identity.models import User
from app.modules.identity.security import CurrentUser, Db, fail, is_assembler, permissions, protect_write
from app.modules.production.models import ProductionUnit, UnitMaterialRequirement as Requirement, WorkOrder
from .api import read_image
from .models import PickRecord

router = APIRouter(prefix="/warehouse/picking", tags=["领料管理"])


def picker(actor: CurrentUser, db: Db) -> User:
    if not is_assembler(actor) and "warehouse.manage" not in permissions(db, actor):
        fail(403, "FORBIDDEN")
    return actor


Picker = Annotated[User, Depends(picker)]


def partners(db: Db, actor: User) -> list[dict]:
    roles = set()
    if is_assembler(actor):
        roles.add("warehouse")
    if "warehouse.manage" in permissions(db, actor):
        roles.add("assembler")
    people = db.scalars(select(User).where(User.active, User.id != actor.id).order_by(User.id))
    return [{"id": u.id, "name": f"{u.display_name} ({u.username})"} for u in people
            if any(role.code in roles for role in u.roles)]


@router.get("")
def options(actor: Picker, db: Db):
    orders = db.scalars(select(WorkOrder).where(WorkOrder.status != "draft").order_by(WorkOrder.id.desc()))
    return {"partners": partners(db, actor), "orders": [
        {"id": o.id, "name": f"{o.code} · {o.name}", "status": o.status} for o in orders
    ]}


def lines_for(db: Db, order_id: int, unit_id: int | None = None) -> list[dict]:
    mapping = db.scalar(select(BomVersion.mapping).join(WorkOrder, WorkOrder.bom_version_id == BomVersion.id)
                        .where(WorkOrder.id == order_id)) or {}
    units = select(ProductionUnit.id).where(ProductionUnit.work_order_id == order_id)
    if unit_id is not None:
        units = units.where(ProductionUnit.id == unit_id)
    records = defaultdict(list)
    people = dict(db.execute(select(User.id, User.display_name)).all())
    for event in db.scalars(select(PickRecord).join(Requirement)
                            .where(Requirement.unit_id.in_(units)).order_by(PickRecord.id)):
        records[event.requirement_id].append(event)
    rows = db.execute(select(Requirement, ProductionUnit.serial_no, BomItem)
                      .join(ProductionUnit, ProductionUnit.id == Requirement.unit_id)
                      .join(BomItem, BomItem.id == Requirement.bom_item_id)
                      .where(Requirement.unit_id.in_(units))
                      .order_by(ProductionUnit.ordinal, BomItem.source_row)).all()
    parents = {b.id: b.parent_id for _, _, b in rows}
    branches = set(parents.values())
    used, blocked = set(), set()
    for req, _, node in rows:
        if records[req.id]:
            used.add((req.unit_id, node.id))
            parent = node.parent_id
            while parent:
                blocked.add((req.unit_id, parent))
                parent = parents[parent]
    result = []
    for req, serial, node in rows:
        parent = node.parent_id
        while parent and (req.unit_id, parent) not in used:
            parent = parents[parent]
        if parent or (req.unit_id, node.id) in blocked or (node.parent_id is None and node.id in branches):
            continue
        events = records[req.id]
        if not events and not req.effective_quantity:
            continue
        picked = shortage = Decimal(0)
        history = []
        for event in events:
            if event.kind == "pick":
                picked += event.quantity
                shortage = max(Decimal(0), shortage - event.quantity)
            else:
                shortage = event.quantity
            history.append(dict(id=event.id, actor=people[event.actor_id], partner=people[event.partner_id],
                                time=event.created_at, kind=event.kind, quantity=str(event.quantity), note=event.note,
                                photo=f"/api/v1/warehouse/picking/photos/{event.id}" if event.object_key else None))
        remaining = req.effective_quantity - picked
        cells = node.source_cells
        config = cells.get("AG", "").strip()
        # Old imports can share a material id despite unrelated filename fragments.
        identity = (node.material_id, node.specification, node.material_grade, node.unit, config,
                    (cells.get("T") or cells.get("H")) if not mapping.get("craftsman") else None,
                    node.id in branches)
        spec = node.specification
        if config and not mapping.get("craftsman"):
            spec = " · ".join(filter(None, (config, spec)))
        media = next((m for m in req.snapshot.get("media", []) if m["kind"] == "image"), None)
        result.append(dict(id=req.id, device=serial, position=node.position_key,
                           group=sha256(repr(identity).encode()).hexdigest(), code=node.code, name=node.name or cells.get("H"),
                           spec=spec, config=config, grade=node.material_grade, unit=node.unit,
                           required=str(req.effective_quantity), picked=str(picked), remaining=str(remaining),
                           shortage=str(max(Decimal(0), min(shortage, remaining))), history=history,
                           option=node.id in branches and not events, whole=node.id in branches,
                           image=f"/api/v1/warehouse/picking/images/{req.id}" if media else None))
    return result


@router.get("/orders/{order_id}")
def listing(order_id: int, actor: Picker, db: Db, unit_id: int | None = None):
    with localcontext() as ctx:
        ctx.prec = 1800
        return lines_for(db, order_id, unit_id)


@router.get("/images/{requirement_id}")
def image(requirement_id: int, actor: Picker, db: Db):
    item = db.scalar(select(Attachment).join(BomItemMedia, BomItemMedia.attachment_id == Attachment.id)
                     .join(Requirement, Requirement.bom_item_id == BomItemMedia.item_id)
                     .where(Requirement.id == requirement_id, Attachment.kind == "image")
                     .order_by(BomItemMedia.ordinal))
    if not item:
        fail(404, "BOM_OBJECT_NOT_FOUND")
    return stream_attachment(item)


@router.get("/photos/{record_id}")
def photo_content(record_id: int, actor: Picker, db: Db):
    record = db.get(PickRecord, record_id)
    if not record or not record.object_key:
        fail(404, "BOM_OBJECT_NOT_FOUND")
    return stream_attachment(SimpleNamespace(object_key=record.object_key, size=record.size,
        content_type=record.content_type, filename="pick." + record.content_type.split("/")[1], kind="image"))


@router.post("/records", dependencies=[Depends(protect_write)])
def register(actor: Picker, db: Db, requirement_id: Annotated[int, Form()], partner_id: Annotated[int, Form()],
             request_key: Annotated[UUID, Form()], kind: Annotated[Literal["pick", "short"], Form()],
             quantity: Annotated[Decimal, Form(gt=0, max_digits=36, decimal_places=6)],
             note: Annotated[str, Form(max_length=500)] = "", photo: UploadFile | None = None):
    content, mime = read_image(photo) if photo else (b"", None)
    fingerprint = sha256(repr((requirement_id, partner_id, kind, str(quantity), note, sha256(content).hexdigest())).encode()).hexdigest()
    # Serialize the same submission key even across different orders.
    db.execute(select(func.pg_advisory_xact_lock(int.from_bytes(request_key.bytes[:8], signed=True))))
    order = db.scalar(select(WorkOrder).join(ProductionUnit).join(Requirement)
                      .where(Requirement.id == requirement_id).with_for_update(of=WorkOrder))
    if not order:
        fail(404, "ORDER_NOT_FOUND")
    unit = db.scalar(select(ProductionUnit).join(Requirement).where(Requirement.id == requirement_id)
                     .with_for_update(of=ProductionUnit))
    previous = db.scalar(select(PickRecord).filter_by(actor_id=actor.id, request_key=str(request_key)))
    if previous:
        if previous.fingerprint != fingerprint:
            fail(409, "PICK_CONFLICT")
        return {"id": previous.id}
    if order.status != "issued":
        fail(409, "ORDER_INVALID_STATE")
    if partner_id not in {p["id"] for p in partners(db, actor)}:
        fail(422, "PICK_PARTNER")
    with localcontext() as ctx:
        ctx.prec = 1800
        line = next((r for r in lines_for(db, order.id, unit.id) if r["id"] == requirement_id), None)
        if not line or quantity > Decimal(line["remaining"]):
            fail(409, "PICK_CONFLICT")
    key = f"picking/{uuid4()}" if photo else None
    event = PickRecord(requirement_id=requirement_id, actor_id=actor.id, partner_id=partner_id,
                       request_key=str(request_key), fingerprint=fingerprint, kind=kind, quantity=quantity,
                       note=note, object_key=key, content_type=mime, size=len(content) if photo else None)
    db.add(event)
    db.flush()
    event_id = event.id
    log_event(db, actor.id, "warehouse." + kind, "pick_record", event_id, requirement_id=requirement_id,
              partner_id=partner_id, quantity=str(quantity), order_id=order.id, unit_id=unit.id)
    if key:
        try:
            storage.ensure_bucket()
            storage.put(key, content, mime)
        except (BotoCoreError, ClientError, storage.StorageUnavailable):
            fail(503, "BOM_STORAGE_UNAVAILABLE")
    db.commit()
    return {"id": event_id}
