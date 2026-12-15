"""Environment-based configuration (pydantic-settings).

All secrets come from the environment. Nothing sensitive has a real default:
if ADMIN_TOKEN / GROQ_API_KEY are unset, the corresponding features refuse
to run instead of falling back to a guessable value.
"""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "MediBot API"
    environment: str = "development"

    # Neon Postgres in production, e.g.
    # postgresql://user:pass@host/db?sslmode=require
    # The sqlite default only exists so the app can boot locally / in tests.
    database_url: str = "sqlite:///./medibot.db"

    groq_api_key: str | None = None
    groq_model: str = "llama-3.1-8b-instant"
    admin_token: str | None = None

    # Comma-separated list of allowed browser origins (the Next.js frontend).
    cors_origins: str = "http://localhost:3000"

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384
    fastembed_cache_path: str | None = None

    # Retrieval
    top_k: int = 5
    similarity_threshold: float = 0.35

    # Upload / ingestion caps (protect the 1 GB Neon free tier + 512 MB RAM)
    max_upload_mb: int = 20
    max_pdf_pages: int = 500
    chunk_size: int = 800
    chunk_overlap: int = 120
    worker_enabled: bool = True
    worker_poll_seconds: float = 2.0
    job_stale_seconds: int = 300
    job_max_attempts: int = 3
    embed_batch_size: int = 16

    # Rate limits (per IP, in-memory; single free instance so this is enough)
    chat_rate_limit: int = 20
    chat_rate_window_seconds: int = 60
    admin_rate_limit: int = 30
    admin_rate_window_seconds: int = 60

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        # Neon/Heroku-style URLs -> SQLAlchemy + psycopg v3 dialect.
        if value.startswith("postgres://"):
            value = "postgresql://" + value[len("postgres://"):]
        if value.startswith("postgresql://"):
            value = "postgresql+psycopg://" + value[len("postgresql://"):]
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
