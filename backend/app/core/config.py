from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "Transaction Ledger System"
    APP_ENV: str = "development"
    APP_VERSION: str = "2.0.0"
    DATABASE_URL: str
    API_KEY_PEPPER: str = Field(min_length=16)
    RATE_LIMIT: str = "60/minute"
    RATE_LIMIT_STORAGE_URI: str = "memory://"
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0, le=100)
    DB_POOL_RECYCLE_SECONDS: int = Field(default=1800, ge=60)
    TRANSFER_RETRY_ATTEMPTS: int = Field(default=3, ge=1, le=5)
    IDEMPOTENCY_TTL_HOURS: int = Field(default=24, ge=1, le=168)
    LOG_LEVEL: str = "INFO"
    ALLOWED_HOSTS: str = "*"
    ALLOWED_ORIGINS: str = "http://localhost:3000"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    # Required values are supplied by pydantic-settings from the environment/.env.
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
