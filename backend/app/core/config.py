from pydantic import ConfigDict
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "Transaction Ledger System"
    APP_ENV: str = "development"
    DATABASE_URL: str

    model_config = ConfigDict(env_file=".env", extra="ignore")


settings = Settings()
