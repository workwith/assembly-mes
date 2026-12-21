import argparse
import getpass
import sys

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.modules.audit.service import log_event
from app.modules.identity.models import Role, User, UserRole
from app.modules.identity.schemas import CreateUser
from app.modules.identity.security import hasher, revoke_all

DEFAULT_ADMIN = "admin"


def initialize_admin(username: str, display_name: str, password: str) -> None:
    body = CreateUser(
        username=username, display_name=display_name, password=password, roles={"administrator"},
    )
    with Session(engine()) as db, db.begin():
        role = db.get(Role, "administrator", with_for_update=True)
        if role is None:
            raise ValueError("请先运行数据库迁移")
        if db.scalar(select(UserRole.user_id).where(UserRole.role_code == role.code).limit(1)):
            raise ValueError("管理员已初始化")
        user = User(
            username=body.username, display_name=body.display_name, active=True,
            password_hash=hasher.hash(body.password), must_change_password=False, roles=[role],
        )
        db.add(user)
        db.flush()
        log_event(db, None, "user.bootstrapped", "user", user.id)


def reset_admin(username: str) -> None:
    """Explicit local recovery only. Never reset credentials on service startup."""
    with Session(engine()) as db, db.begin():
        db.get(Role, "administrator", with_for_update=True)
        user = db.scalar(select(User).where(User.username == username).with_for_update())
        if not user or not user.active or not any(r.code == "administrator" for r in user.roles):
            raise ValueError("请指定已启用的管理员账号")
        if db.scalar(select(User.id).where(User.username == DEFAULT_ADMIN, User.id != user.id)):
            raise ValueError("admin 用户名已被其他账号使用，未执行重置")
        user.username = DEFAULT_ADMIN
        user.password_hash = hasher.hash(DEFAULT_ADMIN)
        user.must_change_password = False
        revoke_all(db, user.id)
        log_event(db, None, "user.password_reset", "user", user.id,
                  source="bootstrap", previous_username=username, username=user.username)


def main():
    parser = argparse.ArgumentParser(description="初始化首位管理员或显式重置指定管理员")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--username", help="自定义用户名并交互设置密码")
    mode.add_argument("--reset-admin", metavar="USERNAME", help="将指定管理员重置为默认账号和密码")
    parser.add_argument("--display-name", default="系统管理员")
    args = parser.parse_args()
    try:
        if args.reset_admin is not None:
            reset_admin(args.reset_admin.strip().lower())
            print("指定管理员已重置，原会话已失效。")
            return
        password = DEFAULT_ADMIN
        if args.username is not None:
            if not sys.stdin.isatty():
                parser.exit(1, "请在交互式终端运行初始化命令\n")
            password = getpass.getpass("初始密码：")
            if password != getpass.getpass("确认密码："):
                parser.exit(1, "两次密码输入不一致\n")
        initialize_admin(DEFAULT_ADMIN if args.username is None else args.username, args.display_name, password)
    except ValidationError:
        parser.exit(1, "请检查用户名、姓名及初始密码\n")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print("管理员已创建。")


if __name__ == "__main__":
    main()
