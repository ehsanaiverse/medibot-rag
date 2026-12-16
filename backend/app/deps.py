"""FastAPI dependencies: settings, DB session, services, owner id, rate limits."""

import re
import threading
import time
from collections import defaultdict, deque
from collections.abc import Iterator

from fastapi import Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_session_factory
from app.services.embeddings import Embeddings, FastEmbedEmbeddings
from app.services.llm import GroqLLM, LLM


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    settings: Settings = request.app.state.settings
    session = get_session_factory(settings.database_url)()
    try:
        yield session
    finally:
        session.close()


def get_embeddings_service(request: Request) -> Embeddings:
    service = getattr(request.app.state, "embeddings", None)
    if service is None:
        settings: Settings = request.app.state.settings
        service = FastEmbedEmbeddings(
            model_name=settings.embedding_model,
            cache_path=settings.fastembed_cache_path,
            batch_size=settings.embed_batch_size,
        )
        request.app.state.embeddings = service
    return service


def get_llm_service(request: Request) -> LLM:
    service = getattr(request.app.state, "llm", None)
    if service is None:
        settings: Settings = request.app.state.settings
        service = GroqLLM(api_key=settings.groq_api_key, model=settings.groq_model)
        request.app.state.llm = service
    return service


_USER_ID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)


def get_owner_id(
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> str:
    """Anonymous owner scope: a client-generated UUID, normalized to lowercase."""
    if not x_user_id or not _USER_ID_RE.match(x_user_id):
        raise HTTPException(400, "Missing or invalid X-User-Id header.")
    return x_user_id.lower()


class RateLimiter:
    """Small in-memory per-IP sliding-window limiter (single instance)."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= now - window_seconds:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _rate_limit(request: Request, scope: str, limit: int, window: int) -> None:
    limiter: RateLimiter = request.app.state.rate_limiter
    if not limiter.check(f"{scope}:{_client_ip(request)}", limit, window):
        raise HTTPException(429, "Too many requests. Please slow down.")


def rate_limit_chat(request: Request) -> None:
    settings: Settings = request.app.state.settings
    _rate_limit(request, "chat", settings.chat_rate_limit,
                settings.chat_rate_window_seconds)


def rate_limit_upload(request: Request) -> None:
    settings: Settings = request.app.state.settings
    _rate_limit(request, "upload", settings.upload_rate_limit,
                settings.upload_rate_window_seconds)
