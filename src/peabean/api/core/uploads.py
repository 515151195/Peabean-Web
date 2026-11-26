"""服务层只依赖文件读取协议，兼容 FastAPI UploadFile。"""

from typing import Protocol


class UploadSource(Protocol):
    filename: str | None

    async def read(self, size: int = -1) -> bytes: ...

    async def close(self) -> None: ...
