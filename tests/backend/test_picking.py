from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from test_production import HEADER, act, admin, login, new_order, sources  # noqa: F401
from test_assembly import make_photo

API = "/api/v1/warehouse/picking"


def test_pick(admin, sources):
    order = act(admin, new_order(admin, sources[0], "PICK", 2), "issue").json()
    url = f"{API}/orders/{order['id']}"
    for role in ("warehouse", "assembler"):
        response = admin.post("/api/v1/users", json={"username": role, "display_name": role,
            "password": "1", "roles": [role], "team_id": None})
        assert response.status_code == 201
    with TestClient(app, headers=HEADER) as worker, TestClient(app, headers=HEADER) as keeper:
        login(worker, "assembler")
        login(keeper, "warehouse")
        partner = worker.get(API).json()["partners"][0]["id"]
        lines = worker.get(url).json()
        assert len(lines) == 8
        a, seal, b, other = lines[:4]
        assert a["option"] and seal["group"] == other["group"]
        assert sum(int(r["required"]) for r in lines if not r["option"]) == 80

        def send(line, amount, kind="pick", key=None, client=worker):
            return client.post(API + "/records", data=dict(requirement_id=line["id"], quantity=amount,
                partner_id=partner if client is worker else keeper.get(API).json()["partners"][0]["id"],
                kind=kind, request_key=key or str(uuid4())), files={"photo": make_photo("blue")[1]})

        key = str(uuid4())
        first = send(seal, 4, "short", key)
        assert first.status_code == 200, first.text
        assert send(seal, 4, "short", key).json() == first.json()
        assert send(seal, 5, "short", key).status_code == 409
        assert send(a, 1).status_code == 409
        assert send(seal, 2, client=keeper).is_success
        assert send(b, 4).is_success
        assert send(other, 1).status_code == 409
        updated = worker.get(url).json()
        line = next(r for r in updated if r["id"] == seal["id"])
        assert line["shortage"] == "2" and line["remaining"] == "22"
        assert keeper.get(line["history"][0]["photo"]).is_success
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(lambda _: send(seal, 22).status_code, range(2))) == [200, 409]
        assert worker.get(url).json()[-2]["picked"] == "0"
