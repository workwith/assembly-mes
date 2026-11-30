from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.bom.schemas import MediaView
from app.modules.routing.schemas import AssetView

OrderState = Literal["draft", "issued", "paused", "closed"]
TaskState = Literal["pending", "in_progress", "completed"]
AssemblyState = Literal["not_started", "in_progress", "completed"]
ExperimentState = Literal["not_run", "in_progress", "passed", "failed"]
ReleaseState = Literal["pending", "released", "blocked"]
PositiveId = Annotated[int, Field(gt=0)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Quantity = Annotated[Decimal, Field(ge=0, max_digits=1600, decimal_places=384)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrderFields(Input):
    name: Label
    note: Annotated[str, StringConstraints(max_length=4000)] = ""
    product_model_id: PositiveId
    bom_version_id: PositiveId
    route_id: PositiveId
    planned_count: Annotated[int, Field(ge=1, le=100)]


class OrderCreate(OrderFields):
    code: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")]


class OrderUpdate(OrderFields):
    revision: PositiveId


class OrderAction(Input):
    revision: PositiveId
    reason: Reason | None = None


class ConfigProposal(Input):
    requirement_id: PositiveId
    quantity: Quantity
    reason: Reason


class ConfigReview(Input):
    decision: Literal["approve", "reject"]
    note: Reason


class Progress(BaseModel):
    total_tasks: int
    completed_tasks: int
    percent: int


class OrderView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    note: str
    product_model_id: int
    bom_version_id: int
    route_id: int
    planned_count: int
    status: OrderState
    revision: int
    created_at: datetime
    issued_at: datetime | None
    closed_at: datetime | None
    close_reason: str | None
    product_name: str
    bom_code: str
    route_code: str
    route_version: str
    active_route_id: int
    active_route_version: str
    unit_count: int
    completed_units: int
    progress: Progress


class UnitView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    work_order_id: int
    ordinal: int
    serial_no: str
    qr_id: UUID
    assembly_status: AssemblyState
    experiment_status: ExperimentState
    release_status: ReleaseState
    order_code: str
    order_status: OrderState
    progress: Progress


class TaskSnapshot(BaseModel):
    code: str
    name: str
    description: str
    workstation: str
    instruction: str
    quantity_confirmation: bool
    photo_required: bool
    min_photos: int
    inspection_required: bool
    media: list[AssetView]


class TaskMaterialView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    requirement_id: int
    purpose: Literal["install", "reference", "inspect"]
    quantity: Decimal | None
    critical: bool
    photo_required: bool
    instruction: str


class TaskView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    unit_id: int
    status: TaskState
    sequence: int
    role_code: str
    assigned_user_id: int | None
    assigned_user_name: str | None
    predecessor_ids: list[int]
    materials: list[TaskMaterialView]
    snapshot: TaskSnapshot


class RequirementSnapshot(BaseModel):
    name: str
    code: str | None
    specification: str | None
    material_grade: str | None = None
    unit: str
    level: int
    parent_bom_item_id: int | None
    local_quantity: Decimal
    instruction: str | None
    media: list[MediaView]


class RequirementView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    bom_item_id: int
    position_key: str
    base_quantity: Decimal
    effective_quantity: Decimal
    allocated_quantity: Decimal
    configured_quantity: Decimal = Decimal(0)
    snapshot: RequirementSnapshot


class ChangeView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    unit_id: int
    requirement_id: int
    before_quantity: Decimal
    requested_quantity: Decimal
    reason: str
    status: Literal["pending", "approved", "rejected"]
    requested_by: int
    requested_at: datetime
    reviewed_by: int | None
    reviewed_at: datetime | None
    review_note: str | None


class DeviceDetail(UnitView):
    tasks: list[TaskView]
    materials: list[RequirementView]


class AdminDeviceDetail(DeviceDetail):
    changes: list[ChangeView]


class MyTask(BaseModel):
    task_id: int
    unit_id: int
    serial_no: str
    qr_id: UUID
    order_code: str
    order_status: OrderState
    status: TaskState
    code: str
    name: str
    workstation: str
    ready: bool


class RouteRevisionInput(Input):
    route_id: PositiveId


class RouteRevisionApply(RouteRevisionInput):
    reason: Reason
    token: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class RevisionOperationView(BaseModel):
    code: str
    name: str
    prior_name: str | None = None


class RevisionUnitView(BaseModel):
    serial_no: str
    added: list[RevisionOperationView]
    updated: list[RevisionOperationView]
    retained: list[RevisionOperationView]


class RouteRevisionPreview(BaseModel):
    token: str
    from_version: str
    to_version: str
    devices: list[RevisionUnitView]
