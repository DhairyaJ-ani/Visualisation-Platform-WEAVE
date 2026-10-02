"""AI process settings. Core database setup stays in app.database."""

import os
from pathlib import Path
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


_BACKEND_ENV = Path(__file__).resolve().parent.parent / ".env"
_ROOT_ENV = _BACKEND_ENV.parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(_ROOT_ENV), str(_BACKEND_ENV)],
        extra="ignore",
    )

    ai_enabled: bool = True
    llm_provider: str = "auto"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_timeout_s: float = 20
    ai_retry_base_s: float = 0.25
    embed_provider: str = "hash"
    embed_model: str = "text-embedding-3-small"
    embed_api_key: str = ""
    embed_timeout_s: float = 20
    vector_backend: str = "memory"
    chroma_path: str = "./data/chroma"
    max_context_tokens: int = 6000
    sim_threshold: float = -1  # -1 = pick per embedding provider
    ai_rate_limit: int = 30
    cors_origins: str = "*"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings() -> None:
    get_settings.cache_clear()


def ai_enabled() -> bool:
    raw = os.getenv("AI_ENABLED")
    if raw is None:
        return True
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def auto_organize_enabled() -> bool:
    """AUTO_ORGANIZE=false turns off automatic grouping of newly collected pages."""
    return os.getenv("AUTO_ORGANIZE", "true").strip().lower() in {"1", "true", "yes", "on"}


def auto_backgrounds_enabled() -> bool:
    """AUTO_BACKGROUNDS=false stops the automatic wallpaper search for new groups."""
    return os.getenv("AUTO_BACKGROUNDS", "true").strip().lower() in {"1", "true", "yes", "on"}


def ai_fallback_enabled() -> bool:
    """AI_FALLBACK=false makes a failing hosted model return an error instead of the offline extractive answer."""
    return os.getenv("AI_FALLBACK", "true").strip().lower() in {"1", "true", "yes", "on"}
