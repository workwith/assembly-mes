from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Header, HTTPException, Response
from fastapi.security import APIKeyCookie
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db

from .models import AuthSession, RolePermission, User, UserRole

COOKIE = "mes_session"
SESSION_TTL = timedelta(hours=12)
hasher = PasswordHasher()
dummy_hash = hasher.hash(token_urlsafe())
Db = Annotated[Session, Depends(get_db)]
SessionCookie = Annotated[str | None, Depends(APIKeyCookie(name=COOKIE, auto_error=False))]



def fail(status: int, code: str):
    raise HTTPException(status, detail={"code": code})


def protect_write(
    request_header: Annotated[str | None, Header(
        alias="X-MES-Request", description="Set to 1 for same-origin API writes."
    )] = None,
):
    if request_header != "1":
        fail(403, "REQUEST_HEADER_REQUIRED")


def verify(password_hash: str, password: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def token_digest(raw_token: str) -> str:
    return sha256(raw_token.encode()).hexdigest()


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/api/v1", httponly=True, samesite="strict",
                           secure=settings().cookie_secure)


def issue_session(db: Session, response: Response, user: User) -> None:
    raw_token = token_urlsafe(32)
    db.add(AuthSession(
        token_hash=token_digest(raw_token), user_id=user.id,
        expires_at=datetime.now(UTC) + SESSION_TTL,
    ))
    response.set_cookie(
        COOKIE, raw_token, max_age=int(SESSION_TTL.total_seconds()), path="/api/v1",
        httponly=True, samesite="strict", secure=settings().cookie_secure,
    )


def revoke_all(db: Session, user_id: int) -> None:
    db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


def current_user(raw_token: SessionCookie, db: Db) -> User:
    if not raw_token:
        fail(401, "UNAUTHENTICATED")
    user = db.scalar(
        select(User).join(AuthSession, AuthSession.user_id == User.id)
        .where(AuthSession.token_hash == token_digest(raw_token),
               AuthSession.expires_at > datetime.now(UTC), User.active)
    )
    if user is None:
        fail(401, "UNAUTHENTICATED")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def permissions(db: Session, user: User) -> list[str]:
    return list(db.scalars(
        select(RolePermission.permission_code).join(
            UserRole, UserRole.role_code == RolePermission.role_code
        ).where(UserRole.user_id == user.id).distinct().order_by(RolePermission.permission_code)
    ))


def is_assembler(user: User) -> bool:
    return any(role.code == "assembler" for role in user.roles)


def can_view_assembly(db: Session, user: User) -> bool:
    return is_assembler(user) or "production.manage" in permissions(db, user)


def require(permission: str):
    def check(user: CurrentUser, db: Db) -> User:
        if user.must_change_password:
            fail(403, "PASSWORD_CHANGE_REQUIRED")
        if permission not in permissions(db, user):
            fail(403, "FORBIDDEN")
        return user
    return check
