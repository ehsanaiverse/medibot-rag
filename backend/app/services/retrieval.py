"""Hybrid retrieval: vector (meaning) + keyword (exact terms), fused by RRF.

Phase 1 of the modern-RAG plan. Vector search alone is fuzzy on exact
medical terms, drug names and numbers ("metformin 850 mg", "vitamin B12");
keyword search alone misses paraphrases. Both run over the owner's ready
documents, each returns a candidate pool, and Reciprocal Rank Fusion
(1 / (k + rank) summed over both lists) merges them without needing the
two score scales to agree.

Production (Postgres): pgvector cosine + full-text search
(to_tsvector/ts_rank_cd, GIN expression index from migration 0004).
SQLite (tests / local boot): in-Python cosine + BM25 over the same chunks,
same contract and same fusion/gate logic.

Optional Phase 2 reranking: when a reranker is passed, the gate-passing
candidates (up to rerank_candidates, RRF order) are rescored by a
cross-encoder reading question + chunk together, and the best top_k win.
The gate runs first, so reranking can never resurrect a chunk the gate
rejected, and any reranker failure falls back to the RRF order.

No-match gate: a fused candidate reaches the LLM only if its cosine score
passes the similarity threshold (the pre-hybrid rule), or it has strong
keyword evidence (most query terms literally present) with at least a
floor cosine score. Keyword matches on one common word ("mg") therefore
cannot turn an unrelated question into a grounded answer.
"""

import logging
import math
import re
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session

from app.models import Chunk, Document
from app.services.rerank import Reranker
from app.services.smalltalk import UserDocs

logger = logging.getLogger(__name__)

# Words that carry no retrieval signal. Kept small and English-only; the
# documents MediBot indexes are English medical PDFs.
_STOPWORDS = frozenset(
    "a an the and or of to in on for with without is are was were be been "
    "what which who whom whose when where why how should would could can "
    "do does did i you he she it we they my your his her its our their "
    "me him us them this that these those there here as at by from into "
    "about than then so such if but not no yes get got take taken many "
    "much per".split()
)

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
_NUMBER_COMMA_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")


def _stem(token: str) -> str:
    """Very light suffix stripping so servings/serving, goals/goal match.

    Only used for the Python keyword path and the coverage gate; Postgres
    full-text search stems with its own english dictionary.
    """
    # Iterate: servings -> serving -> serv; vegetables -> vegetabl and
    # vegetable -> vegetabl must land on the same stem.
    for _ in range(3):
        if len(token) > 4 and token.endswith("ies"):
            token = token[:-3] + "i"
        elif len(token) > 5 and token.endswith("ing"):
            token = token[:-3]
        elif len(token) > 4 and token.endswith("ed"):
            token = token[:-2]
        elif len(token) > 3 and token.endswith("es"):
            token = token[:-2]
        elif len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        elif len(token) > 4 and token.endswith("e"):
            token = token[:-1]
        elif len(token) > 3 and token.endswith("y"):
            token = token[:-1] + "i"
        else:
            break
    return token


def query_terms(query_text: str) -> list[str]:
    """Content terms of a question: lowercased, stopwords dropped, deduped.

    Numbers keep their value ("2,300" -> "2300", "140/90" -> "140", "90")
    so exact doses and thresholds stay searchable.
    """
    text = _NUMBER_COMMA_RE.sub(lambda m: m.group(0).replace(",", ""), (query_text or "").lower())
    terms: list[str] = []
    for token in _TOKEN_RE.findall(text):
        if token in _STOPWORDS or len(token) == 1 and token.isalpha():
            continue
        if token not in terms:
            terms.append(token)
    return terms


def _content_stems(content: str) -> set[str]:
    text = _NUMBER_COMMA_RE.sub(lambda m: m.group(0).replace(",", ""), (content or "").lower())
    return {_stem(t) for t in _TOKEN_RE.findall(text)}


def term_coverage(terms: list[str], content: str) -> tuple[int, float]:
    """(matched distinct terms, matched / total) for a chunk's text."""
    if not terms:
        return 0, 0.0
    stems = _content_stems(content)
    matched = sum(1 for t in terms if _stem(t) in stems)
    return matched, matched / len(terms)


@dataclass
class RetrievedChunk:
    document_id: str
    title: str
    filename: str
    page: int
    content: str
    score: float  # cosine similarity (kept as the citation score)
    chunk_id: str = ""
    keyword_score: float = 0.0
    fused_score: float = 0.0
    rerank_score: float | None = None
    context_header: str = ""

    @property
    def search_text(self) -> str:
        """Header + content: what search/reranking read (not citations)."""
        return f"{self.context_header}\n{self.content}" if self.context_header else self.content
    _ranks: list[int] = field(default_factory=list, repr=False)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def owner_docs(db: Session, owner_id: str) -> UserDocs:
    """Titles of the owner's ready documents and how many are still indexing."""
    rows = db.execute(
        select(Document.title, Document.status)
        .where(Document.owner_id == owner_id)
        .order_by(Document.created_at.desc())
    ).all()
    return UserDocs(
        ready_titles=[t for t, s in rows if s == "ready"],
        pending_count=sum(1 for _t, s in rows if s in ("pending", "processing")),
    )


def _to_chunk(chunk: Chunk, doc: Document, score: float,
              keyword_score: float = 0.0) -> RetrievedChunk:
    return RetrievedChunk(
        document_id=doc.id,
        title=doc.title,
        filename=doc.filename,
        page=chunk.page,
        content=chunk.content,
        score=float(score),
        chunk_id=chunk.id,
        keyword_score=float(keyword_score),
        context_header=chunk.context_header or "",
    )


def _postgres_candidates(
    db: Session, owner_id: str, query_embedding: list[float],
    terms: list[str], candidate_k: int,
) -> tuple[list[RetrievedChunk], list[RetrievedChunk]]:
    distance = Chunk.embedding.cosine_distance(query_embedding)
    base = (
        select(Chunk, Document, (1 - distance).label("score"))
        .join(Document, Document.id == Chunk.document_id)
        .where(Document.status == "ready", Document.owner_id == owner_id)
    )
    vector_rows = db.execute(base.order_by(distance).limit(candidate_k)).all()
    vector = [_to_chunk(c, d, s) for c, d, s in vector_rows]

    keyword: list[RetrievedChunk] = []
    if terms:
        # Literal regconfig (not a bind parameter) so the expression
        # matches the GIN index from migration 0004 and Postgres uses it.
        english = literal_column("'english'::regconfig")
        # Header + content, matching the GIN index from migration 0005.
        searchable = func.coalesce(Chunk.context_header, "").op("||")(
            literal_column("' '")
        ).op("||")(Chunk.content)
        tsv = func.to_tsvector(english, searchable)
        # Terms are sanitised [a-z0-9.] tokens; quoting keeps tsquery
        # operators out. OR semantics: rank decides, not all-terms-present.
        tsquery = func.to_tsquery(
            english, " | ".join(f"'{t}'" for t in terms)
        )
        rank = func.ts_rank_cd(tsv, tsquery, 32)  # normalised to (0, 1)
        stmt = (
            select(Chunk, Document, (1 - distance).label("score"), rank.label("kw"))
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Document.status == "ready",
                Document.owner_id == owner_id,
                tsv.op("@@")(tsquery),
            )
            .order_by(rank.desc())
            .limit(candidate_k)
        )
        keyword = [_to_chunk(c, d, s, kw) for c, d, s, kw in db.execute(stmt).all()]
    return vector, keyword


def _sqlite_candidates(
    db: Session, owner_id: str, query_embedding: list[float],
    terms: list[str], candidate_k: int,
) -> tuple[list[RetrievedChunk], list[RetrievedChunk]]:
    stmt = (
        select(Chunk, Document)
        .join(Document, Document.id == Chunk.document_id)
        .where(Document.status == "ready", Document.owner_id == owner_id)
    )
    rows = db.execute(stmt).all()
    scored = [
        _to_chunk(c, d, _cosine(query_embedding, list(c.embedding or [])))
        for c, d in rows
    ]
    vector = sorted(scored, key=lambda r: r.score, reverse=True)[:candidate_k]

    keyword: list[RetrievedChunk] = []
    if terms and scored:
        # BM25 over the owner's chunks (SQLite path is tests/local only;
        # production keyword search runs in Postgres).
        doc_tokens = [
            [_stem(t) for t in _TOKEN_RE.findall(
                _NUMBER_COMMA_RE.sub(lambda m: m.group(0).replace(",", ""), r.search_text.lower())
            )]
            for r in scored
        ]
        n_docs = len(doc_tokens)
        avg_len = sum(len(t) for t in doc_tokens) / n_docs if n_docs else 0.0
        doc_freq: Counter[str] = Counter()
        for tokens in doc_tokens:
            doc_freq.update(set(tokens))
        query_stems = [_stem(t) for t in terms]
        k1, b = 1.5, 0.75
        bm25: list[tuple[float, RetrievedChunk]] = []
        for result, tokens in zip(scored, doc_tokens):
            if not tokens:
                continue
            counts = Counter(tokens)
            score = 0.0
            for stem in query_stems:
                freq = counts.get(stem, 0)
                if not freq:
                    continue
                df = doc_freq[stem]
                idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
                denom = freq + k1 * (1 - b + b * len(tokens) / avg_len) if avg_len else freq + k1
                score += idf * freq * (k1 + 1) / denom
            if score > 0:
                bm25.append((score, result))
        bm25.sort(key=lambda pair: pair[0], reverse=True)
        for score, result in bm25[:candidate_k]:
            keyword.append(RetrievedChunk(
                document_id=result.document_id, title=result.title,
                filename=result.filename, page=result.page,
                content=result.content, score=result.score,
                chunk_id=result.chunk_id, keyword_score=score,
                context_header=result.context_header,
            ))
    return vector, keyword


def search_chunks(
    db: Session,
    owner_id: str,
    query_embedding: list[float],
    top_k: int = 5,
    threshold: float = 0.35,
    query_text: str = "",
    candidate_k: int = 20,
    rrf_k: int = 60,
    keyword_min_similarity: float = 0.25,
    keyword_min_coverage: float = 0.5,
    reranker: Reranker | None = None,
    rerank_candidates: int = 20,
) -> list[RetrievedChunk]:
    """Hybrid search: fuse vector + keyword candidates, gate, return top_k.

    Without query_text this is exactly the old vector-only behaviour.
    """
    terms = query_terms(query_text)
    candidate_k = max(candidate_k, top_k)
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        vector, keyword = _postgres_candidates(
            db, owner_id, query_embedding, terms, candidate_k)
    else:
        vector, keyword = _sqlite_candidates(
            db, owner_id, query_embedding, terms, candidate_k)

    fused: dict[str, RetrievedChunk] = {}
    for ranked in (vector, keyword):
        for rank, result in enumerate(ranked, start=1):
            key = result.chunk_id or f"{result.document_id}:{result.page}:{result.content[:64]}"
            existing = fused.get(key)
            if existing is None:
                fused[key] = result
                existing = result
            else:
                existing.keyword_score = max(existing.keyword_score, result.keyword_score)
            existing._ranks.append(rank)
    for result in fused.values():
        result.fused_score = sum(1.0 / (rrf_k + rank) for rank in result._ranks)

    def passes(result: RetrievedChunk) -> bool:
        if result.score >= threshold:
            return True
        if not terms or result.keyword_score <= 0:
            return False
        if result.score < keyword_min_similarity:
            return False
        matched, coverage = term_coverage(terms, result.search_text)
        return matched >= min(2, len(terms)) and coverage >= keyword_min_coverage

    results = [r for r in fused.values() if passes(r)]
    results.sort(key=lambda r: (r.fused_score, r.score), reverse=True)
    if reranker is not None and query_text and len(results) > 1:
        pool = results[: max(rerank_candidates, top_k)]
        try:
            scores = reranker.rerank(query_text, [r.search_text for r in pool])
            if len(scores) != len(pool):
                raise ValueError("reranker returned wrong number of scores")
            for result, score in zip(pool, scores):
                result.rerank_score = float(score)
            pool.sort(
                key=lambda r: (r.rerank_score, r.fused_score, r.score),
                reverse=True,
            )
            return pool[:top_k]
        except Exception:
            # Reranking is an enhancement, never a chat outage: keep the
            # hybrid RRF order if the model cannot load or score.
            logger.warning("reranker failed, using RRF order", exc_info=True)
    return results[:top_k]
