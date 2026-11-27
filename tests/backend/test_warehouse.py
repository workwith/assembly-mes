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
