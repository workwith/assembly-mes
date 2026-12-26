from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from typing import Annotated
from uuid import uuid4
from zoneinfo import ZoneInfo

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from PIL import Image, UnidentifiedImageError
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.modules.audit.models import AuditLog
from app.modules.audit.service import log_event
from app.modules.bom import storage
from app.modules.bom.api import stream_attachment
from app.modules.identity.models import User
from app.modules.identity.security import Db, fail, protect_write, require

from .ledger import append_document
from .models import StockCatalog, Arrival, ArrivalPhoto, SpareCategory, SpareStock
from .schemas import ArrivalFields, ArrivalInput, ArrivalPage, ArrivalView, CategoryCreate, CategoryView, SpareInput, StockDetail, StockPage, StockView

router = APIRouter(prefix="/warehouse", tags=["库房管理"])
Manager = Annotated[User, Depends(require("warehouse.manage"))]
WRITE = [Depends(protect_write)]
PHOTO_MAX = 4 * 1024 * 1024
PHOTO_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def stock_view(row: SpareStock, db: Db, catalogs: dict[int, StockCatalog] | None = None) -> StockView:
    view = StockView.model_validate(row)
    if row.catalog_id:
        catalog = catalogs[row.catalog_id] if catalogs is not None else db.get(StockCatalog, row.catalog_id)
        view.code, view.unit = catalog.code, catalog.unit
    if row.object_key:
        view.photo_url = f"/api/v1/warehouse/spares/{row.id}/photo?v={row.revision}"
    return view


@router.get("/categories", response_model=list[CategoryView])
def categories(_: Manager, db: Db):
    return list(db.scalars(select(SpareCategory).order_by(SpareCategory.name)))


@router.post("/categories", dependencies=WRITE, status_code=201, response_model=CategoryView)
def create_category(body: CategoryCreate, actor: Manager, db: Db):
    category = SpareCategory(name=body.name)
    db.add(category)
    try:
        db.flush()
    except IntegrityError:
        fail(409, "WAREHOUSE_CATEGORY_EXISTS")
    log_event(db, actor.id, "warehouse.category_created", "spare_category", category.id, name=category.name)
    result = CategoryView.model_validate(category)
    db.commit()
    return result


@router.get("/spares", response_model=StockPage)
def spares(_: Manager, db: Db, query: Annotated[str, Query(max_length=240)] = "",
           category_id: Annotated[int | None, Query(gt=0)] = None,
           rack: Annotated[str, Query(max_length=60)] = "",
           offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 30):
    statement = select(SpareStock)
    if term := query.strip():
        filters = [SpareStock.catalog_id.in_(select(StockCatalog.id).where(or_(
                       StockCatalog.code.icontains(term, autoescape=True),
                       StockCatalog.drawing.icontains(term, autoescape=True)))),
                   SpareStock.name.icontains(term, autoescape=True),
                   SpareStock.specification.icontains(term, autoescape=True)]
        if term == "未命名备件":
            filters.append(SpareStock.name == "")
        number = term.removeprefix("未命名备件").strip().lstrip("#")
        if number.isdecimal() and len(number) <= 10 and int(number) <= 2147483647:
            filters.append(SpareStock.id == int(number))
        statement = statement.where(or_(*filters))
    if category_id is not None:
        statement = statement.where(SpareStock.category_id == category_id)
    if term := rack.strip():
        statement = statement.where(SpareStock.rack == term)
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    rows = list(db.scalars(statement.order_by(SpareStock.id.desc()).offset(offset).limit(limit)))
    ids = {r.catalog_id for r in rows if r.catalog_id}
    catalogs = {c.id: c for c in db.scalars(select(StockCatalog).where(StockCatalog.id.in_(ids)))} if ids else {}
    return StockPage(items=[stock_view(row, db, catalogs) for row in rows], total=total or 0)


def read_image(photo: UploadFile):
    content = photo.file.read(PHOTO_MAX + 1)
    if len(content) > PHOTO_MAX:
        fail(413, "WAREHOUSE_PHOTO_LIMIT")
    try:
        with Image.open(BytesIO(content)) as image:
            content_type = PHOTO_TYPES.get(image.format)
            if not content_type or image.width * image.height > 32_000_000:
                fail(422, "WAREHOUSE_PHOTO_INVALID")
            image.verify()
        with Image.open(BytesIO(content)) as image:
            image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        fail(422, "WAREHOUSE_PHOTO_INVALID")
    return content, content_type


def stock_for(db: Db, spare_id: int, *, edit: bool = False):
    row = db.get(SpareStock, spare_id, with_for_update=True if edit else None)
    if row is None:
        fail(404, "WAREHOUSE_SPARE_NOT_FOUND")
    return row


def save_stock(db: Db, actor: User, payload: str, photo: UploadFile | None, spare_id: int | None = None):
    try:
        body = SpareInput.model_validate_json(payload)
    except ValidationError:
        fail(422, "VALIDATION_ERROR")
    row = stock_for(db, spare_id, edit=True) if spare_id is not None else SpareStock(revision=0)
    if spare_id is not None and body.revision != row.revision:
        fail(409, "WAREHOUSE_SPARE_STALE")
    if body.category_id is not None and db.get(SpareCategory, body.category_id) is None:
        fail(422, "WAREHOUSE_CATEGORY_NOT_FOUND")
    if photo is not None and body.remove_photo:
        fail(422, "VALIDATION_ERROR")

    if row.catalog_id and any(getattr(body, k) != getattr(row, k)
                              for k in body.model_fields_set & {"name", "specification", "rack", "level", "slot", "quantity", "category_id"}):
        fail(409, "STOCK_MANAGED")
    original_key, old_quantity = row.object_key, row.quantity
    image = read_image(photo) if photo is not None else None
    for key, value in body.model_dump(exclude_unset=spare_id is not None, exclude={"revision", "remove_photo", "adjustment_note"}).items():
        setattr(row, key, value)
    if not (row.name or row.specification or row.category_id or row.rack or row.level or row.slot
            or row.quantity or "quantity" in body.model_fields_set or image or (original_key and not body.remove_photo)):
        fail(422, "WAREHOUSE_EMPTY")
    row.revision += 1
    row.updated_at = datetime.now(UTC)
    if body.remove_photo:
        row.object_key, row.content_type, row.size = None, None, None
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        fail(409, "WAREHOUSE_SPARE_EXISTS")
    new_key = None
    try:
        if image is not None:
            content, content_type = image
            new_key = f"warehouse/spares/{row.id}/{uuid4().hex}"
            storage.ensure_bucket()
            storage.put(new_key, content, content_type)
            row.object_key, row.content_type, row.size = new_key, content_type, len(content)
        delta = row.quantity - (old_quantity or 0)
        if delta:
            append_document(db, actor, [(row, delta)], kind="adjust" if spare_id else "opening",
                            reason="备件余额调整" if spare_id else "新增备件期初", note=body.adjustment_note)
        event = "warehouse.spare_created" if spare_id is None else "warehouse.spare_updated"
        log_event(db, actor.id, event, "spare_stock", row.id, name=row.name, rack=row.rack,
                  level=row.level, slot=row.slot, quantity_before=str(old_quantity) if old_quantity is not None else None, quantity=str(row.quantity))
        db.flush()
        result = stock_view(row, db)
    except (BotoCoreError, ClientError, storage.StorageUnavailable):
        storage.remove([new_key] if new_key else [])
        fail(503, "BOM_STORAGE_UNAVAILABLE")
    except Exception:
        storage.remove([new_key] if new_key else [])
        raise
    db.commit()
    if original_key and (image is not None or body.remove_photo):
        storage.remove([original_key])
    return result


@router.post("/spares", dependencies=WRITE, status_code=201, response_model=StockView)
def create_spare(actor: Manager, db: Db, payload: Annotated[str, Form()],
                 photo: Annotated[UploadFile | None, File()] = None):
    return save_stock(db, actor, payload, photo)


@router.put("/spares/{spare_id}", dependencies=WRITE, response_model=StockView)
def update_spare(spare_id: int, actor: Manager, db: Db, payload: Annotated[str, Form()],
                 photo: Annotated[UploadFile | None, File()] = None):
    return save_stock(db, actor, payload, photo, spare_id)


@router.get("/spares/{spare_id}", response_model=StockDetail)
def spare_detail(spare_id: int, _: Manager, db: Db):
    row = stock_for(db, spare_id)
    category = db.get(SpareCategory, row.category_id) if row.category_id else None
    creation = db.execute(
        select(AuditLog.created_at, User.display_name)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.target_type == "spare_stock", AuditLog.target_id == row.id,
               AuditLog.action == "warehouse.spare_created")
        .order_by(AuditLog.id).limit(1)
    ).first()
    return StockDetail(**stock_view(row, db).model_dump(), category_name=category.name if category else None,
                       created_at=creation.created_at if creation else None,
                       operator_name=creation.display_name if creation else None)


@router.get("/spares/{spare_id}/photo", response_class=StreamingResponse)
def spare_photo(spare_id: int, _: Manager, db: Db):
    row = stock_for(db, spare_id)
    if not row.object_key:
        fail(404, "BOM_OBJECT_NOT_FOUND")
    return stream_attachment(SimpleNamespace(
        object_key=row.object_key, content_type=row.content_type, size=row.size,
        kind="image", filename="spare-photo." + row.content_type.split("/")[1],
    ))


def arrival_views(db: Db, rows: list[Arrival]) -> list[ArrivalView]:
    if not rows:
        return []
    urls = defaultdict(list)
    for photo in db.scalars(select(ArrivalPhoto).where(
        ArrivalPhoto.arrival_id.in_([row.id for row in rows])
    ).order_by(ArrivalPhoto.id)):
        urls[photo.arrival_id].append(f"/api/v1/warehouse/arrivals/{photo.arrival_id}/photos/{photo.id}")
    return [
        ArrivalView(**ArrivalFields.model_validate(row, from_attributes=True).model_dump(),
                    id=row.id, operator_id=row.operator_id, operator_name=row.operator_name,
                    created_at=row.created_at, photo_urls=urls[row.id])
        for row in rows
    ]


@router.get("/arrivals", response_model=ArrivalPage)
def arrivals(_: Manager, db: Db, query: Annotated[str, Query(max_length=240)] = "",
             from_date: date | None = None, to_date: date | None = None,
             offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 30):
    statement = select(Arrival)
    if term := query.strip():
        statement = statement.where(or_(*(column.icontains(term, autoescape=True) for column in (
            Arrival.name, Arrival.specification, Arrival.supplier, Arrival.tracking_number, Arrival.operator_name,
        ))))
    if from_date and to_date and from_date > to_date:
        fail(422, "AUDIT_INVALID_DATES")
    tz = ZoneInfo("Asia/Shanghai")
    if from_date:
        statement = statement.where(Arrival.created_at >= datetime.combine(from_date, time.min, tz))
    if to_date and to_date < date.max:
        statement = statement.where(Arrival.created_at < datetime.combine(to_date + timedelta(days=1), time.min, tz))
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    rows = db.scalars(statement.order_by(Arrival.created_at.desc(), Arrival.id.desc()).offset(offset).limit(limit))
    return ArrivalPage(items=arrival_views(db, list(rows)), total=total or 0)


@router.post("/arrivals", dependencies=WRITE, status_code=201, response_model=ArrivalView)
def register_arrival(actor: Manager, db: Db, payload: Annotated[str, Form()],
                     photos: Annotated[list[UploadFile] | None, File()] = None):
    try:
        body = ArrivalInput.model_validate_json(payload)
    except ValidationError:
        fail(422, "VALIDATION_ERROR")
    if photos and len(photos) > 6:
        fail(422, "WAREHOUSE_PHOTO_COUNT")
    images = [read_image(photo) for photo in photos or []]
    digest = sha256(body.model_dump_json().encode())
    for content, _ in images:
        digest.update(sha256(content).digest())
    key = str(body.request_key)
    statement = insert(Arrival).values(
        **body.model_dump(exclude={"request_key"}), operator_id=actor.id, operator_name=actor.display_name,
        request_key=key, fingerprint=digest.hexdigest(),
    ).on_conflict_do_nothing(constraint="uq_arrival_request").returning(Arrival)
    row = db.scalar(statement)
    if row is None:
        previous = db.scalars(select(Arrival).where(
            Arrival.operator_id == actor.id, Arrival.request_key == key,
        )).one()
        if previous.fingerprint != digest.hexdigest():
            fail(409, "WAREHOUSE_REQUEST_CHANGED")
        return arrival_views(db, [previous])[0]

    keys = []
    try:
        if images:
            storage.ensure_bucket()
        for content, content_type in images:
            path = f"warehouse/arrivals/{row.id}/{uuid4().hex}"
            keys.append(path)
            storage.put(path, content, content_type)
            db.add(ArrivalPhoto(arrival_id=row.id, object_key=path, content_type=content_type, size=len(content)))
        log_event(db, actor.id, "warehouse.arrival_created", "warehouse_arrival", row.id,
                  name=row.name, photos=len(images))
        db.flush()
        result = arrival_views(db, [row])[0]
    except (BotoCoreError, ClientError, storage.StorageUnavailable):
        storage.remove(keys)
        fail(503, "BOM_STORAGE_UNAVAILABLE")
    except Exception:
        storage.remove(keys)
        raise
    db.commit()
    return result


@router.get("/arrivals/{arrival_id}/photos/{photo_id}", response_class=StreamingResponse)
def arrival_photo(arrival_id: int, photo_id: int, _: Manager, db: Db):
    photo = db.get(ArrivalPhoto, photo_id)
    if photo is None or photo.arrival_id != arrival_id:
        fail(404, "BOM_OBJECT_NOT_FOUND")
    return stream_attachment(SimpleNamespace(
        object_key=photo.object_key, content_type=photo.content_type, size=photo.size,
        kind="image", filename="arrival." + photo.content_type.split("/")[1],
    ))
