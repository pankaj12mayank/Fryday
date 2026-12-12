"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for Fryday."""

    APP_NAME: str = "Fryday – HR & PMO Performance Management System"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = "postgresql+psycopg2://Fryday:Fryday_pass@localhost:5432/Fryday"
    SECRET_KEY: str = "Fryday-dev-secret-key-change-in-production-64bytes"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    UPLOAD_DIR: str = str(Path(__file__).resolve().parents[2] / "uploads")
    BACKUP_DIR: str = str(Path(__file__).resolve().parents[2] / "backups")
    MAX_UPLOAD_SIZE_MB: int = 20

    # Security & HTTPS settings (override via environment variables in production)
    HTTPS_ENABLED: bool = False
    SECURE_COOKIES: bool = False
    TRUST_PROXY_HEADERS: bool = True
    ALLOWED_ORIGINS: str = ""

    # Secrets encryption (Fernet key, base64 urlsafe). Set in production.
    CONFIG_ENCRYPTION_KEY: str = ""

    # S3-compatible backup storage (Cloudflare R2 / Backblaze B2 / MinIO / AWS S3)
    BACKUP_S3_ENDPOINT_URL: str = ""
    BACKUP_S3_ACCESS_KEY_ID: str = ""
    BACKUP_S3_SECRET_ACCESS_KEY: str = ""
    BACKUP_S3_BUCKET: str = ""
    BACKUP_S3_REGION: str = "auto"
    BACKUP_S3_PREFIX: str = "fryday-backups"
    BACKUP_ENCRYPTION_KEY: str = ""  # Fernet key for backup archives; falls back to CONFIG_ENCRYPTION_KEY/derived
    BACKUP_RETENTION_DAYS: int = 30
    BACKUP_S3_RETENTION_DAYS: int = 30

    # Runtime roles
    RUN_MIGRATIONS: bool = True
    SCHEDULER_ENABLED: bool = True

    INITIAL_ADMIN_EMAIL: str = "admin@teampulse.com"
    INITIAL_ADMIN_NAME: str = "System Administrator"
    INITIAL_ADMIN_PASSWORD: str = "Admin@12345!"

    # Latest published Windows desktop build (bump together with native/desktop).
    DESKTOP_APP_VERSION: str = "1.7.0"

    # Canonical public address used in emails (reset/invite links). When empty,
    # the request Host is used (development only).
    APP_BASE_URL: str = ""
    # Per-IP limit for unauthenticated auth endpoints (per minute).
    AUTH_RATE_LIMIT_PER_MINUTE: int = 30

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    settings = Settings()
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    Path(settings.BACKUP_DIR).mkdir(parents=True, exist_ok=True)
    return settings
