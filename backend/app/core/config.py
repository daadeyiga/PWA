from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://app:app@localhost:5432/myproductivity"
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    cron_secret: str = "change-me"
    frontend_origin: str = "http://localhost:3000"
    timezone: str = "Europe/Amsterdam"


@lru_cache
def get_settings() -> Settings:
    return Settings()
