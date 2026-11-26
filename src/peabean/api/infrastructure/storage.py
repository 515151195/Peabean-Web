import os
import secrets
from pathlib import Path

from peabean.api.core.config import Settings


class Storage:
    def __init__(self, settings: Settings):
        self.root = settings.data_dir.resolve() / "storage"
        self.root.mkdir(parents=True, exist_ok=True)
        self.mail_dir = settings.data_dir.resolve() / "mail"
        self.mail_dir.mkdir(parents=True, exist_ok=True)

    def path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError("文件路径超出存储目录")
        return candidate

    def initialize_secret(self, settings: Settings) -> str:
        if settings.secret_key:
            return settings.secret_key.get_secret_value()
        path = settings.data_dir.resolve() / ".secret-key"
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return path.read_text().strip()
        secret = secrets.token_urlsafe(48)
        with os.fdopen(fd, "w") as stream:
            stream.write(secret)
        return secret


def directory_size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


async def discard_uncommitted_artifacts(path: Path, version_id: str):
    """事务提交边界发生中断时，先检查数据库，不能误删已经提交的文件。"""
    import asyncio
    import logging
    import shutil

    from peabean.api.models import Version

    try:
        if await Version.filter(id=version_id).exists():
            return
    except Exception:
        logging.getLogger(__name__).warning("暂存文件等待维护回收 version_id=%s", version_id)
        return
    await asyncio.to_thread(shutil.rmtree, path, True)
