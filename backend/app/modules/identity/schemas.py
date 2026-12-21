from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

def normalize_username(value):
    return value.strip().lower() if isinstance(value, str) else value


Username = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]*$"),
    BeforeValidator(normalize_username),
]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Password = Annotated[str, StringConstraints(min_length=1)]
RoleCode = Literal["administrator", "assembler", "warehouse"]


def execution_role(code: str) -> str:
    return "assembler" if code == "inspector" else code


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    username: Username
    password: Password


class ResetPassword(Input):
    password: Password


class ChangePassword(ResetPassword):
    current_password: Password


class UserSettings(Input):
    display_name: Label
    active: bool = True
    team_id: Annotated[int, Field(gt=0)] | None = None
    roles: Annotated[set[RoleCode], Field(min_length=1)]


class CreateUser(UserSettings, ResetPassword):
    username: Username


class UserView(BaseModel):
    id: int
    username: str
    display_name: str
    active: bool
    must_change_password: bool
    team_id: int | None
    roles: list[str]


class Profile(UserView):
    permissions: list[str]


class CreateTeam(Input):
    name: Label


class TeamView(CreateTeam):
    id: int
    model_config = ConfigDict(from_attributes=True)


class RoleView(BaseModel):
    code: str
    label: str
    model_config = ConfigDict(from_attributes=True)


class AuditView(BaseModel):
    id: int
    actor_id: int | None
    action: str
    target_type: str
    target_id: int | None
    detail: dict
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)
