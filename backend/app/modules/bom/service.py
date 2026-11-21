from collections import defaultdict
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import storage
from .importer import ImportData
from .models import Attachment, BomItem, BomItemMedia, BomVersion, Material

EXCEL_TYPES = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
}


def store_draft(
    db: Session, version: BomVersion, parsed: ImportData, source: bytes,
    extension: str, stored_keys: list[str],
) -> None:
    storage.ensure_bucket()
    prefix = f"bom/{uuid4().hex}"

    def save_attachment(kind: str, filename: str, content_type: str, digest: str, data: bytes):
        key = f"{prefix}/{kind}/{digest}"
        stored_keys.append(key)
        storage.put(key, data, content_type)
        attachment = Attachment(
            version_id=version.id, kind=kind, filename=filename, content_type=content_type,
            object_key=key, sha256=digest, size=len(data), uploaded_by=version.created_by,
        )
        db.add(attachment)
        return attachment

    save_attachment("source", version.source_filename, EXCEL_TYPES[extension], sha256(source).hexdigest(), source)
    pictures = {}
    materials = {}
    levels = defaultdict(list)
    for part in parsed.nodes:
        materials.setdefault(part.material_key, {
            "identity_key": part.material_key, "code": part.code, "name": part.name,
            "specification": part.specification, "unit": part.unit,
        })
        levels[part.level].append(part)
        for picture in part.pictures:
            if picture.digest not in pictures:
                pictures[picture.digest] = save_attachment(
                    "image", picture.filename, picture.content_type, picture.digest, picture.content,
                )
    if not materials:
        return
    keys = sorted(materials)
    for offset in range(0, len(keys), 1000):
        batch = keys[offset:offset + 1000]
        db.execute(insert(Material).values([materials[key] for key in batch]).on_conflict_do_nothing(
            index_elements=[Material.identity_key],
        ))
    material_ids = dict(db.execute(
        select(Material.identity_key, Material.id).where(Material.identity_key.in_(keys))
    ).all())

    positions = {}
    for level in sorted(levels):
        for part in levels[level]:
            node = BomItem(
                version_id=version.id, parent_id=positions[part.parent].id if part.parent else None,
                material_id=material_ids[part.material_key], source_row=part.row,
                source_cells=part.source_cells, position_key=part.position, level=part.level,
                code=part.code, name=part.name, specification=part.specification,
                material_grade=part.material_grade, unit=part.unit,
                quantity=part.quantity, cumulative_quantity=part.cumulative,
                unit_quantity=part.cumulative, source_total=part.source_total,
                instruction=part.instruction,
            )
            positions[part.position] = node
            db.add(node)
        db.flush()

    db.add_all([
        BomItemMedia(
            version_id=version.id, item_id=positions[part.position].id,
            attachment_id=pictures[picture.digest].id, source_cell=picture.cell, ordinal=ordinal,
        )
        for part in parsed.nodes for ordinal, picture in enumerate(part.pictures, 1)
    ])
