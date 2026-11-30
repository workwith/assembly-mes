from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.modules.assembly.service import storage
from test_assembly import ASSEMBLY, make_photo, require, send
from test_production import HEADER, ORDERS, ROOT, act, admin, login, new_order, sources  # noqa: F401


def test_frozen_position_photo_requires_evidence_after_last_install(admin, sources, monkeypatch):
    source = sources[0]
    origin = f"/api/v1/routing/routes/{source['route_id']}"
    draft = require(admin.post(f"{origin}/revise"), 200)
    route = f"/api/v1/routing/routes/{draft['id']}"
    draft["operations"][0]["materials"][0]["photo_required"] = True
    inspection_link = draft["operations"][2]["materials"][0]
    inspection_link["photo_required"] = True
    update = {"revision": draft["revision"], "name": draft["name"], "operations": draft["operations"]}
    rejected = require(admin.put(route, json=update), 422)["detail"]
    assert any(item["code"] == "INVALID_MATERIAL_PHOTO_RULE" for item in rejected["issues"])
    inspection_link["photo_required"] = False
    saved = require(admin.put(route, json=update), 200)
    published = require(admin.post(f"{route}/publish", json={"revision": saved["revision"]}), 200)
    assert published["operations"][0]["materials"][0]["photo_required"] is True
    assert require(admin.get(origin), 200)["operations"][0]["materials"][0]["photo_required"] is False
    order = new_order(admin, {**source, "route_id": draft["id"]}, "PART-EVIDENCE", 2)
    order = require(act(admin, order, "issue"), 200)
    units = require(admin.get(f"{ORDERS}/{order['id']}/units"), 200)
    detail, other = [require(admin.get(f"{ROOT}/units/{unit['id']}"), 200) for unit in units]
    task, next_task = detail["tasks"][:2]
    target = task["materials"][0]["requirement_id"]
    other_target = other["tasks"][0]["materials"][0]["requirement_id"]
    assert task["materials"][0]["photo_required"]
    assert not next_task["materials"][0]["photo_required"]
    path = f"{ASSEMBLY}/devices/{detail['id']}/tasks/{task['id']}"
    require(admin.post("/api/v1/users", json={
        "username": "part-photo", "display_name": "Assembler", "password": "1", "roles": ["assembler"],
    }), 201)

    with TestClient(app, headers=HEADER) as worker:
        login(worker, "part-photo")
        assert require(send(worker, path, "evidence", requirement_id=target, note="安装备注"), 409)[
            "detail"]["code"] == "ASSEMBLY_PART_NOT_INSTALLED"
        require(send(worker, path, "evidence", note="未指定安装位置"), 422)
        require(send(worker, path, "evidence", requirement_id=target, note="   "), 422)
        assert require(send(worker, path, "evidence", requirement_id=target, photos=[make_photo("blue")]), 409)[
            "detail"]["code"] == "ASSEMBLY_PART_NOT_INSTALLED"
        assert require(send(worker, path, "evidence", requirement_id=other_target, photos=[make_photo("blue")]), 422)[
            "detail"]["code"] == "ASSEMBLY_PART_NOT_ALLOCATED"
        require(send(worker, path, "install", requirement_id=target, quantity="4", photos=[make_photo("red")]), 200)
        require(send(worker, path, "evidence", photos=[make_photo("blue"), make_photo("green")]), 200)
        require(send(worker, path, "install", requirement_id=target, quantity="6"), 200)
        note_key = str(uuid4())
        note = require(send(worker, path, "evidence", key=note_key, requirement_id=target, note=" 密封检查通过 "), 200)
        assert note["note"] == "密封检查通过" and note["quantity"] is None
        assert require(send(worker, path, "evidence", key=note_key, requirement_id=target, note="密封检查通过"), 200) == note
        assert require(send(worker, path, "evidence", key=note_key, requirement_id=target, note="另一个备注"), 409)[
            "detail"]["code"] == "ASSEMBLY_KEY_CONFLICT"
        missing = require(send(worker, path, "finish"), 409)["detail"]
        assert missing["code"] == "ASSEMBLY_PART_PHOTOS_REQUIRED" and "A/SEAL" in missing["message"]
        current = require(worker.get(path), 200)
        assert not current["can_finish"] and current["operation_photo_count"] == 2
        assert current["parts"][0]["has_completion_photo"] is False
        key = str(uuid4())
        receipt = require(send(worker, path, "evidence", key=key, requirement_id=target, note="拍照留档",
                               photos=[make_photo("purple")]), 200)
        assert receipt["position_key"] == "A/SEAL" and receipt["quantity"] is None
        assert require(send(worker, path, "evidence", key=key, requirement_id=target, note="拍照留档",
                            photos=[make_photo("purple")]), 200) == receipt
        saved = require(worker.get(path), 200)
        assert saved["can_finish"] and saved["parts"][0]["has_completion_photo"]
        assert saved["parts"][0]["task"]["installed"] == "10"
        assert [(entry["text"], entry["author"]) for entry in saved["parts"][0]["notes"]] == [
            ("拍照留档", "Assembler"), ("密封检查通过", "Assembler")]
        scoped = [photo for photo in saved["photos"] if photo["requirement_id"] == target]
        assert len(scoped) == 2
        assert worker.get(scoped[-1]["url"]).status_code == 200
        assert worker.get(scoped[-1]["url"].replace(f"/devices/{detail['id']}/", f"/devices/{other['id']}/")).status_code == 404
        original = scoped[-1]
        key = str(uuid4())
        removed = require(send(worker, path, "remove_photo", key=key, photo_id=original["id"]), 200)
        assert removed["position_key"] == "A/SEAL"
        assert require(send(worker, path, "remove_photo", key=key, photo_id=original["id"]), 200) == removed
        assert require(send(worker, path, "remove_photo", photo_id=original["id"]), 409)["detail"]["code"] == "ASSEMBLY_PHOTO_CHANGED"
        assert worker.get(original["url"]).status_code == 200
        assert not require(worker.get(path), 200)["can_finish"]
        assert require(send(worker, path, "finish"), 409)["detail"]["code"] == "ASSEMBLY_PART_PHOTOS_REQUIRED"
        require(send(worker, path, "evidence", requirement_id=target, photos=[make_photo("purple")]), 200)
        assert require(send(worker, path, "finish"), 200)["result_status"] == "completed"
        appended = require(send(worker, path, "evidence", requirement_id=target, note="完工后复核"), 200)
        assert appended["result_status"] == "completed"
        require(send(worker, path, "evidence", requirement_id=target, note="附新照片",
                     photos=[make_photo("black")]), 409)
        admin_view = require(admin.get(path), 200)
        assert admin_view["parts"][0]["notes"][0]["text"] == "完工后复核"
        saved = require(worker.get(path), 200)
        active_part = next(photo for photo in reversed(saved["photos"]) if photo["requirement_id"] == target)
        whole = next(photo for photo in saved["photos"] if photo["requirement_id"] is None)
        assert saved["can_change_photos"]
        assert require(send(worker, path, "remove_photo", photo_id=whole["id"]), 409)["detail"]["code"] == "ASSEMBLY_TASK_STATE"
        require(send(admin, path, "replace_photo", photo_id=whole["id"], photos=[make_photo("orange")]), 403)

        def fail_upload(*args):
            raise storage.StorageUnavailable

        with monkeypatch.context() as patch:
            patch.setattr(storage, "put", fail_upload)
            require(send(worker, path, "replace_photo", photo_id=whole["id"], photos=[make_photo("orange")]), 503)
        assert require(worker.get(path), 200)["photos"] == saved["photos"]
        for photo, color in ((whole, "orange"), (active_part, "yellow")):
            key = str(uuid4())
            replacement = require(send(worker, path, "replace_photo", key=key, photo_id=photo["id"], photos=[make_photo(color)]), 200)
            assert require(worker.get(f"{path}/commands/{key}"), 200) == replacement
            assert require(send(worker, path, "replace_photo", key=key, photo_id=photo["id"], photos=[make_photo(color)]), 200) == replacement
            assert replacement["result_status"] == "completed"
            assert worker.get(photo["url"]).status_code == 200
        current = require(worker.get(path), 200)
        assert current["task"]["status"] == "completed"
        assert current["operation_photo_count"] == saved["operation_photo_count"]
        assert current["parts"][0]["has_completion_photo"]
        assert current["parts"][0]["task"]["installed"] == "10"
        assert {whole["id"], active_part["id"]}.isdisjoint(photo["id"] for photo in current["photos"])
