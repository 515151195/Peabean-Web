from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="PEABEAN_", extra="ignore")

    environment: Literal["local", "test", "production"] = "local"
    database_url: str = "sqlite://data/peabean.sqlite3"
    data_dir: Path = Path("data")
    secret_key: SecretStr | None = None
    task_backend: Literal["local", "arq", "manual"] = "local"
    redis_url: str = "redis://localhost:6379/0"
    public_url: str = "http://127.0.0.1:8000"
    frontend_url: str | None = None
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    access_minutes: int = Field(15, ge=1, le=120)
    refresh_days: int = Field(14, ge=1, le=90)
    mail_backend: Literal["file", "smtp"] = "file"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    smtp_use_tls: bool = False
    mail_from: str = "noreply@peabean.local"
    max_projects: int = Field(200, ge=1)
    max_folders: int = Field(100, ge=1)
    max_tags: int = Field(200, ge=1)
    max_versions: int = Field(50, ge=1)
    storage_quota_bytes: int = Field(500 * 1024 * 1024, ge=1)
    daily_conversions: int = Field(100, ge=1)
    active_jobs: int = Field(2, ge=1)
    upload_bytes: int = Field(20 * 1024 * 1024, ge=1, le=20 * 1024 * 1024)
    trash_days: int = Field(30, ge=1)
    deletion_grace_days: int = Field(7, ge=1)
    orphan_hours: int = Field(24, ge=1)
    job_lease_seconds: int = Field(900, ge=30)
    job_attempts: int = Field(3, ge=1, le=10)
    auto_migrate: bool = True

    @model_validator(mode="after")
    def check_production(self):
        if self.environment == "production":
            if self.secret_key is None or len(self.secret_key.get_secret_value()) < 32:
                raise ValueError("生产环境需要至少 32 字符的 PEABEAN_SECRET_KEY")
            if not self.database_url.startswith("mysql://") or self.task_backend != "arq":
                raise ValueError("生产环境使用 MySQL 与 ARQ，请配置 DATABASE_URL 和 TASK_BACKEND")
            if self.mail_backend != "smtp" or not self.public_url.startswith("https://"):
                raise ValueError("生产环境需要 SMTP 和 HTTPS PUBLIC_URL")
            if "*" in self.cors_origins:
                raise ValueError("生产环境应明确配置 CORS 来源")
        if self.task_backend == "manual" and self.environment != "test":
            raise ValueError("manual 任务模式仅用于测试")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
