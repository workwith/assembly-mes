from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Column = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Z]{1,3}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
MediaKind = Literal["image", "instruction", "drawing", "other"]


class ColumnMap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Column
    quantity: Column
    unit: Column | None = None
    code: Column | None = None
    material_key: Column | None = None
    fallback_name: Column | None = None
    specification: Column | None = None
    material_grade: Column | None = None
    position: Column | None = None
    level: Column | None = None
    parent: Column | None = None
    source_total: Column | None = None
    instruction: Column | None = None


class Mapping(BaseModel):
    craftsman: bool = False
    model_config = ConfigDict(extra="forbid")

    sheet: Text
    header_row: int = Field(default=1, ge=1, le=1048575)
    columns: ColumnMap
    hierarchy: Literal["level", "markers", "parent"] = "level"
    base_level: int = Field(default=0, ge=0, le=63)
    marker_columns: list[Column] = Field(default_factory=list, max_length=64)
    default_unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None = None
    allowed_units: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_mapping(self):
        if self.hierarchy == "level" and not self.columns.level:
            raise ValueError("level column is required")
        if self.hierarchy == "markers" and (
            not self.marker_columns or len(set(self.marker_columns)) != len(self.marker_columns)
        ):
            raise ValueError("ordered marker columns must be distinct and nonempty")
        if self.hierarchy == "parent" and (
            not self.columns.position or not self.columns.parent
            or self.columns.position == self.columns.parent
        ):
            raise ValueError("distinct position and parent columns are required")
        if not (self.default_unit or self.columns.unit):
            raise ValueError("map a unit column or provide a default unit")
        if self.allowed_units and self.default_unit and self.default_unit not in self.allowed_units:
            raise ValueError("default unit is outside the allowed units")
        return self


class ModelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Text
    name: Text


class ProductView(ModelInput):
    id: int


class Issue(BaseModel):
    severity: Literal["error", "warning"]
    code: str
    message: str
    row: int | None = None
    cell: str | None = None
    sheet: str | None = None


class ImportReport(BaseModel):
    node_count: int
    level_counts: dict[int, int]
    material_count: int
    repeated_positions: int
    image_references: int
    images_mapped: int
    images_failed: int
    unique_images: int
    error_count: int
    warning_count: int
    issues: list[Issue]


class VersionView(BaseModel):
    id: int
    product_model_id: int
    version_code: str
    status: Literal["draft", "published"]
    source_filename: str
    mapping: Mapping
    report: ImportReport
    created_at: datetime
    published_at: datetime | None


class NodeView(BaseModel):
    id: int
    parent_id: int | None
    material_id: int
    position_key: str
    source_row: int
    level: int
    code: str | None
    name: str
    specification: str | None
    material_grade: str | None
    unit: str
    quantity: str
    cumulative_quantity: str
    unit_quantity: str
    source_total: str | None
    media_count: int


class MediaView(BaseModel):
    id: int
    kind: MediaKind
    title: str
    content_type: str
    source_cell: str | None
    url: str


class NodeDetail(NodeView):
    instruction: str | None
    source_cells: dict[str, str] | None
    media: list[MediaView]


class WorkbookPreviewRow(BaseModel):
    row: int
    name: str
    code: str
    material_grade: str


class WorkbookPreview(BaseModel):
    sheets: list[str]
    selected_sheet: str
    columns: dict[str, str]
    identity_sample: list[WorkbookPreviewRow]
