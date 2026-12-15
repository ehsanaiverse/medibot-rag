"""Embedding service behind a small interface.

Production uses fastembed (ONNX all-MiniLM-L6-v2, no PyTorch) so the backend
fits Render's 512 MB free instance. fastembed is imported lazily, on first
use, so importing the app (and running tests with a fake) never downloads or
loads the model.
"""

import threading
from typing import Protocol


class Embeddings(Protocol):
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        ...

    def embed_query(self, text: str) -> list[float]:
        ...


class FastEmbedEmbeddings:
    def __init__(self, model_name: str, cache_path: str | None = None,
                 batch_size: int = 16):
        self._model_name = model_name
        self._cache_path = cache_path
        self._batch_size = batch_size
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from fastembed import TextEmbedding  # lazy: heavy import

                    kwargs: dict = {"model_name": self._model_name, "threads": 1}
                    if self._cache_path:
                        kwargs["cache_dir"] = self._cache_path
                    self._model = TextEmbedding(**kwargs)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        return [
            [float(x) for x in vector]
            for vector in model.embed(texts, batch_size=self._batch_size)
        ]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]
