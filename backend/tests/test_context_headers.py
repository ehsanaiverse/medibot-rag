"""Phase 3 contextual headers: heading/label detection + search rescue.

A table-row chunk with no topical words must become findable through
its header (title/page/heading/labels), while content and citations
stay unchanged and header-less old chunks keep working.
"""

import math

import pytest

from app.config import Settings
from app.db import Base, get_engine, get_session_factory
from app.models import Chunk, Document
from app.services.chunking import chunk_pages_with_context, page_context
from app.services.retrieval import search_chunks

OWNER = "11111111-1111-4111-8111-111111111111"
QUERY = [1.0] + [0.0] * 383


def _vec(cosine: float) -> list[float]:
    vector = [0.0] * 384
    vector[0] = cosine
    vector[1] = math.sqrt(max(0.0, 1.0 - cosine * cosine))
    return vector


def test_page_context_captures_heading_and_table_labels():
    text = (
        "8Your Guide to Lowering Your Blood Pressure With DASH\n"
        "Following the\nDASH Eating Plan\nGrains*\nVegetables\nFruits\n"
        "6-8\n4-5\n4-5\n1 cup raw leafy vegetable\n"
    )
    header, heading = page_context("dash eating plan", 14, text)
    assert "dash eating plan" in header
    assert "page 14" in header
    assert "Vegetables" in header
    assert heading  # something carried forward


def test_heading_carries_to_next_page_without_one():
    pages = [
        (1, "Managing Blood Pressure\nSome intro text here. More text follows."),
        (2, "140/90 mmHg is the threshold. Keep monitoring regularly."),
    ]
    pieces = chunk_pages_with_context(pages, "guide", chunk_size=200, overlap=20)
    page2 = [h for p, _t, h in pieces if p == 2]
    assert page2 and "Managing Blood Pressure" in page2[0]


@pytest.fixture()
def db(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/ctx.db", worker_enabled=False)
    Base.metadata.create_all(get_engine(settings.database_url))
    factory = get_session_factory(settings.database_url)
    with factory() as session:
        doc = Document(
            owner_id=OWNER, filename="dash.pdf", title="dash eating plan",
            sha256="b" * 64, page_count=1, chunk_count=2, status="ready",
        )
        session.add(doc)
        session.flush()
        session.add_all([
            Chunk(  # table row: no topical words, header carries them
                document_id=doc.id, page=14, chunk_index=0,
                content="4-5 servings daily at the 2000 calorie level.",
                context_header="dash eating plan | page 14 | "
                               "Following the DASH Eating Plan | Vegetables, Fruits",
                embedding=_vec(0.30),
            ),
            Chunk(  # old-style chunk without a header still works
                document_id=doc.id, page=3, chunk_index=1,
                content="General diabetes care and healthy eating overview.",
                context_header=None,
                embedding=_vec(0.90),
            ),
        ])
        session.commit()
        yield session


def test_header_terms_rescue_context_free_chunk(db):
    found = search_chunks(
        db, OWNER, QUERY,
        query_text="How many vegetable servings on the DASH eating plan?",
    )
    rescued = [r for r in found if "4-5 servings" in r.content]
    assert rescued, "header terms must rescue the context-free chunk"
    # Citation content is the original chunk, header not leaked into it.
    assert "Vegetables" not in rescued[0].content


def test_unrelated_question_still_no_match(db):
    found = search_chunks(
        db, OWNER, QUERY, threshold=0.99,
        query_text="How many mg of ibuprofen should a child take?",
    )
    assert found == []
