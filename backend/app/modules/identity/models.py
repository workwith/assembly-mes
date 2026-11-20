from datetime import datetime

from sqlalchemy import Computed, DateTime, ForeignKey, LargeBinary, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Team(Base):
    __tablename__ = "sys_team"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)


class Role(Base):
    __tablename__ = "sys_role"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    label: Mapped[str] = mapped_column(String(80))


class Permission(Base):
    __tablename__ = "sys_permission"

    code: Mapped[str] = mapped_column(String(60), primary_key=True)


class RolePermission(Base):
    __tablename__ = "sys_role_permission"

    role_code: Mapped[str] = mapped_column(ForeignKey("sys_role.code"), primary_key=True)
    permission_code: Mapped[str] = mapped_column(
        ForeignKey("sys_permission.code"), primary_key=True
    )


class UserRole(Base):
    __tablename__ = "sys_user_role"

    user_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), primary_key=True)
    role_code: Mapped[str] = mapped_column(ForeignKey("sys_role.code"), primary_key=True)


class User(Base):
    __tablename__ = "sys_user"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(Text)
    username_digest: Mapped[bytes] = mapped_column(
        LargeBinary(32), Computed("sha256(username::bytea)", persisted=True), unique=True,
    )
    display_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool]
    must_change_password: Mapped[bool]
    team_id: Mapped[int | None] = mapped_column(ForeignKey("sys_team.id"), index=True)
    roles: Mapped[list[Role]] = relationship(secondary="sys_user_role", lazy="selectin")


class AuthSession(Base):
    __tablename__ = "auth_session"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
