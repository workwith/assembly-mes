from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import engine
from app.main import app
from test_assembly import require
from test_production import HEADER, admin, login, sources  # noqa: F401

BASE = "/api/v1/warehouse"
CAT = BASE + "/materials"
DOC = BASE + "/documents"


def test_inventory_transactions(admin, sources):
    for role in ("warehouse", "assembler"):
        require(admin.post("/api/v1/users", json=dict(username=role, display_name=role, password="1", roles=[role])), 201)
    with TestClient(app, headers=HEADER) as keeper, TestClient(app, headers=HEADER) as worker:
        login(keeper, "warehouse")
        login(worker, "assembler")
        require(worker.get(CAT), 403)
        require(worker.get(DOC), 403)
        source = require(keeper.get(CAT + "/source?query=COMMON"), 200)[0]
        body = dict(name="传动轴", code="AX-01", material_id=source["id"], unit=source["unit"])
        item = require(keeper.post(CAT, json=body), 201)
        require(keeper.post(CAT, json=body), 409)
        loc = f"{CAT}/{item['id']}/locations"
        a, b = [require(keeper.post(loc, json={"rack": rack}), 201) for rack in ("A", "B")]
        require(keeper.post(loc, json={"rack": "A"}), 409)

        def post(data):
            return keeper.post(DOC, json=data)

        def move(kind, *lines):
            return dict(kind=kind, reason="测试", request_key=str(uuid4()), lines=[
                dict(stock_id=row["id"], revision=row["revision"], quantity=value) for row, value in lines])

        def stock(row):
            return require(keeper.get(f"{BASE}/spares/{row['id']}"), 200)

        inbound = move("in", (a, "2.123456"), (b, 5))
        require(worker.post(DOC, json=inbound), 403)
        with ThreadPoolExecutor(2) as pool:
            first, again = [require(r, 201) for r in pool.map(post, [inbound, inbound])]
        assert first == again and first["operator"] == "warehouse"
        require(post({**inbound, "reason": "changed"}), 409)
        a, b = stock(a), stock(b)
        assert a["quantity"] == "2.123456" and b["quantity"] == 5
        assert require(keeper.get(CAT), 200)["items"][0]["total"] == "7.123456"
        require(post(move("out", (a, 1), (b, 6))), 409)
        require(post(move("out", (a, 1), (a, 1))), 422)
        require(post(move("out", (b, "0.0000001"))), 422)
        assert stock(a) == a
        with ThreadPoolExecutor(2) as pool:
            assert sorted(r.status_code for r in pool.map(post, [move("out", (b, 4)) for _ in range(2)])) == [201, 409]
        assert stock(b)["quantity"] == 1
        assert len(require(keeper.get(DOC + "?query=AX-01"), 200)["items"]) == 2
        with pytest.raises(DBAPIError), engine().begin() as db:
            db.execute(text("DELETE FROM stock_line"))
        require(keeper.put(f"{BASE}/spares/{a['id']}", data={"payload": '{"revision":2,"quantity":30}'}), 409)


def test_opening_balances(isolated_schema):
    from alembic import command
    from alembic.config import Config
    from app.config import settings
    # Use a separate schema so an existing populated test schema is never downgraded.
    name = "opening_" + uuid4().hex
    with engine().begin() as db:
        db.execute(text(f"CREATE SCHEMA {name}"))
    url = engine().url.update_query_dict({"options": "-csearch_path=" + name})
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
            engine.cache_clear()
            settings.cache_clear()
            cfg = Config("alembic.ini")
            command.upgrade(cfg, "0016_picking")
            with engine().begin() as db:
                db.execute(text("""INSERT INTO spare_stock(name,specification,rack,level,slot,quantity,revision)
                                   VALUES ('旧件','','A','1','2',7,1)"""))
            command.upgrade(cfg, "head")
            with engine().begin() as db:
                assert db.execute(text("SELECT delta,balance FROM stock_line")).one() == (7, 7)
                assert db.scalar(text("SELECT quantity FROM spare_stock")) == 7
    finally:
        engine().dispose()
        engine.cache_clear()
        settings.cache_clear()
        with engine().begin() as db:
            db.execute(text(f"DROP SCHEMA {name} CASCADE"))


def test_existing_spare_link_and_history(admin):
    path = BASE + "/spares"
    row = require(admin.post(path, data={"payload": '{"name":"轴承","rack":"三","quantity":8}'}), 201)
    row = require(admin.put(f"{path}/{row['id']}", data={
        "payload": '{"revision":1,"quantity":7,"adjustment_note":"盘点复核"}'}), 200)
    history = require(admin.get(DOC, params={"stock_id": row["id"]}), 200)["items"]
    assert [d["kind"] for d in history] == ["adjust", "opening"]
    assert history[0]["note"] == "盘点复核" and history[0]["lines"][0]["delta"] == "-1"
    wrong = require(admin.post(CAT, json={"name": "轴承", "unit": "米"}), 201)
    data = dict(stock_id=row["id"], revision=row["revision"])
    require(admin.post(f"{CAT}/{wrong['id']}/locations", json=data), 409)
    correct = require(admin.post(CAT, json={"name": "轴承"}), 201)
    match = require(admin.post(f"{CAT}/{correct['id']}/locations", json=data), 201)
    assert match["quantity"] == 7 and match["code"] == correct["code"]
    assert require(admin.get(path, params={"query": correct["code"]}), 200)["items"] == [match]
