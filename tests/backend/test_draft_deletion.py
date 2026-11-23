from fastapi.testclient import TestClient

from app.main import app
from test_assembly import require
from test_production import HEADER, ORDERS, ROOT, act, admin, login, new_order, sources  # noqa: F401


def test_delete_unlinked_order_draft_and_preserve_order_history(admin, sources):
    draft = new_order(admin, sources[0], "DELETE-DRAFT", 1)
    linked = new_order(admin, sources[0], "DELETE-LINKED", 1)
    issued = require(act(admin, new_order(admin, sources[0], "DELETE-ISSUED", 1), "issue"), 200)
    require(admin.post(f"{ROOT}/issues", json={
        "order_id": linked["id"], "title": "Keep linked issue", "due_on": "2026-01-01",
    }), 201)

    def delete(client, order, revision=None):
        return client.delete(f"{ORDERS}/{order['id']}", params={"revision": revision or order["revision"]})

    require(admin.post("/api/v1/users", json={
        "username": "no-draft-delete", "display_name": "Worker", "password": "1", "roles": ["assembler"],
    }), 201)
    with TestClient(app, headers=HEADER) as worker:
        login(worker, "no-draft-delete")
        assert delete(worker, draft).status_code == 403

    assert require(delete(admin, draft, draft["revision"] + 1), 409)["detail"]["code"] == "ORDER_STALE_REVISION"
    assert require(delete(admin, linked), 409)["detail"]["code"] == "ORDER_DELETE_HAS_ISSUES"
    assert require(delete(admin, issued), 409)["detail"]["code"] == "ORDER_DELETE_DRAFT_ONLY"
    assert delete(admin, draft).status_code == 204
    assert admin.get(f"{ORDERS}/{draft['id']}").status_code == 404
    assert any(event["action"] == "production.draft_deleted" and event["target_id"] == draft["id"]
               for event in require(admin.get("/api/v1/audit-logs"), 200))


def test_delete_route_draft_preserves_shared_attachment(admin, sources):
    paths = "/api/v1/routing/routes"
    origin = require(admin.get(f"{paths}/{sources[0]['route_id']}"), 200)
    assert admin.delete(f"{paths}/{origin['id']}", params={"revision": origin["revision"]}).status_code == 409
    draft = require(admin.post(f"{paths}/{origin['id']}/revise"), 200)
    uploaded = require(admin.post(f"{paths}/{draft['id']}/assets", data={"revision": draft["revision"]},
                                  files={"file": ("instructions.txt", b"shared instructions", "text/plain")}), 201)
    draft["operations"][0]["media"].append({"source": "upload", "id": uploaded["asset"]["id"]})
    saved = require(admin.put(f"{paths}/{draft['id']}", json={
        "revision": uploaded["revision"], "name": draft["name"], "operations": draft["operations"],
    }), 200)
    copy = require(admin.post(f"{paths}/{draft['id']}/copy", json={"version_code": "V3"}), 201)
    assets = [asset for asset in copy["assets"] if asset["source"] == "upload"]
    assert len(assets) == 1
    assert admin.delete(f"{paths}/{draft['id']}", params={"revision": saved["revision"]}).status_code == 204
    assert admin.get(f"{paths}/{draft['id']}").status_code == 404
    assert admin.get(assets[0]["url"]).content == b"shared instructions"
    assert admin.delete(f"{paths}/{copy['id']}", params={"revision": copy["revision"]}).status_code == 204
    assert admin.get(f"{paths}/{copy['id']}").status_code == 404
    assert any(event["action"] == "routing.draft_deleted" and event["target_id"] == copy["id"]
               for event in require(admin.get("/api/v1/audit-logs"), 200))
