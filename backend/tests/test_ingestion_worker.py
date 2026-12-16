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


class _SpyEmbeddings(FakeEmbeddings):
    """Records the job's stage/progress as seen in the DB at each embed call."""

    def __init__(self, settings, job_id):
        self.settings, self.job_id, self.seen = settings, job_id, []

    def embed_texts(self, texts):
        with get_session_factory(self.settings.database_url)() as db:
            job = db.get(IngestionJob, self.job_id)
            self.seen.append((job.stage, job.progress))
        return super().embed_texts(texts)


def test_progress_stages_are_real_and_monotonic(make_client, monkeypatch):
    _client, settings, _emb, _llm = make_client(embed_batch_size=1, chunk_size=200,
                                                chunk_overlap=20)
    doc_id, job_id = _make_job(settings)
    monkeypatch.setattr(
        ingestion, "parse_pdf_pages",
        lambda data: [(1, "Diabetes is a chronic condition. " * 40)],
    )
    spy = _SpyEmbeddings(settings, job_id)
    IngestionWorker(settings, spy).process_next_job()

    assert len(spy.seen) >= 3  # several batches
    assert spy.seen[0] == ("embedding", 15)
    percents = [p for _s, p in spy.seen]
    assert percents == sorted(percents) and percents[-1] < 90  # strictly before the last batch
    with get_session_factory(settings.database_url)() as db:
        job = db.get(IngestionJob, job_id)
        assert (job.stage, job.progress, job.status) == ("ready", 100, "ready")


def test_final_failure_keeps_the_stage_it_died_in(make_client, monkeypatch):
    _client, settings, _emb, _llm = make_client(job_max_attempts=1)
    doc_id, job_id = _make_job(settings)
    monkeypatch.setattr(ingestion, "parse_pdf_pages", lambda data: [])  # no text
    IngestionWorker(settings, FakeEmbeddings()).process_next_job()
    with get_session_factory(settings.database_url)() as db:
        job = db.get(IngestionJob, job_id)
        assert job.status == "failed" and job.stage == "extracting"
        assert job.progress == 5 and "No extractable text" in job.error


def test_retry_resets_stage_and_progress(make_client, monkeypatch):
    _client, settings, _emb, _llm = make_client(job_max_attempts=2)
    _doc_id, job_id = _make_job(settings)
    monkeypatch.setattr(ingestion, "parse_pdf_pages", lambda data: [])
    IngestionWorker(settings, FakeEmbeddings()).process_next_job()
    with get_session_factory(settings.database_url)() as db:
        job = db.get(IngestionJob, job_id)
        assert (job.status, job.stage, job.progress) == ("pending", "queued", 0)
