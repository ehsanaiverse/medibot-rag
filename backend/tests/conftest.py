"""Shared test fixtures: SQLite DB, fake embeddings, fake LLM.

No Neon, no Groq, no fastembed model download. The embedding column is JSON
on SQLite (variant type) and retrieval falls back to Python cosine there;
the pgvector SQL path itself is exercised only against real Postgres.
"""

import io

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.config import Settings
from app.db import Base, get_engine, get_session_factory
from app.deps import get_embeddings_service, get_llm_service
from app.main import create_app
from app.models import Chunk, Document

ADMIN_TOKEN = "test-admin-token"


class FakeEmbeddings:
    """Deterministic keyword embeddings: same topic -> identical vector."""

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * 384
        lowered = text.lower()
        if "diabetes" in lowered:
            vector[0] = 1.0
        elif "asthma" in lowered:
            vector[1] = 1.0
        else:
            vector[2] = 1.0
        return vector

    def embed_texts(self, texts):
        return [self._vector(t) for t in texts]

    def embed_query(self, text):
        return self._vector(text)


class FakeLLM:
    def __init__(self):
        self.calls: list[list[dict]] = []

    def complete(self, messages):
        self.calls.append(messages)
        return "Diabetes is a condition affecting blood sugar [1]."

    def stream(self, messages):
        self.calls.append(messages)
        yield "Diabetes is "
        yield "a condition [1]."


def make_pdf_bytes(pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.fixture()
def make_client(tmp_path):
    counter = {"n": 0}

    def _make(**overrides):
        counter["n"] += 1
        settings = Settings(
            database_url=f"sqlite:///{tmp_path}/test{counter['n']}.db",
            groq_api_key="test-key",
            admin_token=ADMIN_TOKEN,
            worker_enabled=False,
            cors_origins="http://localhost:3000",
            **overrides,
        )
        Base.metadata.create_all(get_engine(settings.database_url))
        app = create_app(settings)
        fake_embeddings, fake_llm = FakeEmbeddings(), FakeLLM()
        app.dependency_overrides[get_embeddings_service] = lambda: fake_embeddings
        app.dependency_overrides[get_llm_service] = lambda: fake_llm
        client = TestClient(app)
        return client, settings, fake_embeddings, fake_llm

    return _make


@pytest.fixture()
def client_bundle(make_client):
    return make_client()


def seed_ready_document(settings: Settings) -> Document:
    factory = get_session_factory(settings.database_url)
    with factory() as db:
        doc = Document(
            filename="diabetes-guide.pdf",
            title="Diabetes Guide",
            sha256="a" * 64,
            page_count=3,
            chunk_count=1,
            status="ready",
        )
        db.add(doc)
        db.flush()
        vector = [0.0] * 384
        vector[0] = 1.0
        db.add(Chunk(
            document_id=doc.id, page=2, chunk_index=0,
            content="Diabetes is a chronic condition that affects blood sugar levels.",
            embedding=vector,
        ))
        db.commit()
        db.refresh(doc)
        return doc
