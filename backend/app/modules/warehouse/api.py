from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace
from typing import Annotated
from uuid import uuid4

from botocore.exceptions import BotoCoreError
from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from PIL import Image, UnidentifiedImageError
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.modules.audit.service import log_event
from app.modules.bom import storage
from app.modules.bom.api import stream_attachment
from app.modules.identity.models import User
from app.modules.identity.security import Db, fail, protect_write, require

from .models import SpareCategory, SpareStock
from .schemas import CategoryCreate, CategoryView, SpareInput, StockPage, StockView

router = APIRouter(prefix="/warehouse", tags=["库房管理"])
Manager = Annotated[User, Depends(require("warehouse.manage"))]
WRITE = [Depends(protect_write)]
PHOTO_MAX = 4 * 1024 * 1024
PHOTO_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def stock_view(row: SpareStock) -> StockView:
    view = StockView.model_validate(row)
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
        statement = statement.where(or_(SpareStock.name.icontains(term, autoescape=True),
                                        SpareStock.specification.icontains(term, autoescape=True)))
    if category_id is not None:
        statement = statement.where(SpareStock.category_id == category_id)
    if term := rack.strip():
        statement = statement.where(SpareStock.rack == term)
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    rows = db.scalars(statement.order_by(SpareStock.id.desc()).offset(offset).limit(limit))
    return StockPage(items=[stock_view(row) for row in rows], total=total or 0)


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
    if db.get(SpareCategory, body.category_id) is None:
        fail(422, "WAREHOUSE_CATEGORY_NOT_FOUND")
    if photo is not None and body.remove_photo:
        fail(422, "VALIDATION_ERROR")

    original_key, old_quantity = row.object_key, row.quantity
    image = read_image(photo) if photo is not None else None
    for key, value in body.model_dump(exclude={"revision", "remove_photo"}).items():
        setattr(row, key, value)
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
        event = "warehouse.spare_created" if spare_id is None else "warehouse.spare_updated"
        log_event(db, actor.id, event, "spare_stock", row.id, name=row.name, rack=row.rack,
                  level=row.level, slot=row.slot, quantity_before=old_quantity, quantity=row.quantity)
        db.flush()
        result = stock_view(row)
    except (BotoCoreError, storage.StorageUnavailable):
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


@router.get("/spares/{spare_id}/photo", response_class=StreamingResponse)
def spare_photo(spare_id: int, _: Manager, db: Db):
    row = stock_for(db, spare_id)
    if not row.object_key:
        fail(404, "BOM_OBJECT_NOT_FOUND")
    return stream_attachment(SimpleNamespace(
        object_key=row.object_key, content_type=row.content_type, size=row.size,
        kind="image", filename="spare-photo." + row.content_type.split("/")[1],
    ))
