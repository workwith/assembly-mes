from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.db import engine
from app.main import app
from app.modules.assembly.models import AssemblyRecord
from app.modules.assembly.service import storage
from sqlalchemy.orm import Session

from test_production import HEADER, ROOT, ORDERS, act, admin, login, new_order, sources  # noqa: F401

ASSEMBLY = "/api/v1/assembly"


def make_photo(color):
    output = BytesIO()
    Image.new("RGB", (32, 24), color).save(output, "PNG")
    return ("photos", ("camera.png", output.getvalue(), "image/png"))


def send(client, path, action, *, key=None, photos=None, **fields):
    return client.post(f"{path}/commands", data={"request_key": key or str(uuid4()), "action": action, **fields},
                       files=photos)


def require(response, status):
    assert response.status_code == status, response.text
    return response.json()


def test_ten_units_execution_concurrency_photos_and_direct_completion(admin, sources, monkeypatch):
    order = new_order(admin, sources[0], "M4-BATCH", 10)
    order = require(act(admin, order, "issue"), 200)
    units = require(admin.get(f"{ORDERS}/{order['id']}/units"), 200)
    assert len(units) == 10
    first, other = units[:2]
    unit_id = first["id"]
    u = f"{ROOT}/units/{unit_id}"
    detail = require(admin.get(u), 200)
    a, b, qa = [task["id"] for task in detail["tasks"]]
    target = next(row["id"] for row in detail["materials"] if row["position_key"] == "A/SEAL")
    outsider_part = next(row["id"] for row in require(admin.get(f"{ROOT}/units/{other['id']}"), 200)["materials"]
                         if row["position_key"] == "A/SEAL")
    a_url, b_url, qa_url = [f"{ASSEMBLY}/devices/{unit_id}/tasks/{task_id}" for task_id in (a, b, qa)]

    people = {}
    for username, role in (("fit-m4", "assembler"), ("other-m4", "assembler")):
        person = require(admin.post("/api/v1/users", json={
            "username": username, "display_name": username, "password": "1", "roles": [role], "team_id": None,
        }), 201)
        people[username] = person["id"]
    assert all(task["assigned_user_id"] is None for task in detail["tasks"])

    with TestClient(app, headers=HEADER) as worker, TestClient(app, headers=HEADER) as colleague:
        login(worker, "fit-m4")
        login(colleague, "other-m4")
        qr = require(worker.get(f"{ASSEMBLY}/devices/resolve", params={"identifier": first["qr_id"]}), 200)
        assert qr["device"]["serial_no"] == first["serial_no"]
        assert [row["dependency_ready"] for row in qr["tasks"]] == [True, False, False]
        require(worker.get(f"{ASSEMBLY}/devices/resolve", params={"identifier": other["qr_id"]}), 200)
        first_page = require(colleague.get(f"{ASSEMBLY}/my-tasks"), 200)
        assert any(item["task"]["id"] == a and item["can_execute"] for item in first_page)
        require(send(admin, a_url, "install", requirement_id=target, quantity="1"), 403)
        assert require(send(worker, b_url, "install", requirement_id=target, quantity="1"), 409)["detail"]["code"] == "ASSEMBLY_DEPENDENCY"
        require(send(worker, a_url, "install", requirement_id=outsider_part, quantity="1"), 422)
        invalid = send(worker, a_url, "install", requirement_id=target, quantity="1",
                       photos=[("photos", ("broken.jpg", b"not an image", "image/jpeg"))])
        assert require(invalid, 422)["detail"]["code"] == "ASSEMBLY_PHOTO_INVALID"

        original_put = storage.put
        stored_keys = []

        def broken_put(key, content, content_type):
            stored_keys.append(key)
            if len(stored_keys) == 2:
                raise storage.StorageUnavailable
            original_put(key, content, content_type)

        failed_key = str(uuid4())
        with monkeypatch.context() as patch:
            patch.setattr(storage, "put", broken_put)
            failed = send(worker, a_url, "install", key=failed_key, requirement_id=target, quantity="4",
                          photos=[make_photo("red"), make_photo("blue")])
            require(failed, 503)
        require(worker.get(f"{a_url}/commands/{failed_key}"), 404)
        assert require(worker.get(a_url), 200)["parts"][0]["unit"]["installed"] == "0"
        assert len(stored_keys) == 2
        for object_key in stored_keys:
            with pytest.raises(storage.ClientError):
                storage.fetch(object_key)

        def race(keys, amount, pics=None, *, share=False):
            barrier = Barrier(2)

            def call(entry):
                index, key = entry
                person = colleague if share and index == 1 else worker
                with TestClient(app, headers=HEADER, cookies=dict(person.cookies)) as client:
                    barrier.wait(timeout=8)
                    return send(client, a_url, "install", key=key, requirement_id=target, quantity=amount, photos=pics)
            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(call, enumerate(keys)))

        key = str(uuid4())
        results = race([key, key], "4", [make_photo("red")])
        saved, duplicate = [require(response, 200) for response in results]
        assert duplicate == saved == require(worker.get(f"{a_url}/commands/{key}"), 200)
        assert saved["actor_id"] == people["fit-m4"] and saved["execution_round"] == 1 and saved["position_key"] == "A/SEAL"
        assert require(send(worker, a_url, "install", key=key, requirement_id=target, quantity="5"), 409)["detail"]["code"] == "ASSEMBLY_KEY_CONFLICT"
        assert sorted(item.status_code for item in race([str(uuid4()), str(uuid4())], "6", share=True)) == [200, 409]
        first_view = require(worker.get(a_url), 200)
        assert first_view["parts"][0]["task"] == {"required": "10", "installed": "10", "remaining": "0"}
        assert first_view["parts"][0]["order"]["installed"] == "10"
        assert worker.get(first_view["photos"][0]["url"]).headers["content-type"] == "image/png"
        assert colleague.get(first_view["photos"][0]["url"]).headers["content-type"] == "image/png"
        require(colleague.get(f"{a_url}/commands/{key}"), 404)
        assert require(send(worker, a_url, "finish"), 409)["detail"]["code"] == "ASSEMBLY_PHOTOS_REQUIRED"

        change = require(admin.post(f"{u}/changes", json={"requirement_id": target, "quantity": "25", "reason": "Variant"}), 201)
        order = require(act(admin, order, "pause"), 200)
        require(admin.post(f"{u}/changes/{change['id']}/review", json={"decision": "approve", "note": "Checked"}), 200)
        assert require(send(worker, a_url, "finish"), 409)["detail"]["code"] == "ASSEMBLY_ORDER_NOT_ACTIVE"
        order = require(act(admin, order, "resume"), 200)
        assert require(send(worker, a_url, "finish", photos=[make_photo("blue")]), 409)["detail"]["code"] == "ASSEMBLY_UNALLOCATED"
        order = require(act(admin, order, "pause"), 200)
        allocation = {"requirement_id": target, "task_id": b, "quantity": "1", "reason": "Explicit allocation"}
        require(admin.post(f"{ASSEMBLY}/devices/{unit_id}/allocations", json=allocation), 201)
        require(admin.post(f"{ASSEMBLY}/devices/{unit_id}/allocations", json=allocation), 422)
        order = require(act(admin, order, "resume"), 200)
        assert require(send(worker, a_url, "finish", photos=[make_photo("blue")]), 200)["result_status"] == "completed"
        assert require(worker.get(b_url), 200)["parts"][0]["task"]["required"] == "15"
        assert require(send(worker, b_url, "install", requirement_id=target, quantity="16"), 409)["detail"]["code"] == "ASSEMBLY_OVER_QUANTITY"
        handoff = require(send(colleague, b_url, "install", requirement_id=target, quantity="15"), 200)
        assert handoff["actor_id"] == people["other-m4"]
        assert require(send(worker, b_url, "finish"), 409)["detail"]["code"] == "ASSEMBLY_PHOTOS_REQUIRED"
        require(send(worker, b_url, "finish", photos=[make_photo("green")]), 200)
        assert require(worker.get(qa_url), 200)["dependency_ready"]
        require(send(worker, qa_url, "inspect"), 422)
        conclude = require(send(worker, qa_url, "finish", photos=[make_photo("white")]), 200)
        assert conclude["actor_id"] == people["fit-m4"] and conclude["result_status"] == "completed"
        assert require(worker.get(f"{qa_url}/commands/{conclude['request_key']}"), 200) == conclude
        updated = require(worker.get(b_url), 200)
        assert updated["device"]["assembly_status"] == "completed"
        assert updated["device"]["experiment_status"] == "not_run" and updated["device"]["release_status"] == "pending"
        assert updated["parts"][0]["unit"]["installed"] == "25"
        assert updated["parts"][0]["order"] == {"required": "241", "installed": "25", "remaining": "216"}
        require(admin.put(f"/api/v1/users/{people['other-m4']}", json={
            "display_name": "other-m4", "active": False, "roles": ["assembler"],
        }), 200)
        require(send(colleague, qa_url, "finish", photos=[make_photo("purple")]), 401)
        assert require(admin.get(f"{ROOT}/units/{other['id']}"), 200)["assembly_status"] == "not_started"
    with Session(engine()) as db:
        rows = list(db.scalars(select(AssemblyRecord).where(AssemblyRecord.unit_id == unit_id,
                                                           AssemblyRecord.kind == "install").order_by(AssemblyRecord.id)))
        assert [row.quantity for row in rows] == [4, 6, 15]
        assert rows[0].actor_id == people["fit-m4"] and rows[-1].actor_id == people["other-m4"]


def test_migration_preserves_evidence_and_converts_waiting_tasks(admin, sources):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    order = new_order(admin, sources[0], "LEGACY-WAITING", 2)
    require(act(admin, order, "issue"), 200)
    units = require(admin.get(f"{ORDERS}/{order['id']}/units"), 200)
    config = Config("alembic.ini")
    command.downgrade(config, "0005_assembly")
    try:
        with engine().begin() as connection:
            actor_id = connection.scalar(text("""
                INSERT INTO sys_user (username, display_name, password_hash, active, must_change_password)
                VALUES ('legacy-inspector', 'Legacy', 'unused', true, false) RETURNING id
            """))
            connection.execute(text("INSERT INTO sys_user_role VALUES (:actor, 'inspector')"), {"actor": actor_id})
            tasks = []
            for unit in units:
                task_id = connection.scalar(text("""
                    UPDATE execution_task SET status = 'awaiting_inspection', assigned_user_id = :actor
                    WHERE unit_id = :unit AND sequence = 10 RETURNING id
                """), {"unit": unit["id"], "actor": actor_id})
                tasks.append(task_id)
                record_id = connection.scalar(text("""
                    INSERT INTO assembly_record (unit_id, task_id, kind, request_key, fingerprint, actor_id,
                        execution_round, result_status)
                    VALUES (:unit, :task, 'finish', :key, 'legacy', :actor, 1, 'awaiting_inspection') RETURNING id
                """), {"unit": unit["id"], "task": task_id, "key": uuid4(), "actor": actor_id})
                if unit == units[0]:
                    for i in range(2):
                        connection.execute(text("""
                            INSERT INTO assembly_photo (record_id, object_key, sha256, filename, content_type, size)
                            VALUES (:id, :key, :hash, 'legacy.png', 'image/png', 1)
                        """), {"id": record_id, "key": f"legacy/{i}", "hash": str(i) * 64})
    finally:
        command.upgrade(config, "head")
    with engine().connect() as connection:
        assert connection.execute(text("SELECT role_code FROM sys_user_role WHERE user_id = :actor"),
                                  {"actor": actor_id}).scalars().all() == ["assembler"]
        for task_id, expected in zip(tasks, ("completed", "in_progress")):
            assert connection.scalar(text("SELECT status FROM execution_task WHERE id = :id"), {"id": task_id}) == expected
            assert connection.scalar(text("""
                SELECT result_status FROM assembly_record WHERE task_id = :id
            """), {"id": task_id}) == "awaiting_inspection"
            assert connection.scalar(text("""
                SELECT count(*) FROM audit_log WHERE action='assembly.direct_completion_migrated' AND target_id=:id
            """), {"id": task_id}) == 1
