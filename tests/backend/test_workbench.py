from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app

from test_production import HEADER, ROOT, act, admin, login, new_order, sources  # noqa: F401


def test_workbench_actual_counts_issues_and_role_permissions(admin, sources):
    order = new_order(admin, sources[0], "DASHBOARD", 2)
    assert admin.get(f"{ROOT}/overview").json()["draft_orders"] == 1
    order = act(admin, order, "issue").json()
    order = act(admin, order, "pause").json()
    summary = admin.get(f"{ROOT}/overview").json()
    assert summary["paused_orders"] == 1 and summary["pending_units"] == 2 and summary["pending_tasks"] == 6
    orders = admin.get(f"{ROOT}/issues/order-options", params={"query": "dashboard"}).json()
    assert orders[0]["id"] == order["id"]
    assert admin.get(f"{ROOT}/issues/order-options", params={"query": "%"}).json() == []

    body = {"order_id": order["id"], "title": "核对支架位置", "due_on": "2020-01-01", "description": "现场复查"}
    missing = admin.post(f"{ROOT}/issues", json={**body, "order_id": 999999})
    assert missing.status_code == 404
    issue = admin.post(f"{ROOT}/issues", json=body)
    assert issue.status_code == 201
    issue = issue.json()
    assert issue["overdue"] is True and issue["status"] == "pending"
    assert admin.get(f"{ROOT}/issues", params={"status": "overdue"}).json() == [issue]
    endpoint = f"{ROOT}/issues/{issue['id']}"
    payload = {**body, "status": "resolved", "revision": issue["revision"]}
    result = admin.put(endpoint, json=payload)
    assert result.is_success and result.json()["overdue"] is False
    assert admin.put(endpoint, json=payload).status_code == 409
    assert admin.get(f"{ROOT}/issues", params={"status": "overdue"}).json() == []

    person = admin.post("/api/v1/users", json={"username": "dash-worker", "password": "1",
        "display_name": "Workshop", "roles": ["assembler"]})
    assert person.status_code == 201
    with TestClient(app, headers=HEADER) as actor:
        login(actor, "dash-worker")
        assert actor.get(f"{ROOT}/overview").status_code == 403
        assert actor.get(f"{ROOT}/issues").status_code == 403
        assert actor.post(f"{ROOT}/issues", json=body).status_code == 403
        assert actor.put(endpoint, json=payload).status_code == 403
        matching = actor.get("/api/v1/assembly/my-tasks", params={"serial": "dashboard-002"}).json()
        assert len(matching) == 3 and {item["device"]["serial_no"] for item in matching} == {"DASHBOARD-002"}
        assert actor.get("/api/v1/assembly/my-tasks", params={"serial": "%"}).json() == []


def test_audit_date_filter_uses_inclusive_beijing_days(admin):
    timezone = ZoneInfo("Asia/Shanghai")
    with Session(engine()) as db, db.begin():
        for marker, hour in (("prior", 23), ("target", 0)):
            day = date(2026, 5, 20 if marker == "prior" else 21)
            db.execute(text("""
                INSERT INTO audit_log (action, target_type, detail, created_at)
                VALUES (:action, 'date_test', '{}', :logged)
            """), {"action": marker, "logged": datetime(day.year, day.month, day.day, hour, tzinfo=timezone)})
    result = admin.get("/api/v1/audit-logs", params={"from_date": "2026-05-21", "to_date": "2026-05-21"})
    assert result.status_code == 200
    assert {item["action"] for item in result.json() if item["target_type"] == "date_test"} == {"target"}
    bad = admin.get("/api/v1/audit-logs", params={"from_date": "2026-05-22", "to_date": "2026-05-21"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "AUDIT_INVALID_DATES"
