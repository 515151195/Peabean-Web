from pydantic import (
    Field,
)

from .base import Input


class BanInput(Input):
    banned: bool
    reason: str = Field(min_length=1, max_length=300)
