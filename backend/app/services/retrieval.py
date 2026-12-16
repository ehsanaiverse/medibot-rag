"""Vector retrieval: pgvector cosine search in production.

On SQLite (tests / local boot) the same contract is served by in-Python
cosine similarity over the owner's ready documents' chunks.
"""

import math
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chunk, Document


@dataclass
class RetrievedChunk:
    document_id: str
    title: str
    filename: str
    page: int
    content: str
    score: float


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def search_chunks(
    db: Session,
    owner_id: str,
    query_embedding: list[float],
    top_k: int = 5,
    threshold: float = 0.35,
) -> list[RetrievedChunk]:
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        distance = Chunk.embedding.cosine_distance(query_embedding)
        stmt = (
            select(Chunk, Document, (1 - distance).label("score"))
            .join(Document, Document.id == Chunk.document_id)
            .where(Document.status == "ready", Document.owner_id == owner_id)
            .order_by(distance)
            .limit(top_k)
        )
        rows = db.execute(stmt).all()
        results = [
            RetrievedChunk(
                document_id=doc.id,
                title=doc.title,
                filename=doc.filename,
                page=chunk.page,
                content=chunk.content,
                score=float(score),
            )
            for chunk, doc, score in rows
        ]
    else:
        stmt = (
            select(Chunk, Document)
            .join(Document, Document.id == Chunk.document_id)
            .where(Document.status == "ready", Document.owner_id == owner_id)
        )
        results = [
            RetrievedChunk(
                document_id=doc.id,
                title=doc.title,
                filename=doc.filename,
                page=chunk.page,
                content=chunk.content,
                score=_cosine(query_embedding, list(chunk.embedding or [])),
            )
            for chunk, doc in db.execute(stmt).all()
        ]
        results.sort(key=lambda r: r.score, reverse=True)
        results = results[:top_k]
    return [r for r in results if r.score >= threshold]
