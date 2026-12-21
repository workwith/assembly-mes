import json
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from test_assembly import make_photo, require
from test_production import HEADER, admin, login  # noqa: F401


def test_spare_categories_location_stock_and_private_photo(admin):
    base = "/api/v1/warehouse"
    category = require(admin.post(f"{base}/categories", json={"name": "  轴承  "}), 201)
    assert category["name"] == "轴承"
    require(admin.post(f"{base}/categories", json={"name": "轴承"}), 409)
    assert category in require(admin.get(f"{base}/categories"), 200)
    stock = dict(category_id=category["id"], name="滚珠轴承", specification="6203-2RS",
                 rack="A", level="2", slot="03", quantity=8)
    _, picture = make_photo("purple")
    first = require(admin.post(f"{base}/spares", data={"payload": json.dumps(stock)},
                               files={"photo": picture}), 201)
    assert first["slot"] == "03" and first["revision"] == 1
    photo_url = first["photo_url"]
    assert admin.get(photo_url).content == picture[1]
    require(admin.post(f"{base}/spares", data={"payload": json.dumps(stock)}), 409)
    require(admin.post(f"{base}/spares", data={"payload": json.dumps({**stock, "rack": "B"})}), 201)
    results = require(admin.get(f"{base}/spares", params={"query": "6203", "rack": "A",
                                                          "category_id": category["id"]}), 200)
    assert results["items"] == [first] and results["total"] == 1
    assert require(admin.get(f"{base}/spares", params={"limit": 1, "offset": 1}), 200)["items"] == [first]
    assert require(admin.get(f"{base}/spares", params={"query": "%"}), 200)["total"] == 0

    path = f"{base}/spares/{first['id']}"
    edited = {**stock, "quantity": 0, "revision": first["revision"]}
    updated = require(admin.put(path, data={"payload": json.dumps(edited)}), 200)
    assert updated["quantity"] == 0 and updated["revision"] == 2
    assert admin.get(updated["photo_url"]).content == picture[1]
    require(admin.put(path, data={"payload": json.dumps(edited)}), 409)
    require(admin.put(path, data={"payload": json.dumps({**edited, "quantity": -1, "revision": 2})}), 422)

    worker_name = f"stock-no-access-{uuid4().hex[:8]}"
    require(admin.post("/api/v1/users", json={"username": worker_name, "display_name": worker_name,
                                               "password": "1", "roles": ["assembler"]}), 201)
    with TestClient(app, headers=HEADER) as worker:
        login(worker, worker_name)
        require(worker.get(f"{base}/spares"), 403)
        require(worker.get(photo_url), 403)
        require(worker.post(f"{base}/categories", json={"name": "越权分类"}), 403)


def test_warehouse_mobile_access_optional_fields_and_arrivals(admin, monkeypatch):
    from app.modules.bom import storage

    base = "/api/v1/warehouse"
    account = require(admin.post("/api/v1/users", json={
        "username": "warehouse1", "display_name": "库管员", "password": "1", "roles": ["warehouse"],
    }), 201)
    with TestClient(app, headers=HEADER) as worker:
        profile = require(worker.post("/api/v1/auth/login", json={"username": "warehouse1", "password": "1"}), 200)
        assert profile["permissions"] == ["warehouse.manage"]
        require(worker.get("/api/v1/users"), 403)
        require(worker.get("/api/v1/assembly/my-tasks"), 403)
        require(worker.post(f"{base}/spares", data={"payload": '{"name":"  "}'}), 422)
        stock = require(worker.post(f"{base}/spares", data={"payload": '{"name":"工具"}'}), 201)
        assert stock["category_id"] is None and stock["quantity"] == 0 and stock["slot"] == ""
        path = f"{base}/spares/{stock['id']}"
        body = {"payload": json.dumps({"name": "工具", "revision": 1, "quantity": 3, "rack": "C"})}
        require(worker.put(path, data=body), 200)
        require(admin.put(path, data=body), 409)
        detail = require(admin.get(path), 200)
        assert detail["operator_name"] == "库管员" and detail["created_at"]
        assert detail["quantity"] == 3 and detail["rack"] == "C"
        assert detail["category_name"] is None
        require(worker.get(f"{base}/spares/999999"), 404)
        before = require(admin.get(f"{base}/spares"), 200)
        arrival = {"name": "工具", "request_key": str(uuid4()), "supplier": "供应商一", "quantity": "2.5"}
        photos = [("photos", make_photo(color)[1]) for color in ("red", "blue")]

        def submit(data=arrival, files=photos):
            return worker.post(f"{base}/arrivals", data={"payload": json.dumps(data)}, files=files)

        require(submit({**arrival, "operator_id": 5}), 422)
        require(submit({**arrival, "quantity": "-1"}), 422)
        require(submit(files=photos * 4), 422)
        require(submit(files=[("photos", ("x.jpg", b"bad", "image/jpeg"))]), 422)
        first = require(submit(), 201)
        assert first["operator_id"] == account["id"] and first["operator_name"] == "库管员"
        assert require(submit(), 201) == first
        require(submit({**arrival, "name": "changed"}), 409)
        assert len(first["photo_urls"]) == 2
        for url, (_, photo) in zip(first["photo_urls"], photos):
            assert admin.get(url).content == photo[1]
        result = require(admin.get(f"{base}/arrivals", params={"query": "供应商一"}), 200)
        assert result == {"items": [first], "total": 1}
        assert require(worker.get(f"{base}/arrivals?to_date=2000-01-01"), 200)["total"] == 0
        require(submit({"name": "第二件", "request_key": str(uuid4())}, None), 201)
        assert require(admin.get(f"{base}/spares"), 200) == before
        monkeypatch.setattr(storage, "put", lambda *_: (_ for _ in ()).throw(storage.StorageUnavailable()))
        require(submit({**arrival, "request_key": str(uuid4())}), 503)
        assert require(admin.get(f"{base}/arrivals"), 200)["total"] == 2
        require(admin.put(f"/api/v1/users/{account['id']}", json={
            "display_name": "库管员", "roles": ["assembler"],
        }), 200)
        require(worker.get(f"{base}/arrivals"), 401)
        login(worker, "warehouse1")
        require(worker.get(f"{base}/arrivals"), 403)
        require(worker.get(first["photo_urls"][0]), 403)
        require(worker.get(path), 403)
        require(submit(), 403)


def test_optional_spare_details_and_multiple_unnamed_photos(admin):
    path = "/api/v1/warehouse/spares"

    def add(payload, color=None):
        files = {"photo": make_photo(color)[1]} if color else None
        return admin.post(path, data={"payload": json.dumps(payload)}, files=files)

    require(add({}), 422)
    require(add({"name": " ", "rack": " "}), 422)
    require(add({"slot": "101"}), 201)
    require(add({"quantity": 0}), 201)
    require(add({"specification": "M8"}), 201)
    first = require(add({}, "red"), 201)
    second = require(add({}, "blue"), 201)
    assert first["id"] != second["id"] and first["photo_url"] != second["photo_url"]
    results = require(admin.get(path, params={"query": f"未命名备件 #{first['id']}"}), 200)
    assert results["items"] == [first]
    updated = require(admin.put(f"{path}/{first['id']}", data={
        "payload": json.dumps({"revision": 1, "name": "已补名称"}),
    }), 200)
    assert updated["name"] == "已补名称" and updated["photo_url"]
