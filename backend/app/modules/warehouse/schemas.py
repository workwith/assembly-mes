from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class WarehouseInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class CategoryCreate(WarehouseInput):
    name: str = Field(min_length=1, max_length=80)


class CategoryView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class SpareInput(WarehouseInput):
    category_id: Annotated[int, Field(strict=True, gt=0)] | None = None
    name: str = Field("", max_length=160)
    specification: str = Field("", max_length=240)
    rack: str = Field("", max_length=60)
    level: str = Field("", max_length=30)
    slot: str = Field("", max_length=30)
    quantity: Decimal = Field(Decimal(0), ge=0, max_digits=18, decimal_places=6)
    revision: Annotated[int, Field(strict=True, gt=0)] | None = None
    remove_photo: bool = False
    adjustment_note: str = Field("", max_length=500)


class StockView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int | None
    name: str
    specification: str
    rack: str
    level: str
    slot: str
    catalog_id: int | None
    quantity: int | str
    unit: str = "件"
    code: str = ""
    revision: int
    updated_at: datetime
    photo_url: str | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def format_quantity(cls, value):
        value = Decimal(value)
        return int(value) if value == int(value) else format(value.normalize(), "f")


class StockDetail(StockView):
    category_name: str | None
    operator_name: str | None
    created_at: datetime | None


class StockPage(BaseModel):
    items: list[StockView]
    total: int


class ArrivalFields(WarehouseInput):
    name: str = Field(min_length=1, max_length=160)
    specification: str = Field("", max_length=240)
    quantity: Decimal | None = Field(None, gt=0, max_digits=18, decimal_places=6)
    unit: str = Field("", max_length=30)
    supplier: str = Field("", max_length=160)
    tracking_number: str = Field("", max_length=100)
    note: str = Field("", max_length=1000)


class ArrivalInput(ArrivalFields):
    request_key: UUID


class ArrivalView(ArrivalFields):
    id: int
    operator_id: int
    operator_name: str
    created_at: datetime
    photo_urls: list[str]


class ArrivalPage(BaseModel):
    items: list[ArrivalView]
    total: int


class CatalogInput(WarehouseInput):
    code: str = Field("", max_length=80)
    name: str = Field(min_length=1, max_length=160)
    drawing: str = Field("", max_length=200)
    specification: str = Field("", max_length=240)
    unit: str = Field("件", min_length=1, max_length=30)
    grade: str = Field("", max_length=100)
    sourcing: str = Field("", max_length=30)
    note: str = Field("", max_length=500)
    category_id: int | None = Field(None, gt=0)
    material_id: int | None = Field(None, gt=0)


class LocationInput(WarehouseInput):
    rack: str = Field("", max_length=60)
    level: str = Field("", max_length=30)
    slot: str = Field("", max_length=30)
    stock_id: int | None = Field(None, gt=0)
    revision: int | None = Field(None, gt=0)


class MovementLine(WarehouseInput):
    stock_id: int = Field(gt=0)
    revision: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=6)


class Movement(WarehouseInput):
    request_key: UUID
    kind: str = Field(pattern="^(in|out)$")
    reason: str = Field(min_length=1, max_length=80)
    reference: str = Field("", max_length=120)
    note: str = Field("", max_length=500)
    lines: list[MovementLine] = Field(min_length=1, max_length=100)
