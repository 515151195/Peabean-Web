from typing import Annotated

from pydantic import (
    StringConstraints,
)

from .base import Input, Name


class FolderInput(Input):
    name: Name


class TagInput(Input):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
