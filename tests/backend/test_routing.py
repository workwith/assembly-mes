from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.bootstrap import initialize_admin
from app.config import settings
from app.db import engine
from app.main import app
from app.modules.bom import storage
from app.modules.bom.models import Attachment, BomItem, BomItemMedia, BomVersion, Material, ProductModel
from app.modules.identity.models import User

BASE = "/api/v1/routing/routes"
HEADERS = {"X-MES-Request": "1"}


@pytest.fixture(scope="module")
def admin(migrate_isolated_schema):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("S3_BUCKET", f"mes-routing-test-{uuid4().hex}")
        settings.cache_clear()
        storage.s3.cache_clear()
        storage.ensure_bucket()
        try:
            initialize_admin("route-admin", "Route Admin", "1")
            with TestClient(app, headers=HEADERS) as client:
                assert client.post("/api/v1/auth/login", json={"username": "route-admin", "password": "1"}).is_success
                assert client.post("/api/v1/auth/change-password", json={"current_password": "1", "password": "2"}).is_success
                yield client
        finally:
            bucket = settings().s3_bucket
            keys = storage.s3().list_objects_v2(Bucket=bucket).get("Contents", [])
            storage.remove([obj["Key"] for obj in keys])
            storage.s3().delete_bucket(Bucket=bucket)
            settings.cache_clear()
            storage.s3.cache_clear()


@pytest.fixture(scope="module")
def published_bom(admin):
    with Session(engine()) as db, db.begin():
        owner = db.scalar(select(User.id).where(User.username == "route-admin"))
        product = ProductModel(code="HYD", name="Hydraulic equipment")
        other_product = ProductModel(code="OTHER", name="Other equipment")
        material = Material(identity_key="a" * 64, code="SEAL", name="Seal", unit="pcs")
        db.add_all([product, other_product, material])
        db.flush()
        draft, version = [
            BomVersion(product_model_id=product.id, version_code=code, status="draft", source_filename="fixture.xlsx",
                       mapping={}, report={}, created_by=owner) for code in ("DRAFT", "BASE")
        ]
        db.add_all([draft, version])
        db.flush()
        nodes = [
            BomItem(version_id=version.id, material_id=material.id, source_row=index, source_cells={},
                    position_key=f"SEAL-{index}", level=0, name="Seal", code="SEAL", unit="pcs",
                    quantity=3, cumulative_quantity=3, unit_quantity=3)
            for index in (1, 2)
        ]
        db.add_all(nodes)
        original = BytesIO()
        Image.new("RGB", (4, 4), (210, 80, 60)).save(original, format="PNG")
        content = original.getvalue()
        storage.put("bom/seal.png", content, "image/png")
        asset = Attachment(version_id=version.id, kind="image", filename="seal.png", content_type="image/png",
                           object_key="bom/seal.png", sha256="b" * 64, size=len(content), uploaded_by=owner)
        db.add(asset)
        db.flush()
        link = BomItemMedia(version_id=version.id, item_id=nodes[0].id, attachment_id=asset.id, ordinal=1)
        db.add(link)
        db.flush()
        version.status = "published"
        version.published_by = owner
        version.published_at = db.execute(text("SELECT now()")).scalar_one()
        return (product.id, version.id, draft.id, other_product.id, [node.id for node in nodes], link.id, content)


def new(admin, source, code):
    result = admin.post(BASE, json={"product_model_id": source[0], "bom_version_id": source[1],
                                   "code": code, "version_code": "v1", "name": "Assembly route"})
    assert result.status_code == 201, result.text
    return result.json()


def op(code, index=10, **kwargs):
    return {"key": str(uuid4()), "code": code, "name": code, "sequence": index, **kwargs}


def material(node, quantity=None, purpose="install", critical=False):
    return {"bom_item_id": node, "purpose": purpose, "quantity": quantity, "critical": critical}


def save(admin, route, operations):
    return admin.put(f"{BASE}/{route['id']}", json={"name": "Assembly route", "revision": route["revision"],
                                                 "operations": operations})


def error_codes(response):
    assert response.status_code == 422, response.text
    return {issue["code"] for issue in response.json()["detail"]["issues"]}


def test_published_bom_and_structural_validation(admin, published_bom):
    source = published_bom
    for model, bom_id in [(source[0], source[2]), (source[3], source[1])]:
        response = admin.post(BASE, json={"product_model_id": model, "bom_version_id": bom_id,
                                         "code": "X", "version_code": "V1", "name": "X"})
        assert response.json()["detail"]["code"] == "ROUTE_BOM_INVALID"
    route = new(admin, source, "BAD")
    node = source[4][0]
    assert error_codes(save(admin, route, [op("op"), op("OP")])) == {"DUPLICATE_OPERATION_CODE"}
    assert error_codes(save(admin, route, [op("OPS", materials=[material(node, "4")])])) == {"OVER_ALLOCATED"}
    assert error_codes(save(admin, route, [op("P", materials=[material(node, "1", "inspect")])])) == {"INVALID_QUANTITY"}
    assert error_codes(save(admin, route, [op("X", materials=[material(99999, "1")])])) == {"INVALID_BOM_ITEM"}
    assert error_codes(save(admin, route, [op("D", media=[{"source": "upload", "id": source[5]}])])) == {"INVALID_MEDIA"}
    assert error_codes(save(admin, route, [op("P", photo_required=True)])) == {"INVALID_PHOTO_RULE"}
    assert error_codes(save(admin, route, [op("P", depends_on=[str(uuid4())])])) == {"INVALID_DEPENDENCY"}
    response = admin.get(f"{BASE}/{route['id']}")
    assert response.json()["revision"] == 1
    assert response.json()["operations"] == []


def test_cycle_is_visible_in_draft_and_blocks_publish(admin, published_bom):
    route = new(admin, published_bom, "CYCLE")
    a, b = op("A"), op("B")
    a["depends_on"], b["depends_on"] = [b["key"]], [a["key"]]
    updated = save(admin, route, [a, b])
    assert updated.is_success, updated.text
    revision = updated.json()["revision"]
    url = f"{BASE}/{route['id']}"
    assert admin.get(f"{url}/validation").json()["errors"][0]["code"] == "CYCLIC_DEPENDENCY"
    assert error_codes(admin.post(f"{url}/publish", json={"revision": revision})) == {"CYCLIC_DEPENDENCY"}
    assert admin.get(url).json()["status"] == "draft"


def test_allocation_dependencies_assets_copy_and_freeze(admin, published_bom):
    source = published_bom
    node, same_material_other_position = source[4]
    route = new(admin, source, "ASSEMBLY")
    ident, revision = route["id"], route["revision"]
    url = f"{BASE}/{ident}"
    upload = admin.post(f"{url}/assets", data={"revision": revision}, files={"file": ("drawing.png", source[6], "image/png")})
    assert upload.status_code == 201, upload.text
    asset, asset_revision = upload.json()["asset"], upload.json()["revision"]
    unused = admin.post(f"{url}/assets", data={"revision": asset_revision}, files={"file": ("unused.txt", b"unused")}).json()
    route["revision"] = unused["revision"]
    fit = op("FIT", materials=[material(node, "1", critical=True), material(same_material_other_position, "3")],
             quantity_confirmation=True, photo_required=True, min_photos=2, instruction="Fit the first seal.",
             media=[{"source": "bom", "id": source[5]}, {"source": "upload", "id": asset["id"]}])
    mount = op("MOUNT", 20, materials=[material(node, "2")])
    check = op("CHECK", 30, depends_on=[fit["key"], mount["key"]], role_code="inspector",
               inspection_required=True, materials=[material(node, purpose="inspect")])
    over = [fit, {**mount, "materials": [material(node, "3")]}, check]
    assert error_codes(save(admin, route, over)) == {"OVER_ALLOCATED"}
    result = save(admin, route, [fit, mount, check])
    assert result.status_code == 200, result.text
    saved = result.json()
    assert save(admin, route, [fit]).json()["detail"]["code"] == "ROUTE_STALE_REVISION"
    assert admin.get(f"{url}/validation").json() == {"errors": [], "warnings": []}

    user = admin.post("/api/v1/users", json={"username": "route-reader", "display_name": "工人", "password": "1", "roles": ["assembler"]})
    assert user.status_code == 201
    with TestClient(app, headers=HEADERS) as reader:
        assert reader.post("/api/v1/auth/login", json={"username": "route-reader", "password": "1"}).is_success
        assert reader.post("/api/v1/auth/change-password", json={"current_password": "1", "password": "2"}).is_success
        assert reader.get(url).status_code == 404
        assert reader.get(asset["url"]).status_code == 404
        assert reader.put(url, json={"revision": saved["revision"], "name": "x", "operations": []}).status_code == 403
        result = admin.post(f"{url}/publish", json={"revision": saved["revision"]})
        assert result.status_code == 200, result.text
        frozen = result.json()
        assert frozen["status"] == "published"
        assert len(frozen["assets"]) == 2
        assert reader.get(url).json()["operations"] == frozen["operations"]
        assert reader.get(asset["url"]).content == source[6]
        assert reader.get(unused["asset"]["url"]).status_code == 404
        assert reader.get(next(item["url"] for item in frozen["assets"] if item["source"] == "bom")).content == source[6]
        assert reader.post(f"{url}/copy", json={"version_code": "V9"}).status_code == 403

    assert save(admin, frozen, []).json()["detail"]["code"] == "ROUTE_IMMUTABLE"
    clone = admin.post(f"{url}/copy", json={"version_code": "V2"})
    assert clone.status_code == 201, clone.text
    copy = clone.json()
    assert copy["status"] == "draft" and copy["bom_version_id"] == frozen["bom_version_id"]
    copy_asset = next(item for item in copy["assets"] if item["source"] == "upload")
    assert copy_asset["id"] != asset["id"] and admin.get(copy_asset["url"]).content == source[6]
    assert set(copy["operations"][2]["depends_on"]) == {fit["key"], mount["key"]}
    assert error_codes(save(admin, copy, [op("FOREIGN", media=[{"source": "upload", "id": asset["id"]}])])) == {"INVALID_MEDIA"}
    with Session(engine()) as session:
        for query in ("UPDATE process_route SET name='changed' WHERE id=:id",
                      "UPDATE process_operation SET name='changed' WHERE route_id=:id",
                      "DELETE FROM operation_material WHERE route_id=:id",
                      "DELETE FROM operation_dependency WHERE route_id=:id",
                      "DELETE FROM operation_media WHERE route_id=:id",
                      "DELETE FROM route_asset WHERE route_id=:id"):
            with pytest.raises(DBAPIError, match="immutable"):
                session.execute(text(query), {"id": ident})
            session.rollback()


def test_missing_object_blocks_publish_while_partial_allocation_warns(admin, published_bom):
    source = published_bom
    route = new(admin, source, "MISSING")
    url = f"{BASE}/{route['id']}"
    answer = admin.post(f"{url}/assets", data={"revision": route["revision"]},
                        files={"file": ("note.txt", b"workshop instructions")})
    assert answer.status_code == 201, answer.text
    uploaded = answer.json()
    route["revision"] = uploaded["revision"]
    asset_id = uploaded["asset"]["id"]
    saved = save(admin, route, [op("FIT", materials=[material(source[4][0], "1.25")],
                                  media=[{"source": "upload", "id": asset_id}])])
    assert saved.status_code == 200, saved.text
    report = admin.get(f"{url}/validation").json()
    assert report["errors"] == [] and report["warnings"][0]["code"] == "PARTIAL_ALLOCATION"
    with Session(engine()) as db:
        key = db.scalar(text("SELECT object_key FROM route_asset WHERE id=:id"), {"id": asset_id})
    storage.remove([key])
    result = admin.post(f"{url}/publish", json={"revision": saved.json()["revision"]})
    assert error_codes(result) == {"MISSING_MEDIA_OBJECT"}
    assert admin.get(url).json()["status"] == "draft"
