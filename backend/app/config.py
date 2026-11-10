from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    debug: bool = False

    database_url: str = "postgresql+psycopg2://recoverai:recoverable_local_pwd@db:5432/recoverai"

    test_database_url: Optional[str] = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
