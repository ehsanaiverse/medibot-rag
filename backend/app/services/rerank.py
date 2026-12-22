"""Cross-encoder reranking (Phase 2), behind a feature flag.

Hybrid search + RRF ranks by list position only; it never reads the
question and a chunk together. A cross-encoder does exactly that: it
scores each (question, chunk) pair for real relevance, so a correct
chunk sitting at rank 6-20 can move into the top 5 the LLM sees.

The model is fastembed's ONNX ms-marco-MiniLM-L-6-v2 (~80 MB on disk,
no PyTorch), loaded lazily on first use like the embedding model, so
importing the app or running tests never downloads anything. RERANK_ENABLED=false
is the kill switch if Render RAM ever gets tight. If the
model fails to load or score, retrieval falls back to the RRF order
(see search_chunks) instead of failing the chat.
"""

import threading
from typing import Protocol


class Reranker(Protocol):
    def rerank(self, query: str, texts: list[str]) -> list[float]:
        """One relevance score per text, higher is more relevant."""
        ...


class FastEmbedReranker:
    def __init__(self, model_name: str, cache_path: str | None = None):
        self._model_name = model_name
        self._cache_path = cache_path
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    # lazy: heavy import + model download on first use
                    from fastembed.rerank.cross_encoder import TextCrossEncoder

                    kwargs: dict = {"model_name": self._model_name, "threads": 1}
                    if self._cache_path:
                        kwargs["cache_dir"] = self._cache_path
                    self._model = TextCrossEncoder(**kwargs)
        return self._model

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        model = self._load()
        # batch_size=4 measured 2026-12-22: peak RSS with both models
        # 329 MB (vs 415-508 MB at the default batch of 64) and faster
        # (0.6s vs 1.1s for 20 pairs, 1 thread). Render Free is 512 MB.
        return [float(score) for score in model.rerank(query, texts, batch_size=4)]


_cached: FastEmbedReranker | None = None
_cached_key: tuple[str, str | None] | None = None
_cache_lock = threading.Lock()


def get_reranker(model_name: str, cache_path: str | None = None) -> FastEmbedReranker:
    """Process-wide reranker instance (the model must load only once)."""
    global _cached, _cached_key
    key = (model_name, cache_path)
    if _cached is None or _cached_key != key:
        with _cache_lock:
            if _cached is None or _cached_key != key:
                _cached = FastEmbedReranker(model_name, cache_path)
                _cached_key = key
    return _cached
