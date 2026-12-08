
"""Application settings loaded from environment variables and backend/.env."""

from functools import lru_cache
from pathlib import Path
import secrets

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "database" / "smartshelf.db"

_PROCESS_FALLBACK_SECRET = secrets.token_urlsafe(32)

load_dotenv(BACKEND_DIR / ".env")


class Settings(BaseSettings):

    app_name: str = "SmartShelf AI Backend"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = True

    host: str = "0.0.0.0"
    port: int = 8000

    cors_origins: str = (
        "http://localhost:5173,"
        "http://127.0.0.1:5173,"
        "https://smart-shelf-ai-zeta.vercel.app"
    )

    database_url: str = ""
    turso_database_url: str = ""
    turso_auth_token: str = ""

    # Groq AI
    groq_api_key: str = ""
    llm_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_timeout_seconds: float = Field(default=25.0, ge=1.0, le=120.0)
    groq_max_retries: int = Field(default=2, ge=0, le=5)

    # Alert Scheduler
    alert_scheduler_enabled: bool = True
    alert_scheduler_interval_seconds: float = Field(
        default=60.0, ge=0.1, le=86400.0
    )

    # Semantic Retrieval - KEEP ENABLED
    semantic_retrieval_enabled: bool = True
    semantic_vector_backend: str = "chromadb"
    embedding_model_name: str = (
        "sentence-transformers/all-MiniLM-L6-v2"
    )
    semantic_index_path: str = ""
    embedding_local_files_only: bool = False

    # Authentication
    require_auth: bool = False
    auth_secret_key: str = _PROCESS_FALLBACK_SECRET
    auth_token_ttl_seconds: int = Field(
        default=86400, ge=60, le=2592000
    )
    auth_max_failed_attempts: int = Field(
        default=5, ge=2, le=20
    )
    auth_lockout_seconds: int = Field(
        default=60, ge=5, le=3600
    )
    google_client_id: str = ""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def resolved_turso_url(self) -> str:
        return self.turso_database_url.strip()

    @property
    def resolved_turso_token(self) -> str:
        return self.turso_auth_token.strip()

    @property
    def is_turso_configured(self) -> bool:
        return bool(self.resolved_turso_url)

    @property
    def resolved_database_url(self) -> str:
        if self.database_url.strip():
            return self.database_url.strip()

        DEFAULT_DB_PATH.parent.mkdir(
            parents=True, exist_ok=True
        )
        return f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip() and origin.strip() != "*"
        ]

    @property
    def resolved_groq_api_key(self) -> str:
        return (
            self.groq_api_key or self.llm_api_key
        ).strip()

    @property
    def is_groq_configured(self) -> bool:
        key = self.resolved_groq_api_key
        return bool(key) and not key.lower().startswith("your_")


@lru_cache
def get_settings() -> Settings:
    return Settings()
