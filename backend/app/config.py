"""Settings read from the repo-root .env file (see .env.example). Import `settings` everywhere."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]  # repo root


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    jwt_secret: str = "dev-only-change-me"
    jwt_expire_minutes: int = 480
    database_url: str = "sqlite:///backend/app.db"
    cors_origins: str = "http://localhost:5173"

    demo_password: str = "change-me"
    demo_mode: bool = True

    as_of: str = "2026-10-31T23:00:00+01:00"  # demo clock = end of training data
    forecast_model: str = "lightgbm"  # catboost (team ensemble) | lightgbm (M1) | baseline (fallback)

    assistant_provider: Literal["groq", "gemini"] = "groq"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "openai/gpt-oss-120b"

    @field_validator("forecast_model")
    @classmethod
    def normalize_forecast_model(cls, value: str) -> str:
        return value.strip().lower()

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def database_url_abs(self) -> str:
        """Relative sqlite paths are resolved from the repo root, so the app works from any working directory."""
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            path = Path(self.database_url[len(prefix):])
            if not path.is_absolute():
                return prefix + (ROOT / path).as_posix()
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
