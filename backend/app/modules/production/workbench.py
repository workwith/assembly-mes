from datetime import UTC, date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, or_, select, true

from app.modules.audit.service import log_event
from app.modules.identity.security import Db, fail

from .api import Manager, WRITE, get_order
from .models import ExecutionTask, ProductionUnit, WorkOrder, WorkOrderIssue
from .schemas import Input, Label, PositiveId

router = APIRouter(prefix="/production", tags=["生产工作台"])
IssueStatus = Literal["pending", "in_progress", "resolved"]


class ProductionOverview(BaseModel):
    draft_orders: int
    issued_orders: int
    paused_orders: int
    closed_orders: int
    pending_units: int
    active_units: int
    completed_units: int
    pending_tasks: int
    active_tasks: int
    completed_tasks: int


class IssueCreate(Input):
    title: Label
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    order_id: PositiveId
    due_on: date


class IssueUpdate(IssueCreate):
    revision: PositiveId
    status: IssueStatus


class IssueView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    order_code: str
    order_name: str
    title: str
    description: str
    due_on: date
    status: IssueStatus
    overdue: bool
    revision: int


class OrderOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str


@router.get("/overview", response_model=ProductionOverview)
def overview(_: Manager, db: Db):
    def counts(model, column, buckets):
        columns = [func.count().filter(column == state).label(label) for state, label in buckets]
        return select(*columns).select_from(model).subquery()

    orders = counts(WorkOrder, WorkOrder.status, [
        ("draft", "draft_orders"), ("issued", "issued_orders"), ("paused", "paused_orders"), ("closed", "closed_orders"),
    ])
    devices = counts(ProductionUnit, ProductionUnit.assembly_status, [
        ("not_started", "pending_units"), ("in_progress", "active_units"), ("completed", "completed_units"),
    ])
    tasks = counts(ExecutionTask, ExecutionTask.status, [
        ("pending", "pending_tasks"), ("in_progress", "active_tasks"), ("completed", "completed_tasks"),
    ])
    statement = select(orders, devices, tasks).select_from(orders.join(devices, true()).join(tasks, true()))
    return db.execute(statement).mappings().one()


def issue_view(item: WorkOrderIssue, order: WorkOrder, today: date):
    return IssueView(id=item.id, order_id=item.order_id, order_code=order.code, order_name=order.name,
        title=item.title, description=item.description, due_on=item.due_on, status=item.status,
        overdue=item.status != "resolved" and item.due_on < today, revision=item.revision)


def today_at_site():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


@router.get("/issues/order-options", response_model=list[OrderOption])
def issue_orders(_: Manager, db: Db, query: Annotated[str, Query(max_length=160)] = ""):
    statement = select(WorkOrder.id, WorkOrder.code, WorkOrder.name)
    if term := query.strip():
        statement = statement.where(or_(
            WorkOrder.code.icontains(term, autoescape=True), WorkOrder.name.icontains(term, autoescape=True),
        ))
    return list(db.execute(statement.order_by(WorkOrder.id.desc()).limit(25)).mappings())


@router.get("/issues", response_model=list[IssueView])
def list_issues(_: Manager, db: Db, offset: Annotated[int, Query(ge=0)] = 0,
    status: Literal["pending", "in_progress", "resolved", "overdue"] | None = None,
):
    today = today_at_site()
    statement = select(WorkOrderIssue, WorkOrder).join(WorkOrder, WorkOrder.id == WorkOrderIssue.order_id)
    if status == "overdue":
        statement = statement.where(WorkOrderIssue.status != "resolved", WorkOrderIssue.due_on < today)
    elif status:
        statement = statement.where(WorkOrderIssue.status == status)
    statement = statement.order_by(WorkOrderIssue.status == "resolved", WorkOrderIssue.due_on, WorkOrderIssue.id)
    return [issue_view(issue, order, today) for issue, order in db.execute(statement.offset(offset).limit(30))]


@router.post("/issues", response_model=IssueView, dependencies=WRITE, status_code=201)
def create_issue(body: IssueCreate, actor: Manager, db: Db):
    order = get_order(db, body.order_id, edit=True)
    issue = WorkOrderIssue(**body.model_dump(), status="pending", revision=1, created_by=actor.id, updated_by=actor.id)
    db.add(issue)
    db.flush()
    log_event(db, actor.id, "production.issue_created", "work_order_issue", issue.id, order_id=order.id)
    result = issue_view(issue, order, today_at_site())
    db.commit()
    return result


@router.put("/issues/{issue_id}", response_model=IssueView, dependencies=WRITE)
def update_issue(issue_id: int, body: IssueUpdate, actor: Manager, db: Db):
    issue = db.get(WorkOrderIssue, issue_id, with_for_update=True)
    if issue is None:
        fail(404, "WORK_ORDER_ISSUE_NOT_FOUND")
    if issue.revision != body.revision:
        fail(409, "WORK_ORDER_ISSUE_STALE")
    order = get_order(db, body.order_id, edit=True)
    old_status = issue.status
    for field, value in body.model_dump(exclude={"revision"}).items():
        setattr(issue, field, value)
    issue.revision += 1
    issue.updated_at = datetime.now(UTC)
    issue.updated_by = actor.id
    log_event(db, actor.id, "production.issue_updated", "work_order_issue", issue.id,
              order_id=order.id, previous_status=old_status, status=issue.status)
    result = issue_view(issue, order, today_at_site())
    db.commit()
    return result
