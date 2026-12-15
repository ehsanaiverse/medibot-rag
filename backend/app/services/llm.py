"""LLM service behind a small interface (Groq in production)."""

from collections.abc import Iterator
from typing import Protocol


class LLMError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class LLM(Protocol):
    def complete(self, messages: list[dict]) -> str:
        ...

    def stream(self, messages: list[dict]) -> Iterator[str]:
        ...


class GroqLLM:
    def __init__(self, api_key: str | None, model: str,
                 temperature: float = 0.2, max_tokens: int = 700):
        self._api_key = api_key
        self._model = model
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._client = None

    def _get_client(self):
        if not self._api_key:
            raise LLMError("GROQ_API_KEY is not configured on the server.", 503)
        if self._client is None:
            from groq import Groq  # lazy import

            self._client = Groq(api_key=self._api_key, timeout=60.0, max_retries=1)
        return self._client

    @staticmethod
    def _wrap(exc: Exception) -> LLMError:
        status = getattr(exc, "status_code", None)
        if status == 429 or "rate limit" in str(exc).lower():
            return LLMError(
                "The AI service is rate-limited right now. Please try again in a minute.",
                429,
            )
        if status in (401, 403):
            return LLMError("The AI service rejected the server credentials.", 503)
        return LLMError("The AI service could not generate an answer. Please retry.", 502)

    def complete(self, messages: list[dict]) -> str:
        client = self._get_client()
        try:
            response = client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
            )
        except Exception as exc:  # groq SDK raises its own hierarchy
            raise self._wrap(exc) from exc
        return (response.choices[0].message.content or "").strip()

    def stream(self, messages: list[dict]) -> Iterator[str]:
        client = self._get_client()
        try:
            stream = client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
                stream=True,
            )
            for part in stream:
                delta = part.choices[0].delta.content if part.choices else None
                if delta:
                    yield delta
        except LLMError:
            raise
        except Exception as exc:
            raise self._wrap(exc) from exc
