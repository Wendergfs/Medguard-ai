from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "MedGuard AI"
    app_env: str = "development"
    log_level: str = "INFO"
    medguard_mode: Literal["live", "demo"] = "live"
    medguard_api_key: SecretStr = SecretStr("")
    medguard_db_path: Path = Path("data/research.sqlite3")
    medguard_queue_limit: int = Field(default=20, ge=1, le=100)
    medguard_worker_enabled: bool = True
    medguard_label_index: Path | None = None
    neo4j_uri: str = ""
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr = SecretStr("")
    source_timeout: float = Field(default=10, ge=1, le=30)
    source_cache_seconds: int = Field(default=900, ge=0, le=3600)
    pubmed_email: str = ""

    @field_validator("medguard_label_index", mode="before")
    @classmethod
    def empty_index(cls, value):
        return value or None

    @property
    def configured(self) -> bool:
        return len(self.medguard_api_key.get_secret_value()) >= 24
