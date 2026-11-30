from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.production.schemas import Input, PositiveId, Quantity, Reason, RequirementView, TaskState, TaskView, UnitView

Action = Literal["install", "evidence", "finish", "remove_photo", "replace_photo"]


class AllocationInput(Input):
    task_id: PositiveId
    requirement_id: PositiveId
    quantity: Quantity
    reason: Reason


class Totals(BaseModel):
    required: Decimal
    installed: Decimal
    remaining: Decimal


class PartNote(BaseModel):
    id: int
    text: str
    author: str
    created_at: datetime


class PartView(BaseModel):
    requirement: RequirementView
    purpose: Literal["install", "reference", "inspect"]
    critical: bool
    photo_required: bool
    has_completion_photo: bool
    instruction: str
    unit: Totals
    order: Totals
    task: Totals | None
    hierarchy: list[str]
    notes: list[PartNote]


class DependencyView(BaseModel):
    code: str
    name: str
    status: TaskState


class TaskListItem(BaseModel):
    task: TaskView
    device: UnitView
    can_execute: bool
    dependency_ready: bool
    prerequisites: list[DependencyView]


class ScanView(BaseModel):
    device: UnitView
    tasks: list[TaskListItem]


class PhotoView(BaseModel):
    id: int
    url: str
    requirement_id: int | None


class AssemblyTaskView(TaskListItem):
    parts: list[PartView]
    unallocated: list[str]
    photos: list[PhotoView]
    operation_photo_count: int
    can_finish: bool
    can_change_photos: bool
    can_add_part_notes: bool


class Receipt(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    request_key: UUID
    kind: Literal["install", "evidence", "finish", "inspect", "remove_photo", "replace_photo"]
    task_id: int
    unit_id: int
    requirement_id: int | None
    position_key: str | None
    quantity: Decimal | None
    result_status: TaskState | Literal["awaiting_inspection"]
    actor_id: int
    execution_round: int
    created_at: datetime
    note: str | None
