from datetime import UTC, date, datetime, time
from hashlib import sha256
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.modules.audit.models import AuditLog
from app.modules.audit.service import log_event

from .models import AuthSession, Role, Team, User, UserRole
from .schemas import (
    AuditView, ChangePassword, CreateTeam, CreateUser, Login, Profile, ResetPassword,
    RoleView, TeamView, UserSettings, UserView,
)
from .security import (
    COOKIE, CurrentUser, Db, clear_cookie, dummy_hash, fail, hasher, issue_session,
    permissions, protect_write, require, revoke_all, token_digest, verify,
)

router = APIRouter()
PersonnelAdmin = Annotated[User, Depends(require("personnel.manage"))]
AuditReader = Annotated[User, Depends(require("audit.read"))]


def view(user: User) -> UserView:
    return UserView(
        id=user.id, username=user.username, display_name=user.display_name, active=user.active,
        must_change_password=user.must_change_password, team_id=user.team_id,
        roles=sorted(role.code for role in user.roles),
    )


@router.post("/auth/login", response_model=Profile, dependencies=[Depends(protect_write)])
def login(body: Login, request: Request, response: Response, db: Db):
    user = db.scalar(select(User).where(User.username_digest == sha256(body.username.encode()).digest(),
                          User.username == body.username).with_for_update())
    valid = verify(user.password_hash if user else dummy_hash, body.password)
    if user is None or not user.active or not valid:
        fail(401, "INVALID_CREDENTIALS")
    old_token = request.cookies.get(COOKIE)
    if old_token:
        db.execute(delete(AuthSession).where(AuthSession.token_hash == token_digest(old_token)))
    db.execute(delete(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.expires_at <= datetime.now(UTC)
    ))
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hasher.hash(body.password)
    issue_session(db, response, user)
    log_event(db, user.id, "auth.login", "user", user.id)
    profile = Profile(**view(user).model_dump(), permissions=permissions(db, user))
    db.commit()
    return profile


@router.get("/auth/me", response_model=Profile)
def me(user: CurrentUser, db: Db):
    return Profile(**view(user).model_dump(), permissions=permissions(db, user))


@router.post("/auth/logout", status_code=204, dependencies=[Depends(protect_write)])
def logout(request: Request, response: Response, db: Db):
    raw_token = request.cookies.get(COOKIE)
    if raw_token:
        user_id = db.scalar(delete(AuthSession).where(
            AuthSession.token_hash == token_digest(raw_token)
        ).returning(AuthSession.user_id))
        if user_id is not None:
            log_event(db, user_id, "auth.logout", "user", user_id)
        db.commit()
    clear_cookie(response)


@router.post("/auth/change-password", status_code=204, dependencies=[Depends(protect_write)])
def change_password(body: ChangePassword, response: Response, auth_user: CurrentUser, db: Db):
    user = db.get(User, auth_user.id, with_for_update=True, populate_existing=True)
    if not user.active:
        fail(401, "UNAUTHENTICATED")
    if not verify(user.password_hash, body.current_password):
        fail(400, "INVALID_CURRENT_PASSWORD")
    if body.password == body.current_password:
        fail(400, "PASSWORD_UNCHANGED")
    user.password_hash = hasher.hash(body.password)
    user.must_change_password = False
    revoke_all(db, user.id)
    issue_session(db, response, user)
    log_event(db, user.id, "auth.password_changed", "user", user.id)
    db.commit()


@router.get("/users", response_model=list[UserView])
def users(_: PersonnelAdmin, db: Db, after: int = 0, limit: int = Query(50, ge=1, le=100)):
    return [view(user) for user in db.scalars(
        select(User).where(User.id > after).order_by(User.id).limit(limit)
    )]


def lock_admin_changes(db: Db, actor: User) -> None:
    db.get(Role, "administrator", with_for_update=True)
    db.refresh(actor)
    if not actor.active:
        fail(401, "UNAUTHENTICATED")
    if actor.must_change_password or "personnel.manage" not in permissions(db, actor):
        fail(403, "FORBIDDEN")


def apply_settings(db: Db, user: User, body: UserSettings):
    if body.team_id is not None and db.get(Team, body.team_id) is None:
        fail(422, "TEAM_NOT_FOUND")
    user.display_name = body.display_name
    user.active = body.active
    user.team_id = body.team_id
    user.roles = list(db.scalars(select(Role).where(Role.code.in_(body.roles))))


@router.post("/users", status_code=201, response_model=UserView, dependencies=[Depends(protect_write)])
def create_user(body: CreateUser, actor: PersonnelAdmin, db: Db):
    lock_admin_changes(db, actor)
    user = User(username=body.username, password_hash=hasher.hash(body.password),
                must_change_password=True)
    apply_settings(db, user, body)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        fail(409, "USERNAME_EXISTS")
    result = view(user)
    log_event(db, actor.id, "user.created", "user", user.id, after=result.model_dump())
    db.commit()
    return result


@router.put("/users/{user_id}", response_model=UserView, dependencies=[Depends(protect_write)])
def update_user(user_id: int, body: UserSettings, actor: PersonnelAdmin, db: Db):
    lock_admin_changes(db, actor)
    user = db.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None:
        fail(404, "USER_NOT_FOUND")
    before = view(user)
    if before.active and "administrator" in before.roles and (
        not body.active or "administrator" not in body.roles
    ):
        count = db.scalar(select(func.count()).select_from(User).join(
            UserRole, UserRole.user_id == User.id
        ).where(User.active, UserRole.role_code == "administrator"))
        if count <= 1:
            fail(409, "LAST_ADMINISTRATOR")
    apply_settings(db, user, body)
    if not body.active or set(before.roles) != body.roles:
        revoke_all(db, user.id)
    after = view(user)
    log_event(db, actor.id, "user.updated", "user", user.id,
              before=before.model_dump(), after=after.model_dump())
    db.commit()
    return after


@router.post("/users/{user_id}/reset-password", status_code=204, dependencies=[Depends(protect_write)])
def reset_password(user_id: int, body: ResetPassword, actor: PersonnelAdmin, db: Db):
    lock_admin_changes(db, actor)
    user = db.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None:
        fail(404, "USER_NOT_FOUND")
    user.password_hash = hasher.hash(body.password)
    user.must_change_password = True
    revoke_all(db, user.id)
    log_event(db, actor.id, "user.password_reset", "user", user.id)
    db.commit()


@router.get("/roles", response_model=list[RoleView])
def roles(_: PersonnelAdmin, db: Db):
    return list(db.scalars(select(Role).where(Role.code.in_(("administrator", "assembler"))).order_by(Role.code)))


@router.get("/teams", response_model=list[TeamView])
def teams(_: PersonnelAdmin, db: Db):
    return list(db.scalars(select(Team).order_by(Team.name)))


@router.post("/teams", status_code=201, response_model=TeamView, dependencies=[Depends(protect_write)])
def create_team(body: CreateTeam, actor: PersonnelAdmin, db: Db):
    lock_admin_changes(db, actor)
    team = Team(name=body.name)
    db.add(team)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        fail(409, "TEAM_EXISTS")
    result = TeamView.model_validate(team)
    log_event(db, actor.id, "team.created", "team", team.id, name=team.name)
    db.commit()
    return result


@router.get("/audit-logs", response_model=list[AuditView])
def audit_logs(
    _: AuditReader, db: Db, before: int | None = None, limit: int = Query(50, ge=1, le=100),
    from_date: date | None = None, to_date: date | None = None,
):
    statement = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if from_date and to_date and from_date > to_date:
        fail(422, "AUDIT_INVALID_DATES")
    timezone = ZoneInfo("Asia/Shanghai")
    if from_date:
        statement = statement.where(AuditLog.created_at >= datetime.combine(from_date, time.min, timezone))
    if to_date:
        statement = statement.where(AuditLog.created_at <= datetime.combine(to_date, time.max, timezone))
    if before is not None:
        statement = statement.where(AuditLog.id < before)
    return list(db.scalars(statement))
