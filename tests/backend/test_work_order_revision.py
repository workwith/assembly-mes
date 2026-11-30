from io import BytesIO
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app

from test_production import HEADER, ORDERS, ROOT, act, admin, login, new_order, sources  # noqa: F401


def ok(response):
    assert response.is_success, response.text
    return response.json()


def publish_change(client, source, version, update):
    api = "/api/v1/routing/routes"
    draft = ok(client.post(f"{api}/{source}/copy", json={"version_code": version}))
    update(draft["operations"])
    saved = ok(client.put(f"{api}/{draft['id']}", json={
        "revision": draft["revision"], "name": draft["name"], "operations": draft["operations"],
    }))
    return ok(client.post(f"{api}/{saved['id']}/publish", json={"revision": saved["revision"]}))


def test_revise_reuses_draft_and_applies_only_to_unstarted_tasks(admin, sources):
    selected = sources[0]
    original = selected["route_id"]
    route_api = "/api/v1/routing/routes"
    first_draft = ok(admin.post(f"{route_api}/{original}/revise"))
    second_draft = ok(admin.post(f"{route_api}/{original}/revise"))
    assert first_draft["id"] == second_draft["id"] and first_draft["version_code"] == "V2"
    assert len(first_draft["operations"]) == 3

    order = new_order(admin, selected, "REVISE-A", 3)
    other = new_order(admin, selected, "REVISE-B", 1)
    order, other = [ok(act(admin, item, "issue")) for item in (order, other)]
    order_url = f"{ORDERS}/{order['id']}"
    units = ok(admin.get(f"{order_url}/units"))
    left, finished, right = [ok(admin.get(f"{ROOT}/units/{unit['id']}")) for unit in units]
    other_id = ok(admin.get(f"{ORDERS}/{other['id']}/units"))[0]["id"]
    external = ok(admin.get(f"{ROOT}/units/{other_id}"))
    first = left["tasks"][0]
    req = next(row for row in left["materials"] if row["position_key"] == "A/SEAL")
    operator = ok(admin.post("/api/v1/users", json={
        "username": "revision-worker", "display_name": "Workshop", "password": "1", "roles": ["assembler"],
    }))
    # Simulate a historical assignment and check that a role change preserves it.
    with Session(engine()) as db, db.begin():
        db.execute(text("UPDATE execution_task SET assigned_user_id=:actor WHERE id=:task"),
                   {"actor": operator["id"], "task": left["tasks"][1]["id"]})
    with TestClient(app, headers=HEADER) as operator_client:
        login(operator_client, "revision-worker")
        lock = f"/api/v1/assembly/devices/{left['id']}/tasks/{first['id']}/commands"
        image = BytesIO()
        Image.new("RGB", (8, 8), "green").save(image, "PNG")
        ok(operator_client.post(lock, data={
            "action": "install", "request_key": str(uuid4()), "requirement_id": req["id"], "quantity": "1",
        }, files={"photos": ("fixture.png", image.getvalue(), "image/png")}))
        assert operator_client.post(f"{order_url}/route-revision/preview", json={"route_id": original}).status_code == 403

    with Session(engine()) as db, db.begin():
        db.execute(text("UPDATE execution_task SET status='completed' WHERE unit_id=:unit"), {"unit": finished["id"]})
        db.execute(text("UPDATE production_unit SET assembly_status='completed' WHERE id=:unit"), {"unit": finished["id"]})

    a, b, c = first_draft["operations"]
    a["materials"][0]["instruction"] = "装配前检查密封面"
    b["name"] = "固定支架"
    b["role_code"] = "administrator"
    b["materials"][0]["quantity"] = "13"
    extra = {"key": str(uuid4()), "code": "FIN", "name": "复核固定间距", "sequence": 25,
             "depends_on": [b["key"]], "materials": [{**b["materials"][0], "quantity": "1"}]}
    first_draft["operations"].append(extra)
    saved = ok(admin.put(f"{route_api}/{first_draft['id']}", json={
        "name": first_draft["name"], "revision": first_draft["revision"], "operations": first_draft["operations"],
    }))
    revision = ok(admin.post(f"{route_api}/{saved['id']}/publish", json={"revision": saved["revision"]}))
    preview_url = f"{order_url}/route-revision/preview"
    apply_url = f"{order_url}/route-revision/apply"
    assert admin.post(preview_url, json={"route_id": revision["id"]}).json()["detail"]["code"] == "ROUTE_APPLY_REQUIRES_PAUSE"
    order = ok(act(admin, order, "pause"))

    def over_allocate(operations):
        operations[0]["materials"][0]["quantity"] = "7"
        operations[1]["materials"][0]["quantity"] = "17"

    invalid = publish_change(admin, original, "OVER", over_allocate)
    assert admin.post(preview_url, json={"route_id": invalid["id"]}).json()["detail"]["code"] == "ROUTE_APPLY_OVER_ALLOCATION"

    def modify_started_dependency(operations):
        key = str(uuid4())
        operations[0]["depends_on"] = [key]
        operations.append({"key": key, "code": "PRE", "name": "新前置", "sequence": 5})

    invalid = publish_change(admin, original, "BLOCK", modify_started_dependency)
    assert admin.post(preview_url, json={"route_id": invalid["id"]}).json()["detail"]["code"] == "ROUTE_APPLY_STARTED_DEPENDENCY"

    preview = ok(admin.post(preview_url, json={"route_id": revision["id"]}))
    assert [(len(x["added"]), len(x["updated"]), len(x["retained"])) for x in preview["devices"]] == [
        (1, 1, 2), (0, 0, 3), (1, 2, 1),
    ]
    assert admin.post(apply_url, json={
        "route_id": revision["id"], "token": "0" * 64, "reason": "假预览",
    }).json()["detail"]["code"] == "ROUTE_APPLY_STALE_PREVIEW"
    assert ok(admin.post(apply_url, json={
        "route_id": revision["id"], "token": preview["token"], "reason": "现场更正装配工艺",
    })) == preview
    view = ok(admin.get(order_url))
    assert view["status"] == "paused" and view["route_id"] == original and view["active_route_id"] == revision["id"]
    after_left = ok(admin.get(f"{ROOT}/units/{left['id']}"))
    after_right = ok(admin.get(f"{ROOT}/units/{right['id']}"))
    after_finished = ok(admin.get(f"{ROOT}/units/{finished['id']}"))
    assert after_left["tasks"][0]["status"] == "in_progress" and after_left["tasks"][0]["snapshot"] == first["snapshot"]
    assert after_left["tasks"][0]["materials"][0]["instruction"] == ""
    assert after_left["tasks"][1]["snapshot"]["name"] == "固定支架"
    assert after_left["tasks"][1]["id"] == left["tasks"][1]["id"]
    assert after_left["tasks"][1]["assigned_user_id"] == operator["id"]
    assert after_left["tasks"][1]["materials"][0]["quantity"] == "13"
    assert after_right["tasks"][0]["snapshot"]["name"] == first["snapshot"]["name"]
    assert after_right["tasks"][0]["materials"][0]["instruction"] == "装配前检查密封面"
    assert after_left["tasks"][2]["predecessor_ids"] == [after_left["tasks"][1]["id"]]
    assert after_finished["assembly_status"] == "completed" and len(after_finished["tasks"]) == 3
    assert ok(admin.get(f"{ROOT}/units/{other_id}")) == external
    assert ok(admin.get(f"{route_api}/{original}"))["operations"][0]["name"] == first["snapshot"]["name"]
    with Session(engine()) as db:
        assert db.scalar(text("SELECT quantity FROM assembly_record WHERE task_id=:id"), {"id": first["id"]}) == 1
        assert db.scalar(text("""
            SELECT count(*) FROM assembly_photo p JOIN assembly_record r ON p.record_id=r.id WHERE r.task_id=:id
        """), {"id": first["id"]}) == 1
        assert db.scalar(text("SELECT count(*) FROM work_order_route_revision WHERE order_id=:id"), {"id": order["id"]}) == 1
