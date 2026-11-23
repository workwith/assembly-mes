from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from typing import Annotated
from uuid import uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from PIL import Image
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.modules.audit.models import AuditLog
from app.modules.audit.service import log_event
from app.modules.bom import storage
from app.modules.bom.api import stream_attachment
from app.modules.bom.models import ProductModel
from app.modules.identity.models import User
from app.modules.identity.security import Db, fail, permissions, protect_write, require

from .models import OperationMedia, ProcessOperation, ProcessRoute, RouteAsset
from .schemas import (
    AssetResult, RevisionInput, RouteCopy, RouteCreate, RouteSummary, RouteUpdate, RouteValidation, RouteView,
)
from .service import asset_view, operations_for, replace_operations, route_view, valid_bom, validate

router = APIRouter(prefix="/routing/routes", tags=["工艺路线"])
Reader = Annotated[User, Depends(require("routing.read"))]
Manager = Annotated[User, Depends(require("routing.manage"))]
WRITE = [Depends(protect_write)]
MAX_ASSET = 10 * 1024 * 1024
IMAGES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "GIF": "image/gif"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
FILE_EXTENSIONS = {".pdf", ".txt", ".csv", ".docx", ".xlsx", ".dxf", ".step", ".stp", ".zip"}


def get_route(db: Db, actor: User, route_id: int, *, edit: bool = False) -> ProcessRoute:
    route = db.get(ProcessRoute, route_id, with_for_update={"read": not edit})
    if route is None or (route.status == "draft" and "routing.manage" not in permissions(db, actor)):
        fail(404, "ROUTE_NOT_FOUND")
    return route


def editable(route: ProcessRoute, revision: int) -> None:
    if route.status != "draft":
        fail(409, "ROUTE_IMMUTABLE")
    if route.revision != revision:
        fail(409, "ROUTE_STALE_REVISION")


def reject_report(report: RouteValidation) -> None:
    raise HTTPException(422, detail={
        "code": "ROUTE_VALIDATION_FAILED", "message": report.errors[0].message,
        "issues": [issue.model_dump() for issue in report.errors],
    })


def new_route(db: Db, actor: User, body: RouteCreate) -> ProcessRoute:
    if not valid_bom(db, body.product_model_id, body.bom_version_id):
        fail(422, "ROUTE_BOM_INVALID")
    route = ProcessRoute(**body.model_dump(), status="draft", revision=1, created_by=actor.id)
    db.add(route)
    try:
        db.flush()
    except IntegrityError:
        fail(409, "ROUTE_VERSION_EXISTS")
    return route


@router.get("", response_model=list[RouteSummary])
def list_routes(actor: Reader, db: Db, product_model_id: int | None = None):
    statement = select(ProcessRoute)
    if product_model_id is not None:
        statement = statement.where(ProcessRoute.product_model_id == product_model_id)
    if "routing.manage" not in permissions(db, actor):
        statement = statement.where(ProcessRoute.status == "published")
    return list(db.scalars(statement.order_by(ProcessRoute.id.desc())))


@router.post("", response_model=RouteView, status_code=201, dependencies=WRITE)
def create_route(body: RouteCreate, actor: Manager, db: Db):
    route = new_route(db, actor, body)
    log_event(db, actor.id, "routing.created", "process_route", route.id,
              code=route.code, version=route.version_code)
    result = route_view(db, route)
    db.commit()
    return result


@router.get("/{route_id}", response_model=RouteView)
def get_detail(route_id: int, actor: Reader, db: Db):
    return route_view(db, get_route(db, actor, route_id))


@router.put("/{route_id}", response_model=RouteView, dependencies=WRITE)
def update_route(route_id: int, body: RouteUpdate, actor: Manager, db: Db):
    route = get_route(db, actor, route_id, edit=True)
    editable(route, body.revision)
    report = validate(db, route, body.operations)
    if errors := [issue for issue in report.errors if issue.code not in {"NO_OPERATIONS", "CYCLIC_DEPENDENCY"}]:
        reject_report(RouteValidation(errors=errors, warnings=report.warnings))
    route.name = body.name
    route.description = body.description
    route.revision += 1
    replace_operations(db, route, body.operations)
    log_event(db, actor.id, "routing.updated", "process_route", route.id,
              revision=route.revision, operation_count=len(body.operations))
    result = route_view(db, route)
    db.commit()
    return result


@router.delete("/{route_id}", status_code=204, dependencies=WRITE)
def delete_route(route_id: int, revision: Annotated[int, Query(gt=0)], actor: Manager, db: Db):
    route = get_route(db, actor, route_id, edit=True)
    editable(route, revision)
    keys = set(db.scalars(select(RouteAsset.object_key).where(RouteAsset.route_id == route_id)))
    log_event(db, actor.id, "routing.draft_deleted", "process_route", route_id,
              code=route.code, version=route.version_code, name=route.name)
    db.execute(delete(ProcessOperation).where(ProcessOperation.route_id == route_id))
    db.delete(route)
    db.commit()
    if keys:
        referenced = set(db.scalars(select(RouteAsset.object_key).where(RouteAsset.object_key.in_(keys))))
        storage.remove(sorted(keys - referenced))


def create_copy(db: Db, actor: User, origin: ProcessRoute, body: RouteCopy) -> RouteView:
    route = new_route(db, actor, RouteCreate(
        product_model_id=origin.product_model_id, bom_version_id=origin.bom_version_id,
        code=body.code or origin.code, version_code=body.version_code, name=body.name or origin.name,
        description=origin.description,
    ))
    operations = operations_for(db, origin.id)
    used = {link.id for op in operations for link in op.media if link.source == "upload"}
    assets = {}
    for asset in db.scalars(select(RouteAsset).where(RouteAsset.route_id == origin.id, RouteAsset.id.in_(used))):
        copy = RouteAsset(
            route_id=route.id, kind=asset.kind, filename=asset.filename, content_type=asset.content_type,
            object_key=asset.object_key, sha256=asset.sha256, size=asset.size, uploaded_by=asset.uploaded_by,
        )
        db.add(copy)
        assets[asset.id] = copy
    db.flush()
    for op in operations:
        for link in op.media:
            if link.source == "upload":
                link.id = assets[link.id].id
    replace_operations(db, route, operations)
    log_event(db, actor.id, "routing.copied", "process_route", route.id, source_route_id=origin.id)
    result = route_view(db, route)
    db.commit()
    return result


@router.post("/{route_id}/copy", response_model=RouteView, status_code=201, dependencies=WRITE)
def copy_route(route_id: int, body: RouteCopy, actor: Manager, db: Db):
    return create_copy(db, actor, get_route(db, actor, route_id), body)


@router.post("/{route_id}/revise", response_model=RouteView, dependencies=WRITE)
def revise_route(route_id: int, actor: Manager, db: Db):
    origin = get_route(db, actor, route_id)
    if origin.status != "published":
        fail(409, "ROUTE_REVISION_REQUIRES_PUBLISHED")
    db.get(ProductModel, origin.product_model_id, with_for_update=True)
    family = (
        ProcessRoute.product_model_id == origin.product_model_id,
        ProcessRoute.code == origin.code,
    )
    draft = db.scalar(select(ProcessRoute).join(AuditLog, AuditLog.target_id == ProcessRoute.id).where(
        *family, ProcessRoute.status == "draft", AuditLog.target_type == "process_route",
        AuditLog.action == "routing.copied", AuditLog.detail["source_route_id"].as_integer() == origin.id,
    ).order_by(ProcessRoute.id.desc()).limit(1))
    if draft is not None:
        return route_view(db, draft)
    taken = set(db.scalars(select(ProcessRoute.version_code).where(*family)))
    numeric = [int(code[1:]) for code in taken
               if code.startswith("V") and 0 < len(code[1:]) <= 12 and code[1:].isascii() and code[1:].isdigit()]
    number = max(numeric, default=1) + 1
    while f"V{number}" in taken:
        number += 1
    return create_copy(db, actor, origin, RouteCopy(version_code=f"V{number}"))


@router.get("/{route_id}/validation", response_model=RouteValidation)
def validation(route_id: int, actor: Manager, db: Db):
    route = get_route(db, actor, route_id)
    return validate(db, route, operations_for(db, route.id))


@router.post("/{route_id}/publish", response_model=RouteView, dependencies=WRITE)
def publish_route(route_id: int, body: RevisionInput, actor: Manager, db: Db):
    route = get_route(db, actor, route_id, edit=True)
    editable(route, body.revision)
    report = validate(db, route, operations_for(db, route.id), publishing=True)
    if report.errors:
        reject_report(report)
    route.status = "published"
    route.published_at = datetime.now(UTC)
    route.published_by = actor.id
    route.revision += 1
    log_event(db, actor.id, "routing.published", "process_route", route.id, revision=route.revision)
    result = route_view(db, route)
    db.commit()
    return result


def identify(content: bytes, suffix: str) -> tuple[str, str]:
    if suffix in IMAGE_EXTENSIONS:
        try:
            with Image.open(BytesIO(content)) as image:
                content_type = IMAGES.get(image.format)
                if content_type and image.width * image.height <= 20_000_000:
                    image.verify()
                    with Image.open(BytesIO(content)) as decoded:
                        decoded.load()
                    return "image", content_type
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            pass
        fail(422, "ROUTE_ASSET_INVALID")
    if suffix in FILE_EXTENSIONS and (suffix != ".pdf" or content.startswith(b"%PDF-")):
        return "file", "application/octet-stream"
    fail(422, "ROUTE_ASSET_INVALID")


@router.post("/{route_id}/assets", response_model=AssetResult, status_code=201, dependencies=WRITE)
def upload_asset(
    route_id: int, file: Annotated[UploadFile, File()], revision: Annotated[int, Form(gt=0)],
    actor: Manager, db: Db,
):
    filename = PurePosixPath((file.filename or "").replace("\\", "/")).name
    if not filename or len(filename) > 255:
        fail(422, "ROUTE_ASSET_INVALID")
    content = file.file.read(MAX_ASSET + 1)
    if len(content) > MAX_ASSET:
        fail(413, "ROUTE_ASSET_TOO_LARGE")
    if not content:
        fail(422, "ROUTE_ASSET_INVALID")
    kind, content_type = identify(content, PurePosixPath(filename).suffix.lower())
    route = get_route(db, actor, route_id, edit=True)
    editable(route, revision)
    digest = sha256(content).hexdigest()
    key = f"routing/{uuid4().hex}/{digest}"
    try:
        storage.ensure_bucket()
        storage.put(key, content, content_type)
    except (BotoCoreError, ClientError, storage.StorageUnavailable):
        storage.remove([key])
        fail(503, "BOM_STORAGE_UNAVAILABLE")
    asset = RouteAsset(route_id=route.id, kind=kind, filename=filename, content_type=content_type,
                       object_key=key, sha256=digest, size=len(content), uploaded_by=actor.id)
    db.add(asset)
    route.revision += 1
    try:
        db.flush()
        log_event(db, actor.id, "routing.asset_uploaded", "process_route", route.id, asset_id=asset.id)
        db.flush()
    except Exception:
        storage.remove([key])
        raise
    result = AssetResult(asset=asset_view(asset), revision=route.revision)
    db.commit()
    return result


@router.get("/{route_id}/assets/{asset_id}", response_class=StreamingResponse)
def get_asset(route_id: int, asset_id: int, actor: Reader, db: Db):
    route = get_route(db, actor, route_id)
    asset = db.get(RouteAsset, asset_id)
    if route.status == "published" and not db.scalar(select(OperationMedia.asset_id).where(
        OperationMedia.route_id == route_id, OperationMedia.asset_id == asset_id,
    ).limit(1)):
        fail(404, "ROUTE_ASSET_NOT_FOUND")
    if asset is None or asset.route_id != route_id:
        fail(404, "ROUTE_ASSET_NOT_FOUND")
    return stream_attachment(asset)
