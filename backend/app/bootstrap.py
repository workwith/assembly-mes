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
from app.modules.identity.security import hasher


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
            password_hash=hasher.hash(body.password), must_change_password=True, roles=[role],
        )
        db.add(user)
        db.flush()
        log_event(db, None, "user.bootstrapped", "user", user.id)


def main():
    parser = argparse.ArgumentParser(description="初始化首位管理员")
    parser.add_argument("--username", required=True)
    parser.add_argument("--display-name", default="系统管理员")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.exit(1, "请在交互式终端运行初始化命令\n")
    password = getpass.getpass("初始密码：")
    if password != getpass.getpass("确认密码："):
        parser.exit(1, "两次密码输入不一致\n")
    try:
        initialize_admin(args.username, args.display_name, password)
    except ValidationError:
        parser.exit(1, "请检查用户名、姓名及初始密码\n")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print("管理员已创建。首次登录时须修改密码。")


if __name__ == "__main__":
    main()
