from pydantic import (
    Field,
)

from .base import Input


class ShareCreate(Input):
    version_id: str | None = Field(default=None, max_length=32)
    expires_days: int = Field(default=30, ge=1, le=90)
