"""Sentence-aware text chunking (no LangChain dependency)."""

import re

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text or "").strip()


def split_sentences(text: str) -> list[str]:
    text = normalize_text(text)
    if not text:
        return []
    parts = [p.strip() for p in _SENTENCE_RE.split(text) if p.strip()]
    return parts or [text]


def _hard_split(text: str, size: int, overlap: int) -> list[str]:
    """Split an over-long sentence by characters with overlap."""
    pieces, start = [], 0
    step = max(1, size - overlap)
    while start < len(text):
        pieces.append(text[start:start + size].strip())
        if start + size >= len(text):
            break
        start += step
    return [p for p in pieces if p]


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 120) -> list[str]:
    """Pack sentences into ~chunk_size chunks, carrying ~overlap chars forward."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    overlap = max(0, min(overlap, chunk_size // 2))

    units: list[str] = []
    for sentence in split_sentences(text):
        if len(sentence) <= chunk_size:
            units.append(sentence)
        else:
            units.extend(_hard_split(sentence, chunk_size, overlap))

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current} {unit}".strip() if current else unit
        if len(candidate) <= chunk_size:
            current = candidate
            continue
        if current:
            chunks.append(current)
            # Carry the tail of the finished chunk into the next one.
            tail = current[-overlap:] if overlap else ""
            # Start the overlap at a word boundary.
            if " " in tail:
                tail = tail.split(" ", 1)[1]
            current = f"{tail} {unit}".strip() if tail else unit
            if len(current) > chunk_size:  # unit itself is huge; hard-split it
                pieces = _hard_split(current, chunk_size, overlap)
                chunks.extend(pieces[:-1])
                current = pieces[-1] if pieces else ""
        else:
            current = unit
    if current.strip():
        chunks.append(current.strip())
    return chunks


def chunk_pages(
    pages: list[tuple[int, str]], chunk_size: int = 800, overlap: int = 120
) -> list[tuple[int, str]]:
    """Chunk (page_number, text) pairs, preserving the source page per chunk."""
    out: list[tuple[int, str]] = []
    for page, text in pages:
        for piece in chunk_text(text, chunk_size=chunk_size, overlap=overlap):
            out.append((page, piece))
    return out
