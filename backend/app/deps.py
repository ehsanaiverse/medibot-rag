"""FastAPI dependencies: settings, DB session, services, owner id, rate limits."""

import logging
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator

from fastapi import Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_session_factory
from app.services.embeddings import Embeddings, FastEmbedEmbeddings
from app.services.llm import GroqLLM, LLM

logger = logging.getLogger("medibot.deps")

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
    """Small in-memory sliding-window limiter (single instance)."""

    SWEEP_INTERVAL_SECONDS = 60.0

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._windows: dict[str, int] = {}
        self._lock = threading.Lock()
        self._last_sweep = clock()
        self._first_request_seen = False

    def check(self, key: str, limit: int, window_seconds: int) -> bool:
        now = self._clock()
        with self._lock:
            self._sweep(now)
            bucket = self._hits.setdefault(key, deque())
            self._windows[key] = window_seconds
            while bucket and bucket[0] <= now - window_seconds:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def _sweep(self, now: float) -> None:
        """Drop buckets with no hits left in their window (caller holds the lock)."""
        if now - self._last_sweep < self.SWEEP_INTERVAL_SECONDS:
            return
        self._last_sweep = now
        for key in list(self._hits):
            bucket = self._hits[key]
            window = self._windows.get(key, 0)
            while bucket and bucket[0] <= now - window:
                bucket.popleft()
            if not bucket:
                del self._hits[key]
                self._windows.pop(key, None)

    def first_request(self) -> bool:
        """True exactly once: for the very first request this process sees."""
        with self._lock:
            if self._first_request_seen:
                return False
            self._first_request_seen = True
            return True


def _client_ip(request: Request, trusted_proxy_hops: int = 0) -> str:
    """Client IP, safe against a spoofed X-Forwarded-For.

    Every trusted proxy appends the address it received the request from, so
    anything left of the trusted entries is client-controlled. With N trusted
    hops the real client is the Nth entry from the right. N=0, or a header
    with fewer than N usable entries, falls back to the socket address.
    """
    socket_ip = request.client.host if request.client else "unknown"
    if trusted_proxy_hops <= 0:
        return socket_ip
    parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",")]
    parts = [p for p in parts if p]
    if len(parts) < trusted_proxy_hops:
        return socket_ip
    return parts[-trusted_proxy_hops]


def _log_first_forwarded_for(request: Request, settings: Settings) -> None:
    """Log the raw X-Forwarded-For once, to confirm TRUSTED_PROXY_HOPS on Render."""
    if request.app.state.rate_limiter.first_request():
        logger.info(
            "First request: X-Forwarded-For=%r socket_ip=%s trusted_proxy_hops=%d",
            request.headers.get("x-forwarded-for"),
            request.client.host if request.client else "unknown",
            settings.trusted_proxy_hops,
        )


def _rate_limit(request: Request, key: str, limit: int, window: int) -> None:
    limiter: RateLimiter = request.app.state.rate_limiter
    if not limiter.check(key, limit, window):
        raise HTTPException(429, "Too many requests. Please slow down.")


def rate_limit_chat(request: Request) -> None:
    settings: Settings = request.app.state.settings
    _log_first_forwarded_for(request, settings)
    ip = _client_ip(request, settings.trusted_proxy_hops)
    _rate_limit(request, f"chat:ip:{ip}", settings.chat_rate_limit,
                settings.chat_rate_window_seconds)
    # Only well-formed ids get a bucket, so junk values can't grow the dict
    # (get_owner_id answers 400 for the rest).
    user_id = request.headers.get("x-user-id", "")
    if _USER_ID_RE.match(user_id):
        _rate_limit(request, f"chat:user:{user_id.lower()}",
                    settings.chat_rate_limit, settings.chat_rate_window_seconds)


def rate_limit_upload(request: Request) -> None:
    settings: Settings = request.app.state.settings
    ip = _client_ip(request, settings.trusted_proxy_hops)
    _rate_limit(request, f"upload:ip:{ip}", settings.upload_rate_limit,
                settings.upload_rate_window_seconds)
