from typing import Literal

from pydantic import (
    Field,
    field_validator,
    model_validator,
)

from .base import Input
from .projects import RevisionInput


class ConvertOptions(Input):
    width: int | None = Field(default=None, ge=1, le=256)
    height: int | None = Field(default=None, ge=1, le=256)
    long_edge: int = Field(default=64, ge=1, le=256)
    mode: Literal["area", "pixel"] = "area"
    distance: Literal["lab", "rgb"] = "lab"
    max_colors: int | None = Field(default=32, ge=1, le=221)
    alpha_threshold: int = Field(default=128, ge=1, le=255)
    background: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    outline: float = Field(default=0, ge=0, le=2)

    @model_validator(mode="after")
    def dimensions(self):
        if self.width is not None and self.height is not None:
            raise ValueError("宽高只能指定一个，另一边自动保持比例")
        return self


class ConversionCreate(RevisionInput):
    asset_id: str = Field(min_length=32, max_length=32)
    options: ConvertOptions = Field(default_factory=ConvertOptions)


class GridSave(RevisionInput):
    base_version_id: str = Field(min_length=32, max_length=32)
    cells: list[list[str | None]] = Field(min_length=1, max_length=256)

    @field_validator("cells")
    @classmethod
    def bounded_grid(cls, cells):
        if not cells[0] or len(cells[0]) > 256 or any(len(row) != len(cells[0]) for row in cells):
            raise ValueError("网格必须是非空矩形，每边最多 256 格")
        if any(code is not None and (not code or len(code) > 20) for row in cells for code in row):
            raise ValueError("色号长度应为 1～20；空白格请传 null")
        return cells
