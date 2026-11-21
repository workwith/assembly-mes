from datetime import UTC, datetime
from decimal import Decimal
from pathlib import PurePosixPath
from typing import Annotated, Protocol
from urllib.parse import quote

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.modules.audit.service import log_event
from app.modules.identity.models import User
from app.modules.identity.security import Db, fail, permissions, protect_write, require

from . import storage
from .importer import parse_import
from .models import Attachment, BomItem, BomItemMedia, BomVersion, ProductModel
from .schemas import (
    Mapping, MediaView, ModelInput, NodeDetail, NodeView, ProductView, Text, VersionView,
    WorkbookPreview, WorkbookPreviewRow,
)
from .service import EXCEL_TYPES, store_draft
from .workbook import MAX_UPLOAD, WorkbookError, open_workbook

router = APIRouter(prefix="/bom", tags=["BOM"])
Reader = Annotated[User, Depends(require("bom.read"))]
Manager = Annotated[User, Depends(require("bom.manage"))]
Upload = Annotated[UploadFile, File()]
WRITE = [Depends(protect_write)]


def error(status: int, code: str, message: str):
    raise HTTPException(status, detail={"code": code, "message": message})


def read_upload(upload: UploadFile) -> tuple[str, str, bytes]:
    name = PurePosixPath((upload.filename or "").replace("\\", "/")).name
    extension = PurePosixPath(name).suffix.lower()
    if extension not in EXCEL_TYPES:
        error(422, "WORKBOOK_FORMAT", "请选择 .xlsx 或 .xlsm 文件。")
    content = upload.file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        error(413, "WORKBOOK_TOO_LARGE", "工作簿最大为 50 MiB。")
    return name, extension, content


def product_view(product: ProductModel):
    return ProductView(id=product.id, code=product.code, name=product.name)


def version_view(version: BomVersion):
    return VersionView.model_validate(version, from_attributes=True)


def get_version(db: Db, user: User, version_id: int, *, write: bool = False):
    version = db.get(BomVersion, version_id, with_for_update=write)
    manager = "bom.manage" in permissions(db, user)
    if version is None or (version.status == "draft" and not manager):
        fail(404, "BOM_VERSION_NOT_FOUND")
    return version, manager


@router.get("/models", response_model=list[ProductView])
def list_models(actor: Reader, db: Db):
    query = select(ProductModel).order_by(ProductModel.code)
    if "bom.manage" not in permissions(db, actor):
        query = query.where(select(BomVersion.id).where(
            BomVersion.product_model_id == ProductModel.id, BomVersion.status == "published",
        ).exists())
    return [product_view(model) for model in db.scalars(query)]


@router.post("/models", response_model=ProductView, status_code=201, dependencies=WRITE)
def create_model(body: ModelInput, actor: Manager, db: Db):
    model = ProductModel(code=body.code, name=body.name)
    db.add(model)
    try:
        db.flush()
    except IntegrityError:
        fail(409, "BOM_MODEL_EXISTS")
    result = product_view(model)
    log_event(db, actor.id, "bom.model_created", "product_model", model.id, code=model.code)
    db.commit()
    return result


@router.post("/workbooks/inspect", response_model=WorkbookPreview, dependencies=WRITE)
def inspect_workbook(
    file: Upload, _: Manager, header_row: Annotated[int, Form(ge=1)] = 1,
    sheet: Annotated[str | None, Form()] = None,
):
    _, _, content = read_upload(file)
    try:
        with open_workbook(content) as book:
            name = sheet or next(iter(book.sheets))
            if name not in book.sheets:
                raise WorkbookError("未找到指定工作表。")
            grid = book.grid(book.xml(book.sheets[name]))
            headers = grid.get(header_row, {})
            all_columns = {column for cells in grid.values() for column in cells}
            samples = []
            for row, cells in sorted(grid.items()):
                if row <= header_row or not any(cell.value.strip() for cell in cells.values()):
                    continue
                values = {key: cells[key].value.strip() if key in cells else "" for key in ("S", "R", "AF")}
                samples.append(WorkbookPreviewRow(row=row, name=values["S"], code=values["R"], material_grade=values["AF"]))
                if len(samples) == 5:
                    break
            return WorkbookPreview(
                sheets=list(book.sheets), selected_sheet=name, identity_sample=samples,
                columns={col: headers[col].value if col in headers else ""
                         for col in sorted(all_columns, key=lambda col: (len(col), col))},
            )
    except WorkbookError as exc:
        error(422, "WORKBOOK_INVALID", str(exc))


@router.get("/models/{model_id}/versions", response_model=list[VersionView])
def list_versions(model_id: int, actor: Reader, db: Db):
    query = select(BomVersion).where(BomVersion.product_model_id == model_id)
    manager = "bom.manage" in permissions(db, actor)
    if not manager:
        query = query.where(BomVersion.status == "published")
    results = []
    for version in db.scalars(query.order_by(BomVersion.id.desc())):
        result = version_view(version)
        if not manager:
            result.report.issues = []
        results.append(result)
    return results


@router.post("/versions/import", response_model=VersionView, status_code=201, dependencies=WRITE)
def import_version(
    file: Upload, actor: Manager, db: Db, model_id: Annotated[int, Form(gt=0)],
    version_code: Annotated[Text, Form()], configuration: Annotated[str, Form()],
):
    try:
        mapping = Mapping.model_validate_json(configuration)
    except ValidationError as exc:
        paths = ", ".join(".".join(map(str, item["loc"])) or "mapping" for item in exc.errors())
        error(422, "BOM_MAPPING_INVALID", f"请检查导入映射字段：{paths}")
    if db.get(ProductModel, model_id) is None:
        fail(404, "BOM_MODEL_NOT_FOUND")
    filename, extension, content = read_upload(file)
    try:
        parsed = parse_import(content, mapping)
    except WorkbookError as exc:
        error(422, "WORKBOOK_INVALID", str(exc))
    version = BomVersion(
        product_model_id=model_id, version_code=version_code, status="draft",
        source_filename=filename, mapping=mapping.model_dump(mode="json"),
        report=parsed.report.model_dump(mode="json"), created_by=actor.id,
    )
    db.add(version)
    try:
        db.flush()
    except IntegrityError:
        fail(409, "BOM_VERSION_EXISTS")
    stored_keys = []
    try:
        store_draft(db, version, parsed, content, extension, stored_keys)
        log_event(db, actor.id, "bom.imported", "bom_version", version.id,
                  node_count=parsed.report.node_count, images=parsed.report.images_mapped,
                  errors=parsed.report.error_count, warnings=parsed.report.warning_count)
        db.flush()
    except (BotoCoreError, ClientError, storage.StorageUnavailable):
        storage.remove(stored_keys)
        fail(503, "BOM_STORAGE_UNAVAILABLE")
    except Exception:
        storage.remove(stored_keys)
        raise
    result = version_view(version)
    db.commit()
    return result


@router.get("/versions/{version_id}", response_model=VersionView)
def get_version_view(version_id: int, actor: Reader, db: Db):
    version, manager = get_version(db, actor, version_id)
    result = version_view(version)
    if not manager:
        result.report.issues = []
    return result


@router.post("/versions/{version_id}/publish", response_model=VersionView, dependencies=WRITE)
def publish_version(version_id: int, actor: Manager, db: Db):
    version, _ = get_version(db, actor, version_id, write=True)
    if version.status != "draft":
        fail(409, "BOM_VERSION_IMMUTABLE")
    if version.report["error_count"] or not version.report["node_count"]:
        fail(409, "BOM_VALIDATION_FAILED")
    version.status = "published"
    version.published_by = actor.id
    version.published_at = datetime.now(UTC)
    log_event(db, actor.id, "bom.published", "bom_version", version.id)
    result = version_view(version)
    db.commit()
    return result


@router.delete("/versions/{version_id}", status_code=204, dependencies=WRITE)
def discard_version(version_id: int, actor: Manager, db: Db):
    version, _ = get_version(db, actor, version_id, write=True)
    if version.status != "draft":
        fail(409, "BOM_VERSION_IMMUTABLE")
    keys = list(db.scalars(select(Attachment.object_key).where(Attachment.version_id == version_id)))
    log_event(db, actor.id, "bom.draft_discarded", "bom_version", version.id,
              version_code=version.version_code)
    db.delete(version)
    db.commit()
    storage.remove(keys)


def decimal_text(value: Decimal) -> str:
    return format(value, "f")


def node_view(node: BomItem, count: int) -> NodeView:
    return NodeView(
        id=node.id, parent_id=node.parent_id, material_id=node.material_id,
        position_key=node.position_key, source_row=node.source_row, level=node.level,
        code=node.code, name=node.name, specification=node.specification, material_grade=node.material_grade, unit=node.unit,
        quantity=decimal_text(node.quantity), cumulative_quantity=decimal_text(node.cumulative_quantity),
        unit_quantity=decimal_text(node.unit_quantity),
        source_total=decimal_text(node.source_total) if node.source_total is not None else None,
        media_count=count,
    )


@router.get("/versions/{version_id}/nodes", response_model=list[NodeView])
def list_nodes(version_id: int, actor: Reader, db: Db):
    get_version(db, actor, version_id)
    counts = (
        select(BomItemMedia.item_id, func.count().label("count"))
        .where(BomItemMedia.version_id == version_id).group_by(BomItemMedia.item_id).subquery()
    )
    query = (
        select(BomItem, func.coalesce(counts.c.count, 0))
        .outerjoin(counts, counts.c.item_id == BomItem.id)
        .where(BomItem.version_id == version_id).order_by(BomItem.source_row)
    )
    return [node_view(node, count) for node, count in db.execute(query)]


def get_node(db: Db, version_id: int, node_id: int) -> BomItem:
    node = db.get(BomItem, node_id)
    if node is None or node.version_id != version_id:
        fail(404, "BOM_NODE_NOT_FOUND")
    return node


def media_views(db: Db, version_id: int, node_id: int) -> list[MediaView]:
    query = select(BomItemMedia, Attachment).join(Attachment, Attachment.id == BomItemMedia.attachment_id)
    query = query.where(BomItemMedia.version_id == version_id, BomItemMedia.item_id == node_id,
                        Attachment.kind != "source").order_by(BomItemMedia.ordinal)
    return [
        MediaView(
            id=link.id, kind=attachment.kind, title=attachment.filename,
            content_type=attachment.content_type, source_cell=link.source_cell,
            url=f"/api/v1/bom/versions/{version_id}/nodes/{node_id}/media/{link.id}",
        )
        for link, attachment in db.execute(query)
    ]


@router.get("/versions/{version_id}/nodes/{node_id}", response_model=NodeDetail)
def node_detail(version_id: int, node_id: int, actor: Reader, db: Db):
    _, manager = get_version(db, actor, version_id)
    node = get_node(db, version_id, node_id)
    media = media_views(db, version_id, node_id)
    return NodeDetail(**node_view(node, len(media)).model_dump(), instruction=node.instruction,
                      source_cells=node.source_cells if manager else None, media=media)


@router.get("/versions/{version_id}/nodes/{node_id}/media", response_model=list[MediaView])
def media_list(version_id: int, node_id: int, actor: Reader, db: Db):
    get_version(db, actor, version_id)
    get_node(db, version_id, node_id)
    return media_views(db, version_id, node_id)


class StoredAttachment(Protocol):
    object_key: str
    filename: str
    content_type: str
    size: int
    kind: str


def stream_attachment(attachment: StoredAttachment):
    try:
        response = storage.fetch(attachment.object_key)
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
            fail(404, "BOM_OBJECT_NOT_FOUND")
        fail(503, "BOM_STORAGE_UNAVAILABLE")
    except (BotoCoreError, storage.StorageUnavailable):
        fail(503, "BOM_STORAGE_UNAVAILABLE")
    body = response["Body"]

    def chunks():
        try:
            yield from body.iter_chunks(64 * 1024)
        finally:
            body.close()

    disposition = "inline" if attachment.kind == "image" else "attachment"
    return StreamingResponse(
        chunks(), media_type=attachment.content_type, headers={
            "Content-Length": str(attachment.size),
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(attachment.filename, safe='')}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/versions/{version_id}/nodes/{node_id}/media/{media_id}", response_class=StreamingResponse)
def media_content(version_id: int, node_id: int, media_id: int, actor: Reader, db: Db):
    get_version(db, actor, version_id)
    attachment = db.scalar(
        select(Attachment).join(BomItemMedia, BomItemMedia.attachment_id == Attachment.id)
        .where(BomItemMedia.id == media_id, BomItemMedia.item_id == node_id,
               BomItemMedia.version_id == version_id, Attachment.kind != "source")
    )
    if attachment is None:
        fail(404, "BOM_MEDIA_NOT_FOUND")
    return stream_attachment(attachment)


@router.get("/versions/{version_id}/source", response_class=StreamingResponse)
def source_content(version_id: int, actor: Manager, db: Db):
    get_version(db, actor, version_id)
    attachment = db.scalar(select(Attachment).where(
        Attachment.version_id == version_id, Attachment.kind == "source",
    ))
    if attachment is None:
        fail(404, "BOM_OBJECT_NOT_FOUND")
    return stream_attachment(attachment)
