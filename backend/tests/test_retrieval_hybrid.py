"""Hybrid retrieval: vector + keyword fused by RRF, with the no-match gate.

SQLite path (in-Python cosine + BM25); the Postgres path shares the same
fusion and gate code in search_chunks.
"""

import math

import pytest

from app.config import Settings
from app.db import Base, get_engine, get_session_factory
from app.models import Chunk, Document
from app.services.retrieval import query_terms, search_chunks, term_coverage

OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
QUERY = [1.0] + [0.0] * 383


def _vec(cosine: float) -> list[float]:
    """Unit vector whose cosine similarity to QUERY is exactly `cosine`."""
    vector = [0.0] * 384
    vector[0] = cosine
    vector[1] = math.sqrt(max(0.0, 1.0 - cosine * cosine))
    return vector


@pytest.fixture()
def db(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/hybrid.db", worker_enabled=False)
    Base.metadata.create_all(get_engine(settings.database_url))
    factory = get_session_factory(settings.database_url)
    counter = {"n": 0}

    def seed(owner_id: str, chunks: list[tuple[str, float]]) -> str:
        counter["n"] += 1
        with factory() as session:
            doc = Document(
                owner_id=owner_id, filename=f"doc{counter['n']}.pdf",
                title=f"Doc {counter['n']}", sha256=str(counter["n"]) * 64,
                page_count=1, chunk_count=len(chunks), status="ready",
            )
            session.add(doc)
            session.flush()
            for i, (content, cosine) in enumerate(chunks):
                session.add(Chunk(
                    document_id=doc.id, page=i + 1, chunk_index=i,
                    content=content, embedding=_vec(cosine),
                ))
            session.commit()
            return doc.id

    with factory() as session:
        yield session, seed


def test_query_terms_drop_stopwords_and_keep_numbers():
    assert query_terms("What is the metformin dose, 850 mg?") == [
        "metformin", "dose", "850", "mg"]
    assert query_terms("blood pressure goal of 140/90 at 2,300 mg") == [
        "blood", "pressure", "goal", "140", "90", "2300", "mg"]
    assert query_terms("vitamin B12 and A1C") == ["vitamin", "b12", "a1c"]
    assert query_terms("") == []


def test_term_coverage_matches_stems_and_numbers():
    matched, coverage = term_coverage(
        ["servings", "vegetables", "2000"],
        "Vegetable servings on the 2,000 calorie plan",
    )
    assert matched == 3 and coverage == 1.0


def test_exact_term_chunk_below_vector_threshold_is_rescued(db):
    session, seed = db
    seed(OWNER, [
        ("General diabetes care and healthy eating overview.", 0.90),
        ("The metformin dose target in the Diabetes Prevention Program "
         "was 850 mg twice daily.", 0.30),  # below the 0.35 threshold
    ])
    found = search_chunks(
        session, OWNER, QUERY,
        query_text="What metformin dose was the target in the "
                   "Diabetes Prevention Program?",
    )
    contents = [r.content for r in found]
    assert any("850 mg" in c for c in contents)
    rescued = next(r for r in found if "850 mg" in r.content)
    assert rescued.score < 0.35 and rescued.keyword_score > 0


def test_keyword_match_on_common_word_does_not_pass_gate(db):
    session, seed = db
    seed(OWNER, [("Sodium intake should stay below 2300 mg daily.", 0.30)])
    found = search_chunks(
        session, OWNER, QUERY,
        query_text="How many mg of ibuprofen should a child take?",
    )
    assert found == []


def test_keyword_side_is_owner_scoped(db):
    session, seed = db
    seed(OWNER, [("General diabetes care overview.", 0.90)])
    seed(OTHER, [("The metformin dose target was 850 mg twice daily.", 0.99)])
    found = search_chunks(
        session, OWNER, QUERY,
        query_text="What was the metformin dose target?",
    )
    assert found and all("850 mg" not in r.content for r in found)


def test_without_query_text_behaviour_is_vector_only(db):
    session, seed = db
    seed(OWNER, [
        ("The metformin dose target was 850 mg twice daily.", 0.30),
        ("General diabetes care overview.", 0.90),
    ])
    found = search_chunks(session, OWNER, QUERY)
    assert [r.content for r in found] == ["General diabetes care overview."]


def test_fusion_ranks_chunk_found_by_both_retrievers_first(db):
    session, seed = db
    seed(OWNER, [
        # Vector rank 1, no keyword match.
        ("Unrelated nutrition text about grains and fiber.", 0.95),
        # Vector rank 2 and keyword rank 1: RRF must put it first overall
        # once a third chunk pushes the vector-only chunk down the
        # keyword list... it is absent there, so 1/62 + 1/61 > 1/61.
        ("Metformin dose target 850 mg in the prevention program.", 0.90),
        ("Metformin mentioned once in passing here.", 0.40),
    ])
    found = search_chunks(
        session, OWNER, QUERY,
        query_text="metformin dose target prevention program",
    )
    assert "850 mg" in found[0].content
