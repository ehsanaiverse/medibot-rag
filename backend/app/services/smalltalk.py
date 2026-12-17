"""Rule-based small-talk detection and templated replies.

No LLM and no retrieval: greetings, thanks, goodbyes and "what can you do?"
are answered from templates that mention the user's own documents. A message
only counts as small talk if the WHOLE normalized text matches, so
"hello, what is diabetes?" still goes through retrieval.
"""

import re
from dataclasses import dataclass, field

_GREET = (
    r"(?:hi+|hello+|hey+|heya|hola|yo|sup|howdy|greetings|salam|salaam|namaste|aoa|"
    r"assalam(?:u|o)? ?(?:o )?(?:alaikum|alaykum|alikum)|assalamualaikum|"
    r"good (?:morning|afternoon|evening|day))"
)
_HOWRU = (
    r"(?:how are you(?: doing)?|how r u|hows it going|how is it going|whats up|wassup|"
    r"kya haal hai|kaise ho|how do you do)"
)
_TAIL = r"(?: (?:there|bot|medibot|everyone|all|today))*"
_ABOUT = (
    r"(?:who are you|what are you|what is medibot|whats medibot|what can you do|"
    r"what do you do|how can you help(?: me)?|how do you work|what can i ask(?: you)?|"
    r"help(?: me)?|how does this work|what can medibot do|tell me about yourself|"
    r"introduce yourself)"
)
_THANKS = (
    r"(?:thanks|thank you|thank u|thx|ty|many thanks|shukriya|shukria|jazakallah|"
    r"jazak allah)(?: (?:a lot|so much|very much|medibot|bot|again))*"
)
_BYE = (
    r"(?:bye|bye bye|goodbye|good bye|good night|see you|see ya|cya|take care|"
    r"khuda hafiz|allah hafiz)" + _TAIL
)
_ACK = r"(?:ok|okay|k|kk|cool|great|nice|got it|alright|awesome|perfect|good|fine|sure)"

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("about", re.compile(rf"^(?:{_GREET} )?{_ABOUT}{_TAIL}$")),
    ("greeting", re.compile(rf"^(?:{_GREET}{_TAIL})?(?: ?{_HOWRU}{_TAIL})?$")),
    ("thanks", re.compile(rf"^{_THANKS}$")),
    ("bye", re.compile(rf"^{_BYE}$")),
    ("ack", re.compile(rf"^{_ACK}(?: (?:thanks|thank you))?$")),
]


def _normalize(message: str) -> str:
    text = re.sub(r"[^a-z0-9' ]+", " ", (message or "").lower())
    text = text.replace("'", "")
    return re.sub(r"\s+", " ", text).strip()


def classify_smalltalk(message: str) -> str | None:
    """Return greeting | about | thanks | bye | ack, or None for a real question."""
    text = _normalize(message)
    if not text or len(text) > 60:
        return None
    for kind, pattern in _PATTERNS:
        if pattern.match(text):
            return kind
    return None


@dataclass
class UserDocs:
    ready_titles: list[str] = field(default_factory=list)
    pending_count: int = 0


def _titles(titles: list[str], limit: int = 3) -> str:
    shown = [f'"{t}"' for t in titles[:limit]]
    rest = len(titles) - limit
    if rest > 0:
        shown.append(f"{rest} more")
    if len(shown) > 1:
        return ", ".join(shown[:-1]) + " and " + shown[-1]
    return shown[0] if shown else ""


def next_step(docs: UserDocs) -> str:
    if docs.ready_titles:
        n = len(docs.ready_titles)
        noun = "document" if n == 1 else "documents"
        return (
            f"You have {n} {noun} ready: {_titles(docs.ready_titles)}. "
            "What would you like to know?"
        )
    if docs.pending_count:
        return (
            "Your document is still being indexed. Give it a moment, then ask your question."
        )
    return (
        "To get started, attach a medical PDF with the paperclip in the message box. "
        "Once it's indexed, ask me anything about it."
    )


def smalltalk_reply(kind: str, docs: UserDocs) -> str:
    if kind == "thanks":
        return "You're welcome! " + (
            "Ask another question whenever you like." if docs.ready_titles else next_step(docs)
        )
    if kind == "bye":
        return "Take care! Come back any time you have a question about your documents."
    if kind == "about":
        return (
            "I'm MediBot. I answer medical questions only from the PDFs you upload, and I "
            "cite the page for every claim. I don't diagnose or give dosages, and I never "
            "answer from outside knowledge. " + next_step(docs)
        )
    if kind == "ack":
        return "Sounds good. " + next_step(docs)
    return (
        "Hello! I'm MediBot. I answer questions from your own medical PDFs, with page "
        "citations. " + next_step(docs)
    )


def no_match_reply(docs: UserDocs) -> str:
    if docs.ready_titles:
        return (
            f"I don't have enough information in your documents "
            f"({_titles(docs.ready_titles)}) to answer that. I only answer from what you've "
            "uploaded, so try rephrasing, or ask about a topic those documents cover."
        )
    if docs.pending_count:
        return (
            "I don't have enough information to answer that yet. Your document is still "
            "being indexed, so try again in a moment."
        )
    return (
        "I don't have enough information to answer that because you haven't uploaded any "
        "documents yet. Attach a medical PDF with the paperclip, then ask again."
    )
