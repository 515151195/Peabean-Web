"""业务服务需要的运行环境；HTTP Request 只在 routes 层读取。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .config import Settings

if TYPE_CHECKING:
    from peabean.api.infrastructure.storage import Storage


@dataclass(frozen=True, slots=True)
class ServiceContext:
    settings: Settings
    storage: Storage
    secret: str
    redis: Any = None
    client_host: str = "unknown"
    user_agent: str = ""
    session_id: str | None = None
