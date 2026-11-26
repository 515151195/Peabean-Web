"""业务层的下载结果，不依赖 FastAPI 的 Response 类型。"""

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FileDownload:
    path: Path
    filename: str | None = None
    media_type: str | None = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BytesDownload:
    content: str | bytes
    media_type: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
