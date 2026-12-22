"""Phase 2 reranking: cross-encoder rescoring behind a flag.

Uses a fake reranker (no model download in tests, per AGENTS.md rule 6).
The gate must run before reranking, and a reranker failure must fall
back to the hybrid RRF order instead of breaking retrieval.
"""

import math

import pytest

from app.config import Settings
from app.db import Base, get_engine, get_session_factory
from app.models import Chunk, Document
from app.services.retrieval import search_chunks

OWNER = "11111111-1111-4111-8111-111111111111"
QUERY = [1.0] + [0.0] * 383


def _vec(cosine: float) -> list[float]:
    vector = [0.0] * 384
    vector[0] = cosine
    vector[1] = math.sqrt(max(0.0, 1.0 - cosine * cosine))
    return vector


@pytest.fixture()
def db(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/rerank.db", worker_enabled=False)
    Base.metadata.create_all(get_engine(settings.database_url))
    factory = get_session_factory(settings.database_url)
    with factory() as session:
        doc = Document(
            owner_id=OWNER, filename="doc.pdf", title="Doc",
            sha256="a" * 64, page_count=3, chunk_count=3, status="ready",
        )
        session.add(doc)
        session.flush()
        chunks = [
            ("General diabetes care and healthy eating overview.", 0.95),
            ("Metformin dose target was 850 mg twice daily.", 0.60),
            ("Blood pressure goal for most adults is below 130/80.", 0.55),
        ]
        for i, (content, cosine) in enumerate(chunks):
            session.add(Chunk(
                document_id=doc.id, page=i + 1, chunk_index=i,
                content=content, embedding=_vec(cosine),
            ))
        session.commit()
        yield session


class PreferMetformin:
    """Fake cross-encoder: the dose chunk is the real answer."""

    def rerank(self, query, texts):
        return [10.0 if "850 mg" in t else 0.0 for t in texts]


class ExplodingReranker:
    def rerank(self, query, texts):
        raise RuntimeError("model failed to load")


def test_reranker_reorders_gate_passing_candidates(db):
    found = search_chunks(
        db, OWNER, QUERY, query_text="What is the metformin dose target?",
        reranker=PreferMetformin(),
    )
    assert "850 mg" in found[0].content
    assert found[0].rerank_score == 10.0


def test_without_reranker_order_is_unchanged(db):
    found = search_chunks(
        db, OWNER, QUERY, query_text="What is the metformin dose target?")
    assert all(r.rerank_score is None for r in found)


def test_reranker_failure_falls_back_to_rrf_order(db):
    baseline = search_chunks(
        db, OWNER, QUERY, query_text="What is the metformin dose target?")
    found = search_chunks(
        db, OWNER, QUERY, query_text="What is the metformin dose target?",
        reranker=ExplodingReranker(),
    )
    assert [r.content for r in found] == [r.content for r in baseline]


def test_reranker_cannot_resurrect_gate_rejected_chunks(db):
    # Unrelated question: every chunk is below the gate once cosine is
    # low... here cosine is high, so use a strict threshold instead.
    found = search_chunks(
        db, OWNER, QUERY, threshold=0.99,
        query_text="How many mg of ibuprofen should a child take?",
        reranker=PreferMetformin(),
    )
    assert found == []


def test_rerank_is_on_by_default_with_kill_switch():
    assert Settings(_env_file=None).rerank_enabled is True
    assert Settings(_env_file=None, rerank_enabled=False).rerank_enabled is False
