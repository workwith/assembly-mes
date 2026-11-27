from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class WarehouseInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class CategoryCreate(WarehouseInput):
    name: str = Field(min_length=1, max_length=80)


class CategoryView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class SpareInput(WarehouseInput):
    category_id: Annotated[int, Field(strict=True, gt=0)]
    name: str = Field(min_length=1, max_length=160)
    specification: str = Field(max_length=240)
    rack: str = Field(min_length=1, max_length=60)
    level: str = Field(min_length=1, max_length=30)
    slot: str = Field(min_length=1, max_length=30)
    quantity: Annotated[int, Field(strict=True, ge=0, le=2147483647)]
    revision: Annotated[int, Field(strict=True, gt=0)] | None = None
    remove_photo: bool = False


class StockView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    name: str
    specification: str
    rack: str
    level: str
    slot: str
    quantity: int
    revision: int
    updated_at: datetime
    photo_url: str | None = None


class StockPage(BaseModel):
    items: list[StockView]
    total: int
