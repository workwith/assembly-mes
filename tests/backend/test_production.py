from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.bootstrap import initialize_admin
from app.db import engine
from app.main import app
from app.modules.bom.models import BomItem, BomVersion, Material, ProductModel
from app.modules.identity.models import User
from app.modules.production import api as production_api

ROOT = "/api/v1/production"
ORDERS = f"{ROOT}/orders"
HEADER = {"X-MES-Request": "1"}


def login(client, username):
    response = client.post("/api/v1/auth/login", json={"username": username, "password": "1"})
    assert response.is_success, response.text
    response = client.post("/api/v1/auth/change-password", json={"current_password": "1", "password": "2"})
    assert response.is_success, response.text


@pytest.fixture(scope="module")
def admin(migrate_isolated_schema):
    initialize_admin("production-admin", "Admin", "1")
    with TestClient(app, headers=HEADER) as client:
        login(client, "production-admin")
        yield client


@pytest.fixture(scope="module")
def sources(admin):
    with Session(engine()) as db, db.begin():
        owner = db.scalar(select(User.id).where(User.username == "production-admin"))
        model = ProductModel(code="POSITION-MODEL", name="Position fixture")
        material = Material(identity_key="d" * 64, code="COMMON", name="Repeated component", unit="pcs")
        db.add_all([model, material])
        db.flush()
        boms = [BomVersion(
            product_model_id=model.id, version_code=code, status="draft", source_filename="fixture.xlsx",
            mapping={}, report={}, created_by=owner,
        ) for code in ("BOM-A", "BOM-B")]
        db.add_all(boms)
        db.flush()
        bom_id, other_bom_id, model_id = boms[0].id, boms[1].id, model.id

        def item(position, level, local, total, parent=None):
            node = BomItem(version_id=bom_id, parent_id=parent, material_id=material.id,
                source_row=level * 10 + len(position) + (20 if "B" in position else 0),
                source_cells={}, position_key=position, level=level, name=position, code="COMMON", unit="pcs",
                quantity=local, cumulative_quantity=total, unit_quantity=total, instruction=f"Fit at {position}")
            db.add(node)
            db.flush()
            return node.id

        root = item("ROOT", 0, 2, 2)
        branch_a = item("A", 1, 3, 6, root)
        branch_b = item("B", 1, 2, 4, root)
        seal_a = item("A/SEAL", 2, 4, 24, branch_a)
        seal_b = item("B/SEAL", 2, 4, 16, branch_b)
        for version in boms:
            version.status = "published"
            version.published_at = db.execute(text("SELECT now()")).scalar_one()
            version.published_by = owner
    created = admin.post("/api/v1/routing/routes", json={
        "product_model_id": model_id, "bom_version_id": bom_id, "code": "FLOW", "version_code": "V1", "name": "Flow",
    })
    assert created.is_success, created.text
    route = created.json()
    a, b, c = [str(uuid4()) for _ in range(3)]
    ops = [
        {"key": a, "code": "A", "name": "Fit", "sequence": 10, "role_code": "assembler", "workstation": "M1",
         "instruction": "Check fit", "photo_required": True, "min_photos": 2, "quantity_confirmation": True,
         "materials": [{"bom_item_id": seal_a, "purpose": "install", "quantity": "10", "critical": True}]},
        {"key": b, "code": "B", "name": "Secure", "sequence": 20, "depends_on": [a],
         "materials": [{"bom_item_id": seal_a, "purpose": "install", "quantity": "14"}]},
        {"key": c, "code": "QA", "name": "Inspect", "sequence": 30, "role_code": "inspector",
         "depends_on": [b], "inspection_required": True,
         "materials": [{"bom_item_id": seal_a, "purpose": "inspect"}, {"bom_item_id": seal_b, "purpose": "inspect"}]},
    ]
    updated = admin.put(f"/api/v1/routing/routes/{route['id']}",
                        json={"name": "Flow", "revision": route["revision"], "operations": ops})
    assert updated.is_success, updated.text
    revision = updated.json()["revision"]
    published = admin.post(f"/api/v1/routing/routes/{route['id']}/publish", json={"revision": revision})
    assert published.is_success, published.text
    return {"product_model_id": model_id, "bom_version_id": bom_id, "route_id": route["id"]}, other_bom_id


def new_order(admin, source, code, count=10):
    result = admin.post(ORDERS, json={**source, "code": code, "name": "Ten-device fixture", "planned_count": count})
    assert result.status_code == 201, result.text
    return result.json()


def act(client, item, action, **data):
    return client.post(f"{ORDERS}/{item['id']}/{action}", json={"revision": item["revision"], **data})


def test_snapshot_and_concurrent_issue(admin, sources):
    source, other_bom = sources
    wrong = admin.post(ORDERS, json={**source, "bom_version_id": other_bom, "code": "WRONG",
                                    "name": "Wrong", "planned_count": 1})
    assert wrong.json()["detail"]["code"] == "ORDER_ROUTE_INVALID"
    order = new_order(admin, source, "BATCH-10", 9)
    assert act(admin, order, "pause").status_code == 409
    put = admin.put(f"{ORDERS}/{order['id']}", json={
        **source, "name": "Revised", "planned_count": 10, "revision": order["revision"],
    })
    assert put.status_code == 200, put.text
    order = put.json()

    barrier = Barrier(2)
    cookies = dict(admin.cookies)

    def simultaneous_issue():
        with TestClient(app, headers=HEADER, cookies=cookies) as client:
            barrier.wait(timeout=8)
            return act(client, order, "issue")

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = [pool.submit(simultaneous_issue) for _ in range(2)]
        assert [call.result().status_code for call in responses] == [200, 200]
        assert [call.result().json()["unit_count"] for call in responses] == [10, 10]
    assert act(admin, order, "issue").json()["unit_count"] == 10
    units = admin.get(f"{ORDERS}/{order['id']}/units").json()
    assert [item["serial_no"] for item in units] == [f"BATCH-10-{index:03d}" for index in range(1, 11)]
    assert len({item["qr_id"] for item in units}) == 10
    all_task_ids = set()
    all_requirement_ids = set()
    for unit in units:
        detail = admin.get(f"{ROOT}/units/{unit['id']}").json()
        assert detail["assembly_status"] == "not_started"
        assert detail["experiment_status"] == "not_run" and detail["release_status"] == "pending"
        tasks = detail["tasks"]
        assert len(tasks) == 3 and tasks[1]["predecessor_ids"] == [tasks[0]["id"]]
        assert tasks[2]["predecessor_ids"] == [tasks[1]["id"]]
        assert tasks[0]["snapshot"]["min_photos"] == 2 and tasks[0]["snapshot"]["quantity_confirmation"]
        assert tasks[2]["snapshot"]["inspection_required"]
        assert all(task["unit_id"] == unit["id"] and task["status"] == "pending" for task in tasks)
        all_task_ids.update(task["id"] for task in tasks)
        materials = {row["position_key"]: row for row in detail["materials"]}
        assert materials["A/SEAL"]["base_quantity"] == materials["A/SEAL"]["allocated_quantity"] == "24"
        assert materials["B/SEAL"]["base_quantity"] == "16"
        assert materials["B/SEAL"]["allocated_quantity"] == "0"
        assert materials["A/SEAL"]["snapshot"]["code"] == materials["B/SEAL"]["snapshot"]["code"]
        assert tasks[2]["materials"][0]["quantity"] is None
        all_requirement_ids.update(row["id"] for row in detail["materials"])
    assert len(all_task_ids) == 30 and len(all_requirement_ids) == 50
    assert admin.get(f"{ORDERS}/{order['id']}").json()["progress"] == {
        "total_tasks": 30, "completed_tasks": 0, "percent": 0,
    }
    with Session(engine()) as db:
        assert db.scalar(text("SELECT count(*) FROM audit_log WHERE action='production.order_issued' AND target_id=:id"),
                         {"id": order["id"]}) == 1


def test_failed_generation_rolls_back(admin, sources, monkeypatch):
    order = new_order(admin, sources[0], "ROLLBACK", 2)
    original = production_api.generate_units

    def fail_after_writes(db, item):
        original(db, item)
        raise HTTPException(503, detail={"code": "TEST_GENERATION_FAILURE"})

    monkeypatch.setattr(production_api, "generate_units", fail_after_writes)
    assert act(admin, order, "issue").status_code == 503
    assert admin.get(f"{ORDERS}/{order['id']}/units").json() == []
    assert admin.get(f"{ORDERS}/{order['id']}").json()["status"] == "draft"


def test_changes_and_mobile_are_unit_scoped(admin, sources):
    order = new_order(admin, sources[0], "SCOPED", 2)
    order = act(admin, order, "issue").json()
    units = admin.get(f"{ORDERS}/{order['id']}/units").json()
    left, right = [admin.get(f"{ROOT}/units/{item['id']}").json() for item in units]
    target = next(item for item in left["materials"] if item["position_key"] == "A/SEAL")
    u = f"{ROOT}/units/{left['id']}"
    task = left["tasks"][0]
    for username, role in (("prod-worker", "assembler"), ("prod-inspector", "inspector")):
        user = admin.post("/api/v1/users", json={"username": username, "display_name": username, "password": "1", "roles": [role]})
        assert user.is_success, user.text
    users = {item["username"]: item["id"] for item in admin.get("/api/v1/users").json()}
    assignment = f"{u}/tasks/{task['id']}/assignment"
    assert admin.put(assignment, json={"user_id": users["prod-inspector"]}).status_code == 422
    assert admin.put(assignment, json={"user_id": users["prod-worker"]}).status_code == 200

    bad = admin.post(f"{u}/changes", json={"requirement_id": target["id"], "quantity": "23", "reason": "Below allocated"})
    assert bad.json()["detail"]["code"] == "CONFIG_BELOW_ALLOCATION"
    change = admin.post(f"{u}/changes", json={"requirement_id": target["id"], "quantity": "25", "reason": "Custom configuration"}).json()
    review = f"{u}/changes/{change['id']}/review"
    assert admin.post(review, json={"decision": "approve", "note": "Checked"}).json()["detail"]["code"] == "CONFIG_REQUIRES_PAUSE"
    assert act(admin, order, "close", reason="Pending").json()["detail"]["code"] == "ORDER_PENDING_CHANGES"
    order = act(admin, order, "pause").json()
    assert admin.post(review, json={"decision": "approve", "note": "Checked"}).json()["status"] == "approved"

    with TestClient(app, headers=HEADER) as worker:
        login(worker, "prod-worker")
        mine = worker.get(f"{ROOT}/mobile/my-tasks").json()
        assert len(mine) == 1 and mine[0]["task_id"] == task["id"] and not mine[0]["ready"]
        device_url = f"{ROOT}/mobile/devices/{left['qr_id']}"
        assert worker.get(device_url).status_code == 200
        assert len(worker.get(f"{device_url}/tasks").json()) == 3
        assert worker.get(f"{ROOT}/mobile/devices/{right['serial_no']}").status_code == 404
        assert worker.get(f"{device_url}/materials/{right['materials'][0]['id']}/media").status_code == 404
        snapshot = next(row for row in worker.get(f"{device_url}/materials").json() if row["id"] == target["id"])
        assert snapshot["base_quantity"] == "24" and snapshot["effective_quantity"] == "25"
        assert snapshot["snapshot"]["instruction"] == "Fit at A/SEAL"
        assert worker.post(f"{u}/changes", json={"requirement_id": target["id"], "quantity": "26", "reason": "Bypass"}).status_code == 403
        order = act(admin, order, "resume").json()
        assert worker.get(f"{ROOT}/mobile/my-tasks").json()[0]["ready"]
    unchanged = admin.get(f"{ROOT}/units/{right['id']}").json()
    assert unchanged["materials"] == right["materials"] and unchanged["tasks"] == right["tasks"]
    with Session(engine()) as db:
        with pytest.raises(DBAPIError, match="immutable"):
            db.execute(text("UPDATE execution_task SET snapshot='{}' WHERE id=:task"), {"task": task["id"]})
        db.rollback()
        with pytest.raises(DBAPIError, match="ck_unit_release_status"):
            db.execute(text("UPDATE production_unit SET release_status='released' WHERE id=:unit"), {"unit": left["id"]})
        db.rollback()
    assert act(admin, order, "close").json()["detail"]["code"] == "ORDER_CLOSE_REASON_REQUIRED"
    closed = act(admin, order, "close", reason="Administrative closure").json()
    assert closed["status"] == "closed" and act(admin, closed, "resume").status_code == 409
    device = admin.get(u).json()
    assert device["experiment_status"] == "not_run" and device["release_status"] == "pending"
