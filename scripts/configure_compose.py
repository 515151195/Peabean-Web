"""生成仅用于本地 Docker Compose 的配置；不覆盖现有 .env。"""

from pathlib import Path
import os
import secrets


def main():
    root = Path(__file__).resolve().parents[1]
    target = root / ".env"
    content = (
        "# 本地 Docker Compose 配置；不要提交。\n"
        f"MYSQL_PASSWORD={secrets.token_urlsafe(24)}\n"
        f"MYSQL_ROOT_PASSWORD={secrets.token_urlsafe(32)}\n"
        f"PEABEAN_SECRET_KEY={secrets.token_urlsafe(48)}\n"
    )
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise SystemExit(".env 已存在，未覆盖。请参考 docs/BACKEND.md，将三个 Compose 密钥追加到现有配置。")
    with os.fdopen(fd, "w") as stream:
        stream.write(content)
    print(f"已生成 {target}，现在可以运行 docker compose up --build。")


if __name__ == "__main__":
    main()
