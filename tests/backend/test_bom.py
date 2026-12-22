from collections import Counter
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener
from xml.etree import ElementTree
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.bootstrap import initialize_admin
from app.config import settings
from app.db import engine
from app.main import app
from app.modules.bom import storage
from app.modules.bom.importer import parse_import
from app.modules.bom.schemas import Mapping

API = "/api/v1"
HEADERS = {"X-MES-Request": "1"}
ROOT = "http://schemas.openxmlformats.org"
DOC = f"{ROOT}/officeDocument/2006/relationships"
PKG = f"{ROOT}/package/2006/relationships"
MAIN = f"{ROOT}/spreadsheetml/2006/main"
DRAW = f"{ROOT}/drawingml/2006/spreadsheetDrawing"
SAMPLE_MAPPING = Mapping(
    sheet="Sheet1", hierarchy="markers", marker_columns=list("BCDEFG"),
    default_unit="件", columns={
        "name": "O", "fallback_name": "H", "material_key": "H", "specification": "M",
        "quantity": "U", "source_total": "K", "position": "A", "code": "P",
    },
)


def rels(*rows):
    return f'<Relationships xmlns="{PKG}">' + "".join(
        f'<Relationship Id="{id_}" Type="{DOC}/{kind}" Target="{filename}"/>'
        for id_, kind, filename in rows
    ) + "</Relationships>"


def workbook(rows, with_drawings=False):
    sheet_rows = []
    for line, values in enumerate(rows, 1):
        cells = "".join(
            f'<c r="{col}{line}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
            for col, value in values.items()
        )
        sheet_rows.append(f'<row r="{line}">{cells}</row>')
    drawing = '<drawing r:id="geometry"/>' if with_drawings else ""
    result = BytesIO()
    with ZipFile(result, "w") as zipped:
        zipped.writestr("_rels/.rels", rels(("book", "officeDocument", "xl/workbook.xml")))
        zipped.writestr("xl/workbook.xml", f'<workbook xmlns="{MAIN}" xmlns:r="{DOC}">'
                        '<sheets><sheet name="Assembly" sheetId="1" r:id="Tab1"/></sheets></workbook>')
        zipped.writestr("xl/_rels/workbook.xml.rels", rels(("Tab1", "worksheet", "worksheets/tab.xml")))
        zipped.writestr("xl/worksheets/tab.xml", f'<worksheet xmlns="{MAIN}" xmlns:r="{DOC}"><sheetData>'
                        + "".join(sheet_rows) + f'</sheetData>{drawing}</worksheet>')
        if with_drawings:
            zipped.writestr("xl/worksheets/_rels/tab.xml.rels", rels(("geometry", "drawing", "../drawings/shape.xml")))
            parts = []
            for row in (1, 98):
                parts.append(f"<oneCellAnchor><from><row>{row}</row><col>8</col></from>"
                             '<pic><a:blip r:embed="embedded"/></pic></oneCellAnchor>')
            zipped.writestr("xl/drawings/shape.xml",
                            f'<wsDr xmlns="{DRAW}" xmlns:a="{ROOT}/drawingml/2006/main" xmlns:r="{DOC}">'
                            + "".join(parts) + "</wsDr>")
            zipped.writestr("xl/drawings/_rels/shape.xml.rels", rels(("embedded", "image", "../media/photo.png")))
            data = BytesIO()
            Image.new("RGB", (3, 2), (30, 150, 120)).save(data, format="PNG")
            zipped.writestr("xl/media/photo.png", data.getvalue())
    return result.getvalue()


def test_anchored_image_and_missing_dispimg():
    content = workbook([
        {"A": "Depth", "D": "Part", "F": "Amount", "G": "Unit"},
        {"A": "1", "D": "Valve", "F": "3", "G": "pcs"},
        {"A": "2", "D": "Seal", "F": "1e-1", "G": "mm", "I": '=DISPIMG("ID_missing",1)'},
    ], with_drawings=True)
    mapping = Mapping(sheet="Assembly", base_level=1, allowed_units=["mm", "pcs"],
                      columns={"level": "A", "name": "D", "quantity": "F", "unit": "G"})
    result = parse_import(content, mapping)
    assert result.report.node_count == 2 and result.report.error_count == 0
    assert result.report.images_mapped == 1 and result.report.images_failed == 2
    assert result.nodes[0].pictures[0].cell == "I2"
    assert result.nodes[1].parent == "row:2"
    assert str(result.nodes[1].cumulative) == "0.3"
    assert {(issue.code, issue.cell) for issue in result.report.issues} == {
        ("DISPIMG_UNRESOLVED", "I3"), ("IMAGE_ROW_UNMAPPED", "I99"),
    }


def test_parent_key_out_of_order_and_invalid_values():
    mapping = Mapping(sheet="Assembly", hierarchy="parent", default_unit="pcs",
                      allowed_units=["pcs"], columns={
                          "name": "A", "quantity": "B", "position": "C", "parent": "D",
                          "unit": "E", "code": "F",
                      })
    rows = [
        {"A": "Item", "B": "Qty", "C": "Position", "D": "Parent", "E": "Unit", "F": "Code"},
        {"A": "Screw", "B": "4", "C": "A-1", "D": "A", "F": "SC"},
        {"A": "Assembly", "B": "2", "C": "A"},
        {"A": "Screw revision", "B": "6", "C": "B-1", "D": "A", "F": "sc"},
        {"A": "Cut", "B": "1", "C": "fault", "D": "fault"},
        {"A": "Missing parent", "B": "1", "C": "orphan", "D": "absent"},
        {"A": "Bad", "B": "0", "C": "invalid", "E": "??"},
    ]
    result = parse_import(workbook(rows), mapping)
    assert [node.position for node in result.nodes] == ["A", "A-1", "B-1"]
    assert [node.cumulative for node in result.nodes] == [2, 8, 12]
    assert result.nodes[1].material_key == result.nodes[2].material_key
    assert {issue.code for issue in result.report.issues} == {
        "UNREACHABLE_PARENT", "PARENT_NOT_FOUND", "INVALID_UNIT", "INVALID_QUANTITY",
    }


@pytest.fixture(scope="module")
def bucket(migrate_isolated_schema):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("S3_BUCKET", f"mes-bom-test-{uuid4().hex}")
        settings.cache_clear()
        storage.s3.cache_clear()
        storage.ensure_bucket()
        yield
        cfg = settings()
        objects = storage.s3().list_objects_v2(Bucket=cfg.s3_bucket).get("Contents", [])
        storage.remove([obj["Key"] for obj in objects])
        storage.s3().delete_bucket(Bucket=cfg.s3_bucket)
    settings.cache_clear()
    storage.s3.cache_clear()


@pytest.fixture(scope="module")
def admin(bucket):
    initialize_admin("a", "BOM Admin", "1")
    with TestClient(app, headers=HEADERS) as api:
        assert api.post(f"{API}/auth/login", json={"username": "a", "password": "1"}).status_code == 200
        assert api.get(f"{API}/bom/models").status_code == 200
        assert api.post(f"{API}/auth/change-password", json={"current_password": "1", "password": "2"}).status_code == 204
        yield api


def upload(api, suffix, mapping, content):
    product = api.post(f"{API}/bom/models", json={"code": suffix, "name": "General Assembly"})
    assert product.status_code == 201, product.text
    model_id = product.json()["id"]
    response = api.post(f"{API}/bom/versions/import", files={"file": ("assembly.xlsx", content)}, data={
        "configuration": mapping.model_dump_json(), "model_id": model_id, "version_code": "V1",
    })
    assert response.status_code == 201, response.text
    return model_id, response.json()


def test_invalid_draft_cannot_publish_and_can_be_discarded(admin):
    content = workbook([
        {"A": "Level", "B": "Name", "C": "Qty"},
        {"A": "0", "B": "Valid root", "C": "1"},
        {"A": "1", "B": "Invalid leaf", "C": "-1"},
    ], with_drawings=True)
    mapping = Mapping(sheet="Assembly", default_unit="pcs", columns={"level": "A", "name": "B", "quantity": "C"})
    _, version = upload(admin, "draft-validation", mapping, content)
    url = f"{API}/bom/versions/{version['id']}"
    assert version["report"]["error_count"] == 1 and version["report"]["node_count"] == 1
    assert admin.post(f"{url}/publish").json()["detail"]["code"] == "BOM_VALIDATION_FAILED"
    assert admin.delete(url).status_code == 204
    assert admin.get(url).status_code == 404


def find_sample():
    directory = Path(os.environ.get("MES_BOM_FIXTURES", Path(__file__).resolve().parents[2] / "fixtures"))
    sample = directory / "电池BOM 20260715210216.xlsx"
    if not sample.is_file():
        pytest.skip("No real BOM workbook supplied")
    return sample


def sample_image_digests(content: bytes) -> dict[str, bytes]:
    with ZipFile(BytesIO(content)) as archive:
        relationships = ElementTree.fromstring(archive.read("xl/_rels/cellimages.xml.rels"))
        by_relationship = {rel.attrib["Id"]: rel.attrib["Target"] for rel in relationships}
        drawing = ElementTree.fromstring(archive.read("xl/cellimages.xml"))
        by_image = {}
        for picture in drawing.findall(f".//{{{DRAW}}}pic"):
            name = picture.find(f".//{{{DRAW}}}cNvPr").attrib["name"]
            embed = picture.find(f".//{{{ROOT}/drawingml/2006/main}}blip").attrib[f"{{{DOC}}}embed"]
            by_image[name] = sha256(archive.read("xl/" + by_relationship[embed])).digest()
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        return {cell.attrib["r"]: by_image[formula.text.split('"')[1]]
                for cell in sheet.findall(f".//{{{MAIN}}}c")
                if (formula := cell.find(f"{{{MAIN}}}f")) is not None and "DISPIMG" in (formula.text or "")}


def test_real_workbook_api_database_and_minio(admin):
    content = find_sample().read_bytes()
    response = admin.post(f"{API}/bom/workbooks/inspect", files={"file": ("sample.xlsx", content)})
    assert response.status_code == 200 and response.json()["columns"]["U"] == "$本级别数量"
    model_id, version = upload(admin, "real-workbook", SAMPLE_MAPPING, content)
    report = version["report"]
    assert report["node_count"] == 69 and report["material_count"] == 63
    assert report["repeated_positions"] == 6
    assert report["level_counts"] == {"0": 1, "1": 10, "2": 19, "3": 28, "4": 11}
    assert report["image_references"] == report["images_mapped"] == 69
    assert report["images_failed"] == 0 and report["unique_images"] == 63
    assert report["error_count"] == 0 and report["warning_count"] == 10

    url = f"{API}/bom/versions/{version['id']}"
    raw = admin.get(f"{url}/source")
    assert raw.content == content
    nodes = admin.get(f"{url}/nodes").json()
    by_id = {node["id"]: node for node in nodes}
    expected_images = sample_image_digests(content)
    assert len({node["position_key"] for node in nodes}) == 69
    assert sum(amount - 1 for amount in Counter(node["material_id"] for node in nodes).values()) == 6
    for node in nodes:
        parent = by_id.get(node["parent_id"])
        expected = int(node["quantity"]) * (int(parent["unit_quantity"]) if parent else 1)
        assert int(node["unit_quantity"]) == int(node["cumulative_quantity"]) == expected
        assert node["level"] == (parent["level"] + 1 if parent else 0)
        assert node["media_count"] == 1
        links = admin.get(f"{url}/nodes/{node['id']}/media").json()
        assert len(links) == 1
        image_cell = f"Q{node['source_row']}"
        assert links[0]["source_cell"] == image_cell
        assert sha256(admin.get(links[0]["url"]).content).digest() == expected_images[image_cell]

    first = nodes[0]
    detail = admin.get(f"{url}/nodes/{first['id']}").json()
    assert "DISPIMG" in detail["source_cells"]["Q"] and detail["source_row"] == 2
    image = detail["media"][0]
    assert image["source_cell"] == "Q2"
    blob = admin.get(image["url"])
    assert blob.status_code == 200 and blob.headers["content-type"] == "image/jpeg"
    cfg = settings()
    objects = storage.s3().list_objects_v2(Bucket=cfg.s3_bucket)["Contents"]
    assert len(objects) == 64
    anonymous_url = f"{cfg.s3_endpoint}/{cfg.s3_bucket}/{objects[0]['Key']}"
    with pytest.raises(HTTPError) as error:
        build_opener(ProxyHandler({})).open(anonymous_url, timeout=5)
    assert error.value.code == 403

    worker = admin.post(f"{API}/users", json={
        "username": "b", "display_name": "Worker", "roles": ["assembler"], "password": "q",
    })
    assert worker.status_code == 201
    with TestClient(app, headers=HEADERS) as phone:
        assert phone.get(image["url"]).status_code == 401
        assert phone.post(f"{API}/auth/login", json={"username": "b", "password": "q"}).status_code == 200
        assert phone.post(f"{API}/auth/change-password", json={"current_password": "q", "password": "e"}).status_code == 204
        assert phone.get(f"{API}/bom/models/{model_id}/versions").json() == []
        assert phone.get(f"{url}/nodes").status_code == 404
        assert phone.post(f"{url}/publish").status_code == 403
        published = admin.post(f"{url}/publish")
        assert published.json()["status"] == "published", published.text
        assert phone.get(image["url"]).content == blob.content
        assert phone.get(f"{url}/nodes/{first['id']}").json()["source_cells"] is None
        assert phone.get(f"{url}/source").status_code == 403

    assert admin.delete(url).status_code == 409
    with Session(engine()) as session:
        for query in (
            "UPDATE bom_version SET source_filename = 'changed' WHERE id = :id",
            "UPDATE bom_item SET quantity = 10 WHERE version_id = :id",
            "DELETE FROM bom_item_media WHERE version_id = :id",
            "UPDATE attachment SET filename = 'changed' WHERE version_id = :id",
        ):
            with pytest.raises(DBAPIError, match="immutable"):
                session.execute(text(query), {"id": version["id"]})
            session.rollback()


def test_standard_workbook_preserves_empty_s_and_r(admin):
    mapping = SAMPLE_MAPPING.model_copy(update={
        "columns": SAMPLE_MAPPING.columns.model_copy(update={
            "name": "S", "code": "R", "material_grade": "AF",
            "fallback_name": "O",
        }),
    })
    content = find_sample().read_bytes()
    _, version = upload(admin, "optional-standard-columns", mapping, content)
    report = version["report"]
    assert (report["error_count"], report["node_count"], report["images_mapped"]) == (0, 69, 69)
    url = f"{API}/bom/versions/{version['id']}"
    assert admin.post(f"{url}/publish").is_success
    nodes = admin.get(f"{url}/nodes").json()
    assert {node["source_row"] for node in nodes if not node["name"]} == {7, 14, 47, 55, 68}
    uncoded = [node for node in nodes if node["code"] is None]
    assert {node["source_row"] for node in uncoded} == {16, 59}
    assert len({node["material_id"] for node in uncoded}) == 2
    part = next(node for node in nodes if node["source_row"] == 3)
    assert part["name"] == "维修件外筒母扣接头"
    assert part["code"] == "-B-LZ-001-039_" and part["material_grade"] == "4145H"


def test_material_on_valid_bom_and_frozen_snapshot(admin):
    from app.modules.production.service import bom_requirements
    content = workbook([
        {"A": "Level", "O": "Alternative", "P": "Alternative code",
         "R": "Code", "S": "Name", "U": "Qty", "AF": "Material"},
        {"A": "0", "O": "Wrong name", "P": "Wrong ID", "R": "ROOT", "S": "Assembly", "U": "1"},
        {"A": "1", "O": "Wrong name", "P": "Wrong ID", "R": "X-02", "S": "Flange", "U": "2", "AF": " 316L "},
    ])
    mapping = Mapping(sheet="Assembly", default_unit="pcs", columns={
        "level": "A", "name": "S", "code": "R", "quantity": "U", "material_grade": "AF",
    })
    preview = admin.post(f"{API}/bom/workbooks/inspect", files={"file": ("sample.xlsx", content)})
    assert preview.json()["identity_sample"] == [
        {"row": 2, "name": "Assembly", "code": "ROOT", "material_grade": ""},
        {"row": 3, "name": "Flange", "code": "X-02", "material_grade": "316L"},
    ]
    _, version = upload(admin, "new-material-test", mapping, content)
    url = f"{API}/bom/versions/{version['id']}"
    assert version["report"]["error_count"] == 0
    assert admin.post(f"{url}/publish").is_success
    root, flange = admin.get(f"{url}/nodes").json()
    assert root["material_grade"] is None
    detail = admin.get(f"{url}/nodes/{flange['id']}").json()
    assert (detail["name"], detail["code"], detail["material_grade"]) == ("Flange", "X-02", "316L")
    with Session(engine()) as db:
        snapshots = {row["snapshot"]["name"]: row["snapshot"] for row in bom_requirements(db, version["id"])}
    assert snapshots["Flange"]["material_grade"] == "316L"
    assert snapshots["Assembly"]["material_grade"] is None

    no_grade = workbook([{"A": "Level", "R": "Code", "S": "Name", "U": "Qty"},
                         {"A": "0", "R": "ID", "S": "Part", "U": "1"}])
    assert parse_import(no_grade, mapping).report.error_count == 0


def test_standard_identity_columns_can_all_be_empty():
    content = workbook([
        {"A": "Level", "O": "Old name", "U": "Qty"},
        {"A": "0", "O": "Do not copy", "U": "1"},
        {"A": "1", "O": "Do not copy", "U": "2", "AF": "316L"},
        {"A": "1", "O": "Do not copy", "U": "4", "AF": "316L"},
    ])
    mapping = Mapping(sheet="Assembly", default_unit="pcs", columns={
        "level": "A", "name": "S", "code": "R", "quantity": "U", "fallback_name": "O", "material_grade": "AF",
    })
    result = parse_import(content, mapping)
    assert result.report.error_count == 0 and result.report.node_count == 3
    assert all(node.name == "" and node.code is None for node in result.nodes)
    assert len({node.material_key for node in result.nodes}) == 3
    assert result.nodes[1].material_grade == "316L"


def test_craftsman_configurations_and_subtotals():
    mapping = Mapping(sheet="Sheet1", craftsman=True, hierarchy="markers", marker_columns=list("BCDEFG"),
                      columns=dict(name="S", code="R", position="A", quantity="U", source_total="K",
                                   specification="M", material_grade="AF"), default_unit="件")
    parsed = parse_import(find_sample().read_bytes(), mapping)
    assert parsed.report.error_count == 0
    assert parsed.report.material_count == 65
    assert parsed.report.images_mapped == 69
    assert {i.code for i in parsed.report.issues} == {"CHECK_DRAWING"}
    parents = {p.parent for p in parsed.nodes}
    leaves = [p for p in parsed.nodes if p.position not in parents]
    assert len(leaves) == 60 and sum(p.cumulative for p in leaves) == 110
    screws = [p for p in leaves if p.row in (7, 14, 47, 68)]
    assert len({p.material_key for p in screws}) == 3
    assert screws[0].material_key == screws[1].material_key
    assert screws[0].cumulative + screws[1].cumulative == 13
