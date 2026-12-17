"""Central application settings.

Runtime-only configuration is read with ``os.getenv`` where it predates this
module; new RAG/MCP settings live here. No secret values are stored in the
repository.
"""

from __future__ import annotations

import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "MedGuard AI"
    app_env: str = "development"
    log_level: str = "INFO"
    medguard_api_url: str = "http://127.0.0.1:8000"

    # RAG generation is optional. Without a configured endpoint the generator
    # uses a deterministic extractive fallback with the same citation shape.
    medguard_llm_base_url: str | None = None
    medguard_llm_api_key: str | None = None
    medguard_llm_model: str = "gpt-4o-mini"
    medguard_llm_timeout: float = 30.0

    @property
    def llm_enabled(self) -> bool:
        return bool(self.medguard_llm_base_url and self.medguard_llm_api_key)


def get_settings() -> Settings:
    return Settings()


def llm_status() -> dict:
    settings = get_settings()
    return {
        "enabled": settings.llm_enabled,
        "provider": (
            "openai-compatible" if settings.llm_enabled else "extractive-fallback"
        ),
        "model": settings.medguard_llm_model if settings.llm_enabled else None,
        "base_url_configured": bool(settings.medguard_llm_base_url),
    }


def api_base_url() -> str:
    return os.getenv("MEDGUARD_API_URL", "http://127.0.0.1:8000").rstrip("/")
