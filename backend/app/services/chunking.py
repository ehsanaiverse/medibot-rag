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


# --- Phase 3: deterministic contextual headers ---------------------------
# A chunk often loses its context ("850 mg twice daily" - of what? a table
# row of numbers with no column names). Each chunk therefore carries a
# short header - document title, page, the section heading active on that
# page, and short label lines near the top of the page (table column
# headers) - used only for embedding/keyword search/reranking. The stored
# chunk text and citations stay exactly as extracted. No LLM involved.

_SMALL_WORDS = frozenset("a an the and or of to in on for with".split())
_RUNNING_HEAD_RE = re.compile(r"^\d{1,4}\s*[A-Z]")
_LIST_ITEM_RE = re.compile(r"^([•\-*]|\d+[.)])\s")


def _is_heading_line(line: str) -> bool:
    if not (8 <= len(line) <= 90):
        return False
    words = line.split()
    if not (2 <= len(words) <= 12):
        return False
    if line.endswith((".", ",", ";")) or _LIST_ITEM_RE.match(line):
        return False
    alpha = sum(c.isalpha() for c in line)
    if alpha < 0.6 * len(line):
        return False
    titled = sum(
        1 for w in words
        if w[:1].isupper() or w.lower().strip(":*§†") in _SMALL_WORDS
    )
    return titled >= 0.6 * len(words)


def _is_label_line(line: str) -> bool:
    """Short table-column style label, e.g. 'Vegetables', 'Grains*'."""
    if not (3 <= len(line) <= 40) or _LIST_ITEM_RE.match(line):
        return False
    if line.endswith((".", ",", ";", ":")):
        return False
    words = line.split()
    if len(words) > 5:
        return False
    alpha = sum(c.isalpha() for c in line)
    return alpha >= 0.7 * len(line) and line[:1].isupper()


def page_context(
    title: str, page: int, text: str, carried_heading: str = ""
) -> tuple[str, str]:
    """(context header for this page's chunks, heading to carry forward)."""
    lines = [normalize_text(line) for line in (text or "").splitlines()]
    lines = [line for line in lines if line and not _RUNNING_HEAD_RE.match(line)
             and not line.isdigit()]
    heading = next((line for line in lines if _is_heading_line(line)), "")
    labels: list[str] = []
    for line in lines[:20]:
        if line == heading or not _is_label_line(line):
            continue
        if line not in labels:
            labels.append(line)
        if len(labels) >= 8:
            break
    active = heading or carried_heading
    parts = [title.strip(), f"page {page}"]
    if active:
        parts.append(active)
    if labels:
        parts.append(", ".join(labels))
    return " | ".join(p for p in parts if p)[:320], active


def chunk_pages_with_context(
    pages: list[tuple[int, str]], title: str,
    chunk_size: int = 800, overlap: int = 120,
) -> list[tuple[int, str, str]]:
    """Chunk pages, attaching each page's contextual header to its chunks."""
    out: list[tuple[int, str, str]] = []
    carried = ""
    for page, text in pages:
        header, carried = page_context(title, page, text, carried)
        for piece in chunk_text(text, chunk_size=chunk_size, overlap=overlap):
            out.append((page, piece, header))
    return out
