"""Grounded RAG orchestration: prompt, citations, medical safety."""

import re
from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.config import Settings
from app.schemas import Citation, HistoryMessage
from app.services.embeddings import Embeddings
from app.services.llm import LLM, LLMError
from app.services.query_rewrite import build_search_query, retry_queries
from app.services.rerank import get_reranker
from app.services.retrieval import RetrievedChunk, owner_docs, search_chunks
from app.services.smalltalk import classify_smalltalk, no_match_reply, smalltalk_reply

DISCLAIMER = (
    "MediBot answers only from the loaded medical documents and is not a "
    "substitute for professional medical advice. Always consult a qualified "
    "healthcare professional for medical decisions."
)

EMERGENCY_ANSWER = (
    "This could be a medical emergency. Please contact your local emergency "
    "number or go to the nearest emergency department right now. Do not wait "
    "for an AI answer."
)

_EMERGENCY_PATTERNS = [
    r"chest pain", r"can'?t breathe", r"difficulty breathing",
    r"shortness of breath", r"severe bleeding", r"unconscious",
    r"fainted", r"seizure", r"suicid", r"kill myself", r"overdose",
    r"face drooping", r"slurred speech", r"heart attack", r"stroke symptoms",
    r"severe allergic", r"anaphylaxis", r"not breathing",
]
_EMERGENCY_RE = re.compile("|".join(_EMERGENCY_PATTERNS), re.IGNORECASE)

SYSTEM_PROMPT = """You are MediBot, a careful medical information assistant.

Rules you must follow:
- Answer ONLY from the numbered context passages below. If the context does not contain the answer, say you don't have enough information in the loaded documents. Never invent facts, doses, or diagnoses.
- Cite every factual claim with the passage number in square brackets, e.g. [1] or [2]. Only use numbers that exist in the context.
- Do not give a definitive diagnosis for the user and do not state a specific dosage for the user to take. You may describe what the documents say in general terms and advise discussing it with a clinician.
- If the user describes emergency symptoms (chest pain, trouble breathing, severe bleeding, unconsciousness, suicidal thoughts, stroke signs), tell them to contact emergency services immediately before anything else.
- Be clear and concise. Use plain language. If the user writes in Roman Urdu or Urdu, you may reply in the same language, but keep citations as [n]."""


def detect_emergency(message: str) -> bool:
    return bool(_EMERGENCY_RE.search(message or ""))


def build_citations(retrieved: list[RetrievedChunk]) -> list[Citation]:
    return [
        Citation(
            index=i + 1,
            document_id=r.document_id,
            title=r.title,
            filename=r.filename,
            page=r.page,
            excerpt=(r.content[:280] + "…") if len(r.content) > 280 else r.content,
            score=round(r.score, 4),
        )
        for i, r in enumerate(retrieved)
    ]


def truncate_history(history: list[HistoryMessage], max_messages: int = 6,
                     max_chars: int = 1000) -> list[dict]:
    recent = history[-max_messages:] if history else []
    return [
        {"role": m.role, "content": m.content.strip()[:max_chars]}
        for m in recent if m.content.strip()
    ]


def build_messages(message: str, history: list[HistoryMessage],
                   retrieved: list[RetrievedChunk]) -> list[dict]:
    context = "\n\n".join(
        f"[{i + 1}] (Source: {r.title}, page {r.page})\n{r.content}"
        for i, r in enumerate(retrieved)
    )
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(truncate_history(history))
    messages.append(
        {
            "role": "user",
            "content": f"Context passages:\n{context}\n\nQuestion: {message.strip()}",
        }
    )
    return messages


def _retrieve(db: Session, embeddings: Embeddings, settings: Settings,
              owner_id: str, message: str,
              history: list[HistoryMessage] | None = None) -> list[RetrievedChunk]:
    history = history or []
    search_query = (
        build_search_query(message, history)
        if settings.query_rewrite_enabled else message
    )

    def run(query: str, candidate_k: int) -> list[RetrievedChunk]:
        return search_chunks(
            db, owner_id, embeddings.embed_query(query), top_k=settings.top_k,
            threshold=settings.similarity_threshold, query_text=query,
            candidate_k=candidate_k, rrf_k=settings.rrf_k,
            keyword_min_similarity=settings.keyword_min_similarity,
            keyword_min_coverage=settings.keyword_min_coverage,
            reranker=(
                get_reranker(settings.rerank_model, settings.fastembed_cache_path)
                if settings.rerank_enabled else None
            ),
            rerank_candidates=settings.rerank_candidates,
        )

    results = run(search_query, settings.retrieval_candidates)
    if not results and settings.query_rewrite_enabled:
        # Corrective retry: broader query forms + wider candidate pool.
        # The no-match gate is unchanged, so an unrelated question still
        # ends at the honest no-match reply after the retries.
        for retry in retry_queries(message, history, search_query):
            results = run(retry, settings.retrieval_candidates * 2)
            if results:
                break
    return results


def answer_question(db: Session, embeddings: Embeddings, llm: LLM,
                    settings: Settings, owner_id: str, message: str,
                    history: list[HistoryMessage]) -> dict:
    emergency = detect_emergency(message)
    if not emergency:
        kind = classify_smalltalk(message)
        if kind:  # small talk: template reply, no retrieval, no LLM
            return {
                "answer": smalltalk_reply(kind, owner_docs(db, owner_id)),
                "citations": [],
                "disclaimer": DISCLAIMER,
                "grounded": False,
                "kind": "smalltalk",
            }
    retrieved = _retrieve(db, embeddings, settings, owner_id, message, history)
    if not retrieved:
        # Honest no-information path: never call the LLM without context.
        return {
            "answer": EMERGENCY_ANSWER if emergency
            else no_match_reply(owner_docs(db, owner_id)),
            "citations": [],
            "disclaimer": DISCLAIMER,
            "grounded": False,
            "kind": "no_match",
        }
    messages = build_messages(message, history, retrieved)
    answer = llm.complete(messages)
    if emergency and "emergency" not in answer.lower():
        answer = EMERGENCY_ANSWER + "\n\n" + answer
    return {
        "answer": answer,
        "citations": build_citations(retrieved),
        "disclaimer": DISCLAIMER,
        "grounded": True,
        "kind": "grounded",
    }


def stream_answer(db: Session, embeddings: Embeddings, llm: LLM,
                  settings: Settings, owner_id: str, message: str,
                  history: list[HistoryMessage]) -> Iterator[dict]:
    """Yield SSE-ready event dicts: citations, token*, done | error."""
    emergency = detect_emergency(message)
    if not emergency:
        kind = classify_smalltalk(message)
        if kind:
            yield {"type": "citations", "citations": [], "grounded": False,
                   "kind": "smalltalk"}
            yield {"type": "token",
                   "content": smalltalk_reply(kind, owner_docs(db, owner_id))}
            yield {"type": "done", "disclaimer": DISCLAIMER}
            return
    try:
        retrieved = _retrieve(db, embeddings, settings, owner_id, message, history)
    except Exception:
        yield {"type": "error", "message": "Search failed. Please retry."}
        return
    citations = build_citations(retrieved)
    yield {
        "type": "citations",
        "citations": [c.model_dump() for c in citations],
        "grounded": bool(retrieved),
        "kind": "grounded" if retrieved else "no_match",
    }
    if not retrieved:
        yield {"type": "token",
               "content": EMERGENCY_ANSWER if emergency
               else no_match_reply(owner_docs(db, owner_id))}
        yield {"type": "done", "disclaimer": DISCLAIMER}
        return
    if emergency:
        yield {"type": "token", "content": EMERGENCY_ANSWER + "\n\n"}
    messages = build_messages(message, history, retrieved)
    try:
        for token in llm.stream(messages):
            yield {"type": "token", "content": token}
    except LLMError as exc:
        yield {"type": "error", "message": str(exc), "status_code": exc.status_code}
        return
    yield {"type": "done", "disclaimer": DISCLAIMER}
