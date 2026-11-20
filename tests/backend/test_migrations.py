from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import engine
from app.main import app
from app.modules.identity.security import hasher


def test_upgrade_preserves_m0_user_and_role(isolated_schema):
    config = Config("alembic.ini")
    command.upgrade(config, "0001_identity_audit")
    with engine().begin() as connection:
        user_id = connection.scalar(text(
            "INSERT INTO sys_user (username, display_name, password_hash, active, must_change_password) "
            "VALUES ('legacy-admin', 'Legacy', :password_hash, true, false) RETURNING id"
        ), {"password_hash": hasher.hash("legacy-password")})
        connection.execute(text(
            "INSERT INTO sys_user_role (user_id, role_code) VALUES (:id, 'administrator')"
        ), {"id": user_id})
    command.upgrade(config, "head")
    command.check(config)
    with TestClient(app, headers={"X-MES-Request": "1"}) as client:
        result = client.post("/api/v1/auth/login", json={
            "username": "legacy-admin", "password": "legacy-password",
        })
        assert result.status_code == 200
        assert result.json()["id"] == user_id
        assert "bom.manage" in result.json()["permissions"]
        assert "personnel.manage" in result.json()["permissions"]
        assert client.get("/api/v1/bom/models").json() == []
    command.downgrade(config, "0001_identity_audit")
    with engine().connect() as connection:
        assert connection.scalar(text("SELECT username FROM sys_user WHERE id = :id"), {"id": user_id}) == "legacy-admin"
