from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> the repository root, where scripts/ingest_chroma.py builds the store.
_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables (or backend/.env).

    Values that differ between dev and prod have no default, so a missing
    variable stops the app at startup instead of silently using the wrong world.
    """

    # hide_input_in_errors: a config error must never echo values such as the
    # MongoDB URI (which contains the password) into the logs.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    mongodb_uri: str
    mongodb_db_name: str
    cors_origins: str = "http://localhost:5173"
    log_level: Literal["debug", "info", "warn", "error"] = "info"
    # Vector store for /api/search (built by scripts/ingest_chroma.py).
    chroma_path: str = str(_REPO_ROOT / "chroma_store")
    chroma_collection: str = "mccd"
    # For /api/ask. Without a key the rest of the API still works and /api/ask returns 503.
    anthropic_api_key: SecretStr | None = None
    # Each question is a paid Claude call: limit them per visitor and in total.
    ask_per_minute: int = 5
    ask_per_day: int = 100

    @field_validator("log_level", mode="before")
    @classmethod
    def _lowercase_level(cls, value: str) -> str:
        return value.lower() if isinstance(value, str) else value

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
