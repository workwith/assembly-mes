from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.bootstrap import initialize_admin, reset_admin
from app.db import engine
from app.main import app

API = "/api/v1"
HEADER = {"X-MES-Request": "1"}
INITIAL = "temporary-passphrase"
CHANGED = "replacement-passphrase"
ADMIN = "integration-admin"


@pytest.fixture(scope="module", autouse=True)
def initialize(migrate_isolated_schema):
    initialize_admin(ADMIN, "Administrator", INITIAL)



def client():
    return TestClient(app, base_url="http://testserver", headers=HEADER)


def login(api, username, password):
    return api.post(f"{API}/auth/login", json={"username": username, "password": password})


def change_password(api, current, new):
    return api.post(f"{API}/auth/change-password", json={
        "current_password": current, "password": new,
    })


@pytest.fixture(scope="module")
def admin():
    with client() as api:
        assert login(api, f"  {ADMIN.upper()}  ", INITIAL).status_code == 200
        assert api.get(f"{API}/users").status_code == 200
        assert change_password(api, INITIAL, CHANGED).status_code == 204
        yield api


def create_worker(admin, team_id=None, role="assembler"):
    body = {
        "username": f"worker-{uuid4().hex[:10]}",
        "display_name": "Test Personnel",
        "password": INITIAL,
        "active": True,
        "roles": [role],
        "team_id": team_id,
    }
    response = admin.post(f"{API}/users", json=body)
    assert response.status_code == 201, response.text
    return body, response.json()


def test_health_and_required_mutation_header():
    with TestClient(app) as api:
        assert api.get(f"{API}/health").json() == {"status": "ok"}
        response = api.post(f"{API}/auth/logout")
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "REQUEST_HEADER_REQUIRED"
        assert api.get(f"{API}/users").status_code == 401


def test_admin_bootstrap_is_single_use_and_last_admin_is_protected(admin):
    with pytest.raises(ValueError, match="管理员已初始化"):
        initialize_admin("another-admin", "Another Admin", INITIAL)
    profile = admin.get(f"{API}/auth/me").json()
    response = admin.put(f"{API}/users/{profile['id']}", json={
        "display_name": profile["display_name"], "roles": ["assembler"], "active": False,
    })
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "LAST_ADMINISTRATOR"


def test_personnel_password_lifecycle_and_audit(admin):
    team = admin.post(f"{API}/teams", json={"name": "Integration Team"})
    assert team.status_code == 201
    body, worker = create_worker(admin, team.json()["id"])
    url = f"{API}/users/{worker['id']}"
    username = worker["username"]

    with client() as mobile, client() as second_session:
        assert login(mobile, username, "wrong").status_code == 401
        result = login(mobile, username, INITIAL)
        assert result.json()["must_change_password"] is False
        assert "HttpOnly" in result.headers["set-cookie"]
        assert "SameSite=strict" in result.headers["set-cookie"]
        assert result.headers["cache-control"] == "no-store"
        assert login(second_session, username, INITIAL).status_code == 200
        assert change_password(mobile, INITIAL, INITIAL).status_code == 400
        assert change_password(mobile, INITIAL, CHANGED).status_code == 204
        assert second_session.get(f"{API}/auth/me").status_code == 401
        assert mobile.get(f"{API}/auth/me").json()["permissions"] == ["assembly.execute", "bom.read", "production.mobile.read", "routing.read"]
        assert mobile.get(f"{API}/users").status_code == 403
        assert mobile.get(f"{API}/audit-logs").status_code == 403

        assert admin.post(f"{url}/reset-password", json={"password": INITIAL}).status_code == 204
        assert mobile.get(f"{API}/auth/me").status_code == 401
        assert login(mobile, username, CHANGED).status_code == 401
        assert login(mobile, username, INITIAL).json()["must_change_password"] is False
        settings_body = {key: body[key] for key in ("display_name", "roles", "team_id")}
        assert admin.put(url, json={**settings_body, "active": False}).status_code == 200
        assert mobile.get(f"{API}/auth/me").status_code == 401
        assert login(mobile, username, INITIAL).status_code == 401
        assert admin.put(url, json={**settings_body, "active": True}).status_code == 200
        assert login(mobile, username, INITIAL).status_code == 200
        assert mobile.post(f"{API}/auth/logout").status_code == 204
        assert mobile.get(f"{API}/auth/me").status_code == 401

    entries = admin.get(f"{API}/audit-logs").json()
    target = [entry for entry in entries if entry["target_id"] == worker["id"]
              and entry["target_type"] == "user"]
    assert {entry["action"] for entry in target} >= {
        "user.created", "auth.password_changed", "user.updated", "user.password_reset",
    }
    assert all(entry["actor_id"] and entry["created_at"] for entry in target)
    assert INITIAL not in str(target) and CHANGED not in str(target)


def test_duplicate_and_tampered_personnel_inputs(admin):
    body, _ = create_worker(admin)
    assert [item["code"] for item in admin.get(f"{API}/roles").json()] == ["administrator", "assembler", "warehouse"]
    assert admin.post(f"{API}/users", json={**body, "roles": ["inspector"]}).status_code == 422
    assert admin.post(f"{API}/users", json=body).status_code == 409
    invalid = admin.post(f"{API}/users", json={**body, "actor_id": 12345})
    assert invalid.status_code == 422
    assert "12345" not in invalid.text and INITIAL not in invalid.text
    assert admin.post(f"{API}/users", json={**body, "team_id": 999999}).status_code == 422


def test_database_protects_audit_history(admin):
    with Session(engine()) as db:
        with pytest.raises(DBAPIError, match="audit records are append-only"):
            db.execute(text("DELETE FROM audit_log"))


def test_short_and_long_credentials(admin):
    password = "x" * 250
    for username, initial in (("z", "1"), ("u" * 3500, password)):
        body = {"username": username, "password": initial, "roles": ["assembler"],
                "display_name": "Credential Test"}
        result = admin.post(f"{API}/users", json=body)
        assert result.status_code == 201, result.text
        with client() as worker:
            assert login(worker, username, initial).status_code == 200
            assert change_password(worker, initial, "y").status_code == 204
            assert login(worker, username, "y").status_code == 200


def test_explicit_admin_reset_preserves_identity_and_revokes_sessions(admin):
    body, worker = create_worker(admin)
    with pytest.raises(ValueError):
        reset_admin(worker["username"])
    body, other = create_worker(admin, role="administrator")
    with client() as session:
        assert login(session, body["username"], INITIAL).status_code == 200
        reset_admin(body["username"])
        assert session.get(f"{API}/auth/me").status_code == 401
        assert login(session, body["username"], INITIAL).status_code == 401
        assert login(session, "admin", "admin").json()["id"] == other["id"]
        assert session.get(f"{API}/users").status_code == 200
        with pytest.raises(ValueError, match="已被其他账号使用"):
            reset_admin(ADMIN)
        assert admin.get(f"{API}/users").status_code == 200
