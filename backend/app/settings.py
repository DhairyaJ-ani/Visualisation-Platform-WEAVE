"""AI process settings. Core database setup stays in app.database."""

import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ai_enabled: bool = False
    llm_provider: str = "fake"
    llm_model: str = "gpt-4o-mini"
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
    sim_threshold: float = 0.55
    ai_rate_limit: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings() -> None:
    get_settings.cache_clear()


def ai_enabled() -> bool:
    raw = os.getenv("AI_ENABLED")
    if raw is None:
        return False
    return raw.strip().lower() in {"1", "true", "yes", "on"}
