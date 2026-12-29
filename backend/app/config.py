from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://krikbuzz:krikbuzz@localhost:5432/krikbuzz"
    jwt_secret: str = "change-me-to-a-long-random-string"
    jwt_expiry_minutes: int = 1440
    admin_email: str = ""
    admin_password: str = ""
    admin_name: str = "Admin"
    fan_email: str = ""
    fan_password: str = ""
    fan_name: str = "Fan"
    cors_origins: str = "http://localhost:5173"
    cors_origin_regex: str = ""
    simulator_enabled: bool = True
    simulator_interval_seconds: float = 3
    result_hold_seconds: float = 12
    redis_url: str = "redis://localhost:6379/0"
    llm_provider: str = "groq"
    groq_api_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    vapid_subject: str = "mailto:admin@krikbuzz.com"

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value.removeprefix("postgres://")
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value.removeprefix("postgresql://")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
