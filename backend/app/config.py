"""Environment-based configuration (pydantic-settings).

All secrets come from the environment. Nothing sensitive has a real default:
if GROQ_API_KEY is unset, chat refuses to run instead of falling back to a
guessable value.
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
    groq_model: str = "openai/gpt-oss-20b"

    # Comma-separated list of allowed browser origins (the Vite frontend).
    cors_origins: str = "http://localhost:5173"

    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384
    fastembed_cache_path: str | None = None

    # Retrieval (hybrid: vector + keyword, fused by reciprocal rank fusion)
    top_k: int = 5
    similarity_threshold: float = 0.35
    # Candidate pool per retriever before fusion; wider than top_k so the
    # keyword list can rescue exact-term chunks the vector list ranked low.
    retrieval_candidates: int = 20
    rrf_k: int = 60
    # A keyword-only candidate (cosine below similarity_threshold) still
    # passes the no-match gate only with this much literal term coverage
    # and at least this cosine floor.
    keyword_min_coverage: float = 0.5
    # Phase 2 cross-encoder reranking of the gate-passing candidates.
    # Measured 2026-12-22: hit@1 0.76 -> 0.84, MRR 0.83 -> 0.87 on the
    # 25-question eval; peak RSS 329 MB with both models at batch 4,
    # inside Render Free's 512 MB. RERANK_ENABLED=false disables it.
    rerank_enabled: bool = True
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    rerank_candidates: int = 20
    # Phase 4 follow-up query rewriting + corrective retry (deterministic,
    # no extra LLM call). QUERY_REWRITE_ENABLED=false disables both.
    query_rewrite_enabled: bool = True
    keyword_min_similarity: float = 0.25

    # Upload / ingestion caps (protect the 1 GB Neon free tier + 512 MB RAM)
    max_upload_mb: int = 20
    max_pdf_pages: int = 500
    max_docs_per_user: int = 5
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
    upload_rate_limit: int = 5
    upload_rate_window_seconds: int = 3600
    # Proxies in front of the app. 0 = use the socket IP and ignore
    # X-Forwarded-For; N = use the Nth entry from the RIGHT of it (each trusted
    # proxy appends the address it saw, so only the right end can be trusted).
    trusted_proxy_hops: int = 0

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
