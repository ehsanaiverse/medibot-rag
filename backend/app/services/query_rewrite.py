"""Phase 4: follow-up query rewriting + corrective retry (deterministic).

Search used to see only the latest message, so "aur is ki dose?" had no
idea what "is" referred to. When a message looks like a follow-up
(pronouns, a leading and/aur/but, or almost no content terms) and there
is conversation history, the SEARCH query becomes previous user
question + current message. The answer prompt still gets the original
message and history unchanged.

Deliberately no LLM rewrite call: it would cost a Groq request and
latency on every follow-up, and MediBot's rule is no LLM call without
retrieved context. Deterministic expansion captures the missing topic
terms, which is what hybrid search + reranking actually need.

Corrective retry: if retrieval returns nothing, rag._retrieve retries
once or twice with broader forms (history-expanded query, content
terms only, wider candidate pool) before giving the honest no-match
reply. The no-match gate itself is never lowered, and there is no
web-search fallback: answers stay grounded in the user's documents.
"""

import re

from app.schemas import HistoryMessage
from app.services.retrieval import query_terms

_FOLLOW_UP_TOKENS = frozenset(
    # English pronouns / demonstratives
    "it this that these those they them he she his her its their "
    # Roman Urdu pronouns / demonstratives. Bare "is"/"in"/"us" excluded:
    # ordinary English words ("What is the... in the plan?", "tell us").
    "iss uss yeh ye woh wo un inka iska uska inki iski uski "
    "isay usay inhen unhen".split()
)
_LEADING_CONNECTORS = ("and ", "aur ", "but ", "lekin ", "toh ", "phir ")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def is_follow_up(message: str) -> bool:
    text = (message or "").strip().lower()
    if not text:
        return False
    if text.startswith(_LEADING_CONNECTORS):
        return True
    if re.search(r"\b(is|us) (ki|ka|ko|kay|ke)\b", text):
        return True  # Roman Urdu "is ki dose", "us ko kab"
    tokens = _TOKEN_RE.findall(text)
    if any(token in _FOLLOW_UP_TOKENS for token in tokens):
        return True
    # Almost no searchable content of its own ("dose?", "kab lena hai?")
    return len(query_terms(message)) <= 2


def last_user_message(history: list[HistoryMessage]) -> str:
    for item in reversed(history or []):
        if item.role == "user" and item.content.strip():
            return item.content.strip()
    return ""


def build_search_query(message: str, history: list[HistoryMessage]) -> str:
    """Query used for retrieval only; the original message is answered."""
    previous = last_user_message(history)
    if previous and is_follow_up(message):
        return f"{previous} {message.strip()}"[:600]
    return message


def retry_queries(message: str, history: list[HistoryMessage],
                  already_tried: str) -> list[str]:
    """Broader search forms for the corrective retry, best first."""
    candidates: list[str] = []
    expanded = build_search_query(message, history)
    if expanded != already_tried:
        candidates.append(expanded)
    previous = last_user_message(history)
    if previous and previous != already_tried:
        candidates.append(f"{previous} {' '.join(query_terms(message))}"[:600])
    terms_only = " ".join(query_terms(expanded))
    if terms_only and terms_only != already_tried:
        candidates.append(terms_only)
    seen: set[str] = set()
    return [q for q in candidates if not (q in seen or seen.add(q))]
