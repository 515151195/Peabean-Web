from typing import Annotated

from pydantic import (
    Field,
    StringConstraints,
    model_validator,
)

from .base import Input


class ProjectCreate(Input):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    description: str = Field(default="", max_length=2000)
    folder_id: str | None = Field(default=None, max_length=32)
    tag_ids: list[str] = Field(default_factory=list, max_length=20)


class ProjectPatch(Input):
    expected_revision: int = Field(ge=0)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = (
        None
    )
    description: str | None = Field(default=None, max_length=2000)
    folder_id: str | None = Field(default=None, max_length=32)
    tag_ids: list[str] | None = Field(default=None, max_length=20)
    favorite: bool | None = None

    @model_validator(mode="after")
    def non_null(self):
        for field in self.model_fields_set - {"folder_id"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} 不能为 null")
        return self


class RevisionInput(Input):
    expected_revision: int = Field(ge=0)


class CopyInput(Input):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = (
        None
    )
    folder_id: str | None = Field(default=None, max_length=32)
