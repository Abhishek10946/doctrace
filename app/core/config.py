"""Application configuration.

All runtime configuration is sourced from environment variables (optionally
via a ``.env`` file) using ``pydantic-settings``. A cached accessor is
provided so the settings object behaves as a process-wide singleton while
remaining trivially overridable in tests.
"""

from __future__ import annotations

from enum import Enum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DocStoreBackend(str, Enum):
    """Supported document-store backends for large JSON payloads."""

    JSON = "json"
    MONGO = "mongo"


class LLMProvider(str, Enum):
    """Supported LLM providers for test-case generation."""

    ANTHROPIC = "anthropic"
    GROQ = "groq"
    MOCK = "mock"


class Settings(BaseSettings):
    """Central, validated application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Application -----------------------------------------------------
    app_name: str = "DocTrace"
    app_env: str = Field(default="development", description="development|production|test")
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_json: bool = Field(default=False, description="Emit structured JSON logs.")

    # --- Storage ---------------------------------------------------------
    data_dir: Path = Path("data")
    database_url: str = "sqlite:///data/doctrace.db"
    doc_store_backend: DocStoreBackend = DocStoreBackend.JSON
    json_store_dir: Path = Path("data/docstore")
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "doctrace"

    # --- Parsing / OCR ---------------------------------------------------
    ocr_enabled: bool = True
    ocr_language: str = "eng"
    ocr_dpi: int = 220
    ocr_min_native_chars: int = 24
    header_footer_filter: bool = True
    max_upload_mb: int = 60

    # --- Selection engine -------------------------------------------------
    selection_min_score: float = 0.55
    selection_max_nodes: int = 20

    # --- LLM ---------------------------------------------------------------
    llm_provider: LLMProvider = LLMProvider.MOCK
    groq_api_key: str = ""
    groq_api_url: str = "https://api.groq.com/openai/v1/chat/completions"
    groq_model: str = "llama-3.3-70b-versatile"
    anthropic_api_key: str = ""
    anthropic_api_url: str = "https://api.anthropic.com/v1/messages"
    anthropic_version: str = "2023-06-01"
    llm_model: str = "claude-sonnet-4-6"
    llm_max_tokens: int = 2048
    llm_temperature: float = 0.2
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 2
    llm_repair_attempts: int = 1

    # --- Versioning / diff --------------------------------------------------
    match_similarity_threshold: float = 0.55
    allow_duplicate_versions: bool = False

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, value: str) -> str:
        return value.upper()

    @property
    def uploads_dir(self) -> Path:
        """Directory where original uploaded PDFs are persisted."""
        return self.data_dir / "uploads"

    @property
    def resolved_database_url(self) -> str:
        """Database URL with the default SQLite file placed under data_dir.

        Only the built-in default is redirected; an explicitly configured
        ``DATABASE_URL`` (Postgres, a custom path, ``:memory:`` in tests) is
        always honoured verbatim.
        """
        if self.database_url == "sqlite:///data/doctrace.db":
            # as_posix() keeps the URL canonical on Windows (no backslashes).
            return f"sqlite:///{(self.data_dir / 'doctrace.db').as_posix()}"
        return self.database_url

    @property
    def resolved_json_store_dir(self) -> Path:
        """JSON document-store dir, defaulted under data_dir."""
        if self.json_store_dir == Path("data/docstore"):
            return self.data_dir / "docstore"
        return self.json_store_dir

    def ensure_directories(self) -> None:
        """Create the runtime directories the app writes to."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        if self.doc_store_backend is DocStoreBackend.JSON:
            self.resolved_json_store_dir.mkdir(parents=True, exist_ok=True)

    @property
    def is_test(self) -> bool:
        return self.app_env.lower() == "test"


@lru_cache
def get_settings() -> Settings:
    """Return a cached :class:`Settings` instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear the settings cache (used by tests to re-read env vars)."""
    get_settings.cache_clear()
