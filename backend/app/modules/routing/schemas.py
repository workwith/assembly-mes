from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, to_upper=True)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
PositiveId = Annotated[int, Field(gt=0)]
Revision = Annotated[int, Field(gt=0)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RouteHeader(Input):
    name: Name
    description: Annotated[str, StringConstraints(max_length=4000)] = ""


class RouteCreate(RouteHeader):
    product_model_id: PositiveId
    bom_version_id: PositiveId
    code: Code
    version_code: Code


class RouteCopy(Input):
    code: Code | None = None
    version_code: Code
    name: Name | None = None


class MaterialLink(Input):
    bom_item_id: PositiveId
    purpose: Literal["install", "reference", "inspect"]
    quantity: Annotated[Decimal, Field(gt=0, max_digits=1600, decimal_places=384)] | None = None
    critical: bool = False
    photo_required: bool = False
    instruction: Annotated[str, StringConstraints(max_length=2000)] = ""


class MediaLink(Input):
    source: Literal["bom", "upload"]
    id: PositiveId


class Operation(Input):
    key: UUID
    code: Code
    name: Name
    description: Annotated[str, StringConstraints(max_length=4000)] = ""
    workstation: Annotated[str, StringConstraints(max_length=120)] = ""
    role_code: Annotated[str, StringConstraints(min_length=1, max_length=40)] = "assembler"
    instruction: Annotated[str, StringConstraints(max_length=12000)] = ""
    sequence: Annotated[int, Field(gt=0, le=100000)]
    quantity_confirmation: bool = False
    photo_required: bool = False
    min_photos: Annotated[int, Field(ge=0, le=50)] = 0
    inspection_required: bool = False
    materials: list[MaterialLink] = Field(default_factory=list, max_length=500)
    depends_on: list[UUID] = Field(default_factory=list, max_length=200)
    media: list[MediaLink] = Field(default_factory=list, max_length=50)


class RevisionInput(Input):
    revision: Revision


class RouteUpdate(RouteHeader, RevisionInput):
    operations: list[Operation] = Field(max_length=200)

    @model_validator(mode="after")
    def limit_links(self):
        if sum(len(op.materials) + len(op.media) + len(op.depends_on) for op in self.operations) > 10000:
            raise ValueError("a route supports at most 10000 links")
        return self


class RouteSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_model_id: int
    bom_version_id: int
    code: str
    version_code: str
    name: str
    description: str
    status: Literal["draft", "published"]
    revision: int
    created_at: datetime
    published_at: datetime | None


class AssetView(BaseModel):
    id: int
    source: Literal["bom", "upload"]
    name: str
    kind: str
    url: str


class AssetResult(BaseModel):
    asset: AssetView
    revision: int


class RouteView(RouteSummary):
    operations: list[Operation]
    assets: list[AssetView]


class RouteIssue(BaseModel):
    code: str
    message: str
    operation: str | None = None


class RouteValidation(BaseModel):
    errors: list[RouteIssue]
    warnings: list[RouteIssue]
