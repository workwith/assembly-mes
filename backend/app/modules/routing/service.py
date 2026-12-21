from collections import defaultdict, deque
from decimal import Decimal, localcontext

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.modules.bom import storage
from app.modules.bom.models import Attachment, BomItem, BomItemMedia, BomVersion
from app.modules.identity.models import Role
from app.modules.identity.schemas import execution_role
from app.modules.identity.security import fail

from .models import OperationDependency, OperationMaterial, OperationMedia, ProcessOperation, ProcessRoute, RouteAsset
from .schemas import AssetView, MaterialLink, MediaLink, Operation, RouteIssue, RouteSummary, RouteValidation, RouteView


def valid_bom(db: Session, model_id: int, bom_id: int) -> bool:
    return db.scalar(select(BomVersion.id).where(
        BomVersion.id == bom_id, BomVersion.product_model_id == model_id,
        BomVersion.status == "published",
    )) is not None


def operations_for(db: Session, route_id: int) -> list[Operation]:
    materials = defaultdict(list)
    dependencies = defaultdict(list)
    media = defaultdict(list)
    for link in db.scalars(
        select(OperationMaterial).where(OperationMaterial.route_id == route_id).order_by(OperationMaterial.bom_item_id)
    ):
        materials[link.operation_key].append(MaterialLink.model_validate(link, from_attributes=True))
    for link in db.scalars(
        select(OperationDependency).where(OperationDependency.route_id == route_id).order_by(OperationDependency.predecessor_key)
    ):
        dependencies[link.operation_key].append(link.predecessor_key)
    for link in db.scalars(
        select(OperationMedia).where(OperationMedia.route_id == route_id).order_by(OperationMedia.ordinal)
    ):
        media[link.operation_key].append(
            MediaLink(source="bom", id=link.bom_media_id) if link.bom_media_id is not None
            else MediaLink(source="upload", id=link.asset_id)
        )
    return [Operation.model_validate(row, from_attributes=True).model_copy(update={
        "materials": materials[row.key], "depends_on": dependencies[row.key], "media": media[row.key],
    }) for row in db.scalars(
        select(ProcessOperation).where(ProcessOperation.route_id == route_id)
        .order_by(ProcessOperation.sequence, ProcessOperation.code)
    )]


def replace_operations(db: Session, route: ProcessRoute, operations: list[Operation]) -> None:
    if any(op.role_code == "warehouse" for op in operations):
        fail(422, "VALIDATION_ERROR")
    db.execute(delete(ProcessOperation).where(ProcessOperation.route_id == route.id))
    db.add_all([
        ProcessOperation(route_id=route.id, role_code=execution_role(op.role_code),
            **op.model_dump(exclude={"materials", "media", "depends_on", "role_code"}))
        for op in operations
    ])
    db.flush()
    for op in operations:
        db.add_all([
            OperationMaterial(route_id=route.id, operation_key=op.key, bom_version_id=route.bom_version_id,
                              **link.model_dump()) for link in op.materials
        ])
        db.add_all([
            OperationDependency(route_id=route.id, operation_key=op.key, predecessor_key=key)
            for key in op.depends_on
        ])
        db.add_all([
            OperationMedia(route_id=route.id, operation_key=op.key, ordinal=index,
                           bom_media_id=link.id if link.source == "bom" else None,
                           asset_id=link.id if link.source == "upload" else None)
            for index, link in enumerate(op.media, 1)
        ])
    db.flush()


def bom_media(db: Session, bom_id: int, ids: set[int]):
    return list(db.execute(
        select(BomItemMedia, Attachment)
        .join(Attachment, Attachment.id == BomItemMedia.attachment_id)
        .where(BomItemMedia.version_id == bom_id, BomItemMedia.id.in_(ids), Attachment.kind != "source")
    )) if ids else []


def asset_view(asset: RouteAsset) -> AssetView:
    return AssetView(id=asset.id, source="upload", name=asset.filename, kind=asset.kind,
                     url=f"/api/v1/routing/routes/{asset.route_id}/assets/{asset.id}")


def route_view(db: Session, route: ProcessRoute) -> RouteView:
    operations = operations_for(db, route.id)
    ids = {link.id for op in operations for link in op.media if link.source == "bom"}
    statement = select(RouteAsset).where(RouteAsset.route_id == route.id)
    if route.status == "published":
        statement = statement.where(RouteAsset.id.in_(
            select(OperationMedia.asset_id).where(OperationMedia.route_id == route.id)
        ))
    uploads = list(db.scalars(statement.order_by(RouteAsset.id)))
    assets = [asset_view(asset) for asset in uploads]
    assets.extend([
        AssetView(id=link.id, source="bom", name=attachment.filename, kind=attachment.kind,
                  url=f"/api/v1/bom/versions/{route.bom_version_id}/nodes/{link.item_id}/media/{link.id}")
        for link, attachment in bom_media(db, route.bom_version_id, ids)
    ])
    return RouteView(**RouteSummary.model_validate(route).model_dump(), operations=operations, assets=assets)


def graph_is_acyclic(operations: list[Operation]) -> bool:
    successors = defaultdict(set)
    indegree = {op.key: 0 for op in operations}
    for op in operations:
        for predecessor in set(op.depends_on).intersection(indegree):
            successors[predecessor].add(op.key)
            indegree[op.key] += 1
    queue = deque(key for key, count in indegree.items() if count == 0)
    visited = 0
    while queue:
        current = queue.popleft()
        visited += 1
        for target in successors[current]:
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    return visited == len(indegree)


def validate(
    db: Session, route: ProcessRoute, operations: list[Operation], *, publishing: bool = False,
) -> RouteValidation:
    errors: list[RouteIssue] = []
    warnings: list[RouteIssue] = []

    def reject(code: str, message: str, op: Operation | None = None) -> None:
        errors.append(RouteIssue(code=code, message=message, operation=op.code if op else None))

    if not valid_bom(db, route.product_model_id, route.bom_version_id):
        reject("INVALID_BOM", "请选择该型号下已发布的 BOM 版本。")
    if not operations:
        reject("NO_OPERATIONS", "至少需要一道工序。")

    keys = {op.key for op in operations}
    if len(keys) != len(operations):
        reject("DUPLICATE_OPERATION_KEY", "工序标识重复。")
    if len({op.code for op in operations}) != len(operations):
        reject("DUPLICATE_OPERATION_CODE", "工序编号重复。")

    roles = set(db.scalars(select(Role.code).where(Role.code != "warehouse")))
    node_ids = {link.bom_item_id for op in operations for link in op.materials}
    nodes = {node.id: node for node in db.scalars(select(BomItem).where(
        BomItem.version_id == route.bom_version_id, BomItem.id.in_(node_ids),
    ))} if node_ids else {}
    upload_ids = {link.id for op in operations for link in op.media if link.source == "upload"}
    uploads = {asset.id: asset for asset in db.scalars(select(RouteAsset).where(
        RouteAsset.route_id == route.id, RouteAsset.id.in_(upload_ids),
    ))} if upload_ids else {}
    bom_ids = {link.id for op in operations for link in op.media if link.source == "bom"}
    images = {link.id: attachment for link, attachment in bom_media(db, route.bom_version_id, bom_ids)}
    totals: dict[int, Decimal] = defaultdict(Decimal)

    with localcontext() as ctx:
        ctx.prec = 1800
        for op in operations:
            if op.role_code not in roles:
                reject("INVALID_ROLE", "执行角色不存在。", op)
            if op.photo_required != (op.min_photos > 0):
                reject("INVALID_PHOTO_RULE", "必拍时最少照片数量需大于零，关闭必拍时数量需为零。", op)
            if (len(set(op.depends_on)) != len(op.depends_on)
                    or op.key in op.depends_on or not set(op.depends_on).issubset(keys)):
                reject("INVALID_DEPENDENCY", "前置工序重复、指向自身或不存在。", op)
            if len({link.bom_item_id for link in op.materials}) != len(op.materials):
                reject("DUPLICATE_MATERIAL", "同一工序只能关联同一个安装位置一次。", op)
            for link in op.materials:
                if link.bom_item_id not in nodes:
                    reject("INVALID_BOM_ITEM", "关联的安装位置不属于路线指定的 BOM 版本。", op)
                if (link.purpose == "install") != (link.quantity is not None):
                    reject("INVALID_QUANTITY", "安装用途必须分配正数量，参考和质检用途不得填写安装量。", op)
                if link.photo_required and link.purpose != "install":
                    reject("INVALID_MATERIAL_PHOTO_RULE", "只有安装用料可以设置零件必拍。", op)
                if link.purpose == "install" and link.quantity is not None:
                    totals[link.bom_item_id] += link.quantity
            if len({(link.source, link.id) for link in op.media}) != len(op.media):
                reject("DUPLICATE_MEDIA", "同一工序的附件引用重复。", op)
            for link in op.media:
                if link.id not in (images if link.source == "bom" else uploads):
                    reject("INVALID_MEDIA", "附件不属于该工艺版本或其绑定的 BOM 版本。", op)

        for node_id, total in totals.items():
            node = nodes.get(node_id)
            if node is None:
                continue
            label = f"位置 {node.position_key}「{node.name}」"
            if total > node.unit_quantity:
                reject("OVER_ALLOCATED", f"{label}安装分配 {total:f} 超过单台需求 {node.unit_quantity:f} {node.unit}。")
            elif total < node.unit_quantity:
                warnings.append(RouteIssue(code="PARTIAL_ALLOCATION",
                    message=f"{label}已分配 {total:f}，单台需求 {node.unit_quantity:f} {node.unit}。"))

    if len(keys) == len(operations) and not graph_is_acyclic(operations):
        reject("CYCLIC_DEPENDENCY", "工序依赖存在循环，请移除一条或多条前置关系。")
    if publishing and not errors:
        check_objects({asset.object_key: asset.filename for asset in [*uploads.values(), *images.values()]}, errors)
    return RouteValidation(errors=errors, warnings=warnings)


def check_objects(objects: dict[str, str], errors: list[RouteIssue]) -> None:
    for key, filename in objects.items():
        try:
            storage.s3().head_object(Bucket=settings().s3_bucket, Key=key)
        except ClientError as exc:
            if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                fail(503, "BOM_STORAGE_UNAVAILABLE")
            errors.append(RouteIssue(code="MISSING_MEDIA_OBJECT", message=f"对象存储中找不到附件「{filename}」。"))
        except (BotoCoreError, storage.StorageUnavailable):
            fail(503, "BOM_STORAGE_UNAVAILABLE")
