from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.modules.audit.service import log_event
from app.modules.bom.models import BomItem, BomVersion, Material
from app.modules.identity.security import Db, fail
from .api import Manager, WRITE, stock_for, stock_view
from .ledger import append_document, validate_balance
from .models import SpareCategory, SpareStock, StockCatalog, StockDocument, StockLine
from .schemas import CatalogInput, LocationInput, Movement

router = APIRouter(prefix="/warehouse", tags=["物料与出入库"])


@router.get("/materials/source")
def sources(_: Manager, db: Db, query: str = Query(min_length=1, max_length=160)):
    statement = (select(Material.id, Material.name, Material.code, Material.specification, Material.unit)
                 .join(BomItem, BomItem.material_id == Material.id).join(BomVersion, BomVersion.id == BomItem.version_id)
                 .where(BomVersion.status == "published", or_(Material.name.icontains(query, autoescape=True),
                        Material.code.icontains(query, autoescape=True)))
                 .distinct().order_by(Material.id.desc()).limit(50))
    return db.execute(statement).mappings().all()


@router.get("/materials")
def materials(_: Manager, db: Db, query: str = Query("", max_length=240), offset: int = Query(0, ge=0)):
    statement = select(StockCatalog)
    if query.strip():
        statement = statement.where(or_(*(col.icontains(query.strip(), autoescape=True) for col in (
            StockCatalog.code, StockCatalog.name, StockCatalog.specification, StockCatalog.drawing))))
    items = list(db.scalars(statement.order_by(StockCatalog.id.desc()).offset(offset).limit(51)))
    locations = {m.id: [] for m in items[:50]}
    for row in db.scalars(select(SpareStock).where(SpareStock.catalog_id.in_(locations.keys())).order_by(SpareStock.id)):
        locations[row.catalog_id].append(stock_view(row, db))
    return {"more": len(items) > 50, "items": [
        dict(id=m.id, **CatalogInput.model_validate(m, from_attributes=True).model_dump(),
             locations=locations[m.id], total=format(sum(Decimal(str(s.quantity)) for s in locations[m.id]), 'f'))
        for m in items[:50]]}


@router.post("/materials", dependencies=WRITE, status_code=201)
def create_material(body: CatalogInput, actor: Manager, db: Db):
    if body.category_id and not db.get(SpareCategory, body.category_id):
        fail(422, "WAREHOUSE_CATEGORY_NOT_FOUND")
    if body.material_id:
        source = db.scalar(select(Material).join(BomItem).join(BomVersion).where(
            Material.id == body.material_id, BomVersion.status == "published"))
        if not source or source.unit != body.unit:
            fail(422, "MATERIAL_SOURCE")
    entry = StockCatalog(**body.model_dump())
    entry.code = body.code.upper() or "MAT-" + uuid4().hex[:12].upper()
    if len(entry.code) > 80:
        fail(422, "VALIDATION_ERROR")
    db.add(entry)
    try:
        db.flush()
    except IntegrityError:
        fail(409, "MATERIAL_EXISTS")
    log_event(db, actor.id, "warehouse.material", "stock_catalog", entry.id, code=entry.code)
    result = {"id": entry.id, "code": entry.code}
    db.commit()
    return result


@router.post("/materials/{catalog_id}/locations", dependencies=WRITE, status_code=201)
def add_location(catalog_id: int, body: LocationInput, actor: Manager, db: Db):
    entry = db.get(StockCatalog, catalog_id)
    if not entry:
        fail(404, "MATERIAL_MISSING")
    if body.stock_id:
        row = stock_for(db, body.stock_id, edit=True)
        if row.catalog_id or row.revision != body.revision:
            fail(409, "WAREHOUSE_SPARE_STALE")
        if (row.name and row.name != entry.name or row.specification and row.specification != entry.specification
                or row.quantity and entry.unit != "件"):
            fail(409, "LOCATION_MISMATCH")
    else:
        if not body.rack:
            fail(422, "LOCATION_REQUIRED")
        row = SpareStock(rack=body.rack, level=body.level, slot=body.slot, revision=0, quantity=Decimal(0))
    row.catalog_id = entry.id
    row.name, row.specification = entry.name, entry.specification
    row.category_id = entry.category_id or row.category_id
    row.revision += 1
    row.updated_at = datetime.now(UTC)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        fail(409, "WAREHOUSE_SPARE_EXISTS")
    log_event(db, actor.id, "warehouse.location", "spare_stock", row.id, code=entry.code, linked=bool(body.stock_id))
    result = stock_view(row, db)
    db.commit()
    return result


def document_view(doc: StockDocument, lines: list[StockLine]) -> dict:
    prefix = {"in": "RK", "out": "CK", "adjust": "TZ", "opening": "QC"}[doc.kind]
    return dict(id=doc.id, number=f"{prefix}-{doc.id:08d}", kind=doc.kind, reason=doc.reason,
                reference=doc.reference, note=doc.note, operator=doc.operator_name, time=doc.created_at,
                lines=[dict(stock_id=line.stock_id, name=line.name, code=line.code, specification=line.specification,
                            location=line.location, unit=line.unit, delta=format(line.delta.normalize(), "f"),
                            before=format((line.balance - line.delta).normalize(), "f"),
                            balance=format(line.balance.normalize(), "f")) for line in lines])


def documents(db: Db, docs: list[StockDocument]) -> list[dict]:
    groups = {doc.id: [] for doc in docs}
    for line in db.scalars(select(StockLine).where(StockLine.document_id.in_(groups.keys())).order_by(StockLine.stock_id)):
        groups[line.document_id].append(line)
    return [document_view(doc, groups[doc.id]) for doc in docs]


@router.get("/documents")
def history(_: Manager, db: Db, query: str = Query("", max_length=240), kind: str = "",
            before: int | None = Query(None, gt=0), stock_id: int | None = Query(None, gt=0)):
    stmt = select(StockDocument)
    if before:
        stmt = stmt.where(StockDocument.id < before)
    if kind:
        stmt = stmt.where(StockDocument.kind == kind)
    if stock_id:
        stmt = stmt.where(StockDocument.id.in_(select(StockLine.document_id).where(StockLine.stock_id == stock_id)))
    if term := query.strip():
        matched = select(StockLine.document_id).where(or_(*(col.icontains(term, autoescape=True) for col in (
            StockLine.code, StockLine.name, StockLine.specification, StockLine.location))))
        filters = [StockDocument.id.in_(matched), *(col.icontains(term, autoescape=True) for col in (
            StockDocument.operator_name, StockDocument.reason, StockDocument.reference, StockDocument.note))]
        number = term.split("-")[-1]
        if number.isdecimal() and len(number) <= 10:
            filters.append(StockDocument.id == int(number))
        stmt = stmt.where(or_(*filters))
    records = list(db.scalars(stmt.order_by(StockDocument.id.desc()).limit(31)))
    return {"items": documents(db, records[:30]), "more": len(records) > 30}


@router.post("/documents", dependencies=WRITE, status_code=201)
def post_document(body: Movement, actor: Manager, db: Db):
    key = str(body.request_key)
    fingerprint = sha256(body.model_dump_json().encode()).hexdigest()
    db.execute(select(func.pg_advisory_xact_lock(int.from_bytes(body.request_key.bytes[:8], signed=True))))
    previous = db.scalar(select(StockDocument).filter_by(operator_id=actor.id, request_key=key))
    if previous:
        if previous.fingerprint != fingerprint:
            fail(409, "WAREHOUSE_REQUEST_CHANGED")
        return documents(db, [previous])[0]
    requested = {line.stock_id: line for line in body.lines}
    if len(requested) != len(body.lines):
        fail(422, "DUPLICATE_STOCK")
    # Always lock by stock id, including documents entered in reverse order.
    stocks = list(db.scalars(select(SpareStock).where(SpareStock.id.in_(requested.keys()))
                             .order_by(SpareStock.id).with_for_update()))
    if len(stocks) != len(requested):
        fail(404, "WAREHOUSE_SPARE_NOT_FOUND")
    changes = []
    for row in stocks:
        line = requested[row.id]
        if line.revision != row.revision:
            fail(409, "WAREHOUSE_SPARE_STALE")
        delta = line.quantity if body.kind == "in" else -line.quantity
        validate_balance(row.quantity + delta)
        row.quantity += delta
        row.revision += 1
        row.updated_at = datetime.now(UTC)
        changes.append((row, delta))
    doc = append_document(db, actor, changes, kind=body.kind, reason=body.reason,
                          reference=body.reference, note=body.note, request_key=key, fingerprint=fingerprint)
    result = documents(db, [doc])[0]
    db.commit()
    return result
