from sqlalchemy import select

from app.db import get_session_factory
from app.models import Chunk, Document, IngestionJob
from app.services import ingestion
from app.services.ingestion import IngestionWorker, create_document_job
from tests.conftest import FakeEmbeddings, make_pdf_bytes


def _make_job(settings):
    factory = get_session_factory(settings.database_url)
    with factory() as db:
        doc, job, _dup = create_document_job(
            db, owner_id="11111111-1111-4111-8111-111111111111",
            filename="diabetes-guide.pdf", data=make_pdf_bytes(), page_count=1,
            max_docs=5,
        )
        return doc.id, job.id


def test_worker_ingests_and_deletes_bytes(client_bundle, monkeypatch):
    _client, settings, _emb, _llm = client_bundle
    doc_id, job_id = _make_job(settings)
    monkeypatch.setattr(
        ingestion, "parse_pdf_pages",
        lambda data: [(1, "Diabetes is a chronic condition. " * 10)],
    )
    worker = IngestionWorker(settings, FakeEmbeddings())
    assert worker.process_next_job() is True
    assert worker.process_next_job() is False  # queue drained

    factory = get_session_factory(settings.database_url)
    with factory() as db:
        doc = db.get(Document, doc_id)
        job = db.get(IngestionJob, job_id)
        chunks = db.scalars(select(Chunk).where(Chunk.document_id == doc_id)).all()
        assert doc.status == "ready"
        assert doc.chunk_count == len(chunks) >= 1
        assert job.status == "ready"
        assert job.pdf_bytes is None


def test_worker_retries_then_finally_fails(make_client, monkeypatch):
    _client, settings, _emb, _llm = make_client(job_max_attempts=2)
    doc_id, job_id = _make_job(settings)

    def boom(data):
        raise ValueError("corrupt pdf")

    monkeypatch.setattr(ingestion, "parse_pdf_pages", boom)
    worker = IngestionWorker(settings, FakeEmbeddings())

    assert worker.process_next_job() is True  # attempt 1 -> back to pending
    factory = get_session_factory(settings.database_url)
    with factory() as db:
        job = db.get(IngestionJob, job_id)
        assert job.status == "pending"
        assert job.pdf_bytes is not None  # kept for retry
        assert "corrupt pdf" in job.error

    assert worker.process_next_job() is True  # attempt 2 -> final failure
    with factory() as db:
        job = db.get(IngestionJob, job_id)
        doc = db.get(Document, doc_id)
        assert job.status == "failed"
        assert job.pdf_bytes is None  # deleted after final failure
        assert doc.status == "failed"
