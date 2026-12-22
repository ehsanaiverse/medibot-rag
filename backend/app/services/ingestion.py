"""Durable PDF ingestion.

Upload stores the PDF bytes + a job row in Postgres and returns immediately.
A worker thread in the same process claims jobs (SELECT ... FOR UPDATE SKIP
LOCKED on Postgres), embeds in batches with heartbeats, commits chunks
idempotently per document, then deletes the stored bytes. A stale heartbeat
requeues the job after a restart/sleep. Bytes are kept between retries and
deleted on success or after the final failed attempt.
"""

import hashlib
import io
import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_session_factory
from app.models import Chunk, Document, IngestionJob
from app.services.chunking import chunk_pages_with_context
from app.services.embeddings import Embeddings

logger = logging.getLogger("medibot.ingestion")

# Overall percent per stage. Embedding spans EMBED_START..EMBED_END by batches done.
PROGRESS_EXTRACTING = 5
PROGRESS_CHUNKING = 15
EMBED_START = 15
EMBED_END = 90


class UploadValidationError(ValueError):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def title_from_filename(filename: str) -> str:
    stem = Path(filename or "document").stem
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    return stem[:200] or "Untitled document"


def parse_pdf_pages(data: bytes) -> list[tuple[int, str]]:
    """Return [(1-based page, text)] for pages that contain extractable text."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages: list[tuple[int, str]] = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if text.strip():
            pages.append((i, text))
    return pages


def count_pdf_pages(data: bytes) -> int:
    from pypdf import PdfReader

    return len(PdfReader(io.BytesIO(data)).pages)


def validate_pdf(data: bytes, settings: Settings) -> int:
    """Validate an upload; returns page count. Raises UploadValidationError."""
    if not data:
        raise UploadValidationError("Uploaded file is empty.", 422)
    if len(data) > settings.max_upload_bytes:
        raise UploadValidationError(
            f"File exceeds the {settings.max_upload_mb} MB limit.", 413
        )
    if not data.startswith(b"%PDF-"):
        raise UploadValidationError("File is not a PDF (bad magic bytes).", 422)
    try:
        page_count = count_pdf_pages(data)
    except Exception as exc:
        raise UploadValidationError(f"PDF could not be read: {exc}", 422) from exc
    if page_count == 0:
        raise UploadValidationError("PDF has no pages.", 422)
    if page_count > settings.max_pdf_pages:
        raise UploadValidationError(
            f"PDF has {page_count} pages; the limit is {settings.max_pdf_pages}.", 422
        )
    return page_count


def create_document_job(
    db: Session, owner_id: str, filename: str, data: bytes, page_count: int,
    max_docs: int,
) -> tuple[Document, IngestionJob | None, bool]:
    """Create document + job, deduping by (owner, sha256).

    Returns (doc, job, duplicate). Raises UploadValidationError(409) when the
    owner already holds max_docs documents and this PDF is new.
    """
    sha256 = hashlib.sha256(data).hexdigest()
    existing = db.scalar(
        select(Document).where(
            Document.owner_id == owner_id, Document.sha256 == sha256
        )
    )
    if existing is not None and existing.status in ("ready", "pending", "processing"):
        latest_job = db.scalar(
            select(IngestionJob)
            .where(IngestionJob.document_id == existing.id)
            .order_by(IngestionJob.created_at.desc())
        )
        return existing, latest_job, True
    if existing is not None:  # previously failed -> requeue the same document
        existing.status = "pending"
        existing.filename = filename
        existing.title = title_from_filename(filename)
        existing.page_count = page_count
        job = IngestionJob(document_id=existing.id, pdf_bytes=data, status="pending")
        db.add(job)
        db.commit()
        db.refresh(existing)
        db.refresh(job)
        return existing, job, False

    owned = db.scalar(
        select(func.count()).select_from(Document).where(Document.owner_id == owner_id)
    )
    if (owned or 0) >= max_docs:
        raise UploadValidationError(
            f"Document limit reached ({max_docs}). Delete one to upload another.", 409
        )

    document = Document(
        owner_id=owner_id,
        filename=filename,
        title=title_from_filename(filename),
        sha256=sha256,
        page_count=page_count,
        status="pending",
    )
    db.add(document)
    db.flush()
    job = IngestionJob(document_id=document.id, pdf_bytes=data, status="pending")
    db.add(job)
    db.commit()
    db.refresh(document)
    db.refresh(job)
    return document, job, False


class IngestionWorker:
    def __init__(self, settings: Settings, embeddings: Embeddings):
        self._settings = settings
        self._embeddings = embeddings
        self._session_factory = get_session_factory(settings.database_url)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run, name="medibot-ingestion", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                worked = self.process_next_job()
            except Exception:  # worker must never die silently
                logger.exception("Ingestion worker loop error")
                worked = False
            if not worked:
                self._stop.wait(self._settings.worker_poll_seconds)

    # -- job lifecycle -----------------------------------------------------

    def _requeue_stale(self, db: Session) -> None:
        cutoff = _now() - timedelta(seconds=self._settings.job_stale_seconds)
        stale = db.scalars(
            select(IngestionJob).where(
                IngestionJob.status == "processing",
                IngestionJob.heartbeat_at.is_not(None),
                IngestionJob.heartbeat_at < cutoff,
            )
        ).all()
        for job in stale:
            if job.attempts >= self._settings.job_max_attempts:
                job.status = "failed"
                job.pdf_bytes = None
                job.error = "Job stalled and exhausted its attempts."
                doc = db.get(Document, job.document_id)
                if doc:
                    doc.status = "failed"
            else:
                job.status = "pending"
                job.stage = "queued"
                job.progress = 0
                job.error = "Requeued after a stale heartbeat."
        if stale:
            db.commit()

    def _claim_next(self, db: Session) -> IngestionJob | None:
        self._requeue_stale(db)
        stmt = (
            select(IngestionJob)
            .where(IngestionJob.status == "pending")
            .order_by(IngestionJob.created_at)
            .limit(1)
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update(skip_locked=True)
        job = db.scalar(stmt)
        if job is None:
            return None
        job.status = "processing"
        job.attempts += 1
        job.stage = "extracting"  # rides along with the claim commit: no extra write
        job.progress = PROGRESS_EXTRACTING
        job.heartbeat_at = _now()
        doc = db.get(Document, job.document_id)
        if doc:
            doc.status = "processing"
        db.commit()
        db.refresh(job)
        return job

    def _report(self, job_id: str, stage: str, progress: int) -> None:
        """Heartbeat + stage/percent in ONE UPDATE (called once per batch at most)."""
        with self._session_factory() as db:
            db.execute(
                update(IngestionJob)
                .where(IngestionJob.id == job_id)
                .values(heartbeat_at=_now(), stage=stage, progress=progress)
            )
            db.commit()

    def process_next_job(self) -> bool:
        """Claim and process one job. Returns True if a job was claimed."""
        with self._session_factory() as db:
            job = self._claim_next(db)
            if job is None:
                return False
            job_id, document_id = job.id, job.document_id
            data = bytes(job.pdf_bytes or b"")
            attempts = job.attempts
        try:
            if not data:
                raise ValueError("Stored PDF bytes are missing.")
            pages = parse_pdf_pages(data)
            if not pages:
                raise ValueError(
                    "No extractable text found (scanned PDFs need OCR, not supported)."
                )
            self._report(job_id, "chunking", PROGRESS_CHUNKING)  # extraction done
            with self._session_factory() as db:
                doc_row = db.get(Document, document_id)
                doc_title = doc_row.title if doc_row else "Untitled document"
            pieces = chunk_pages_with_context(
                pages, doc_title,
                chunk_size=self._settings.chunk_size,
                overlap=self._settings.chunk_overlap,
            )
            if not pieces:
                raise ValueError("No text chunks could be created from this PDF.")

            embeddings: list[list[float]] = []
            batch = max(1, self._settings.embed_batch_size)
            total = len(pieces)
            self._report(job_id, "embedding", EMBED_START)
            for start in range(0, total, batch):
                # Embed header + content so context-free chunks (table
                # rows, bare doses) are findable by their section terms.
                texts = [f"{header}\n{text}"
                         for _page, text, header in pieces[start:start + batch]]
                embeddings.extend(self._embeddings.embed_texts(texts))
                done = min(start + batch, total)
                self._report(
                    job_id, "embedding",
                    EMBED_START + (EMBED_END - EMBED_START) * done // total,
                )

            # Idempotent replace: one transaction swaps old chunks for new.
            with self._session_factory() as db:
                db.query(Chunk).filter(Chunk.document_id == document_id).delete()
                db.add_all(
                    Chunk(
                        document_id=document_id,
                        page=page,
                        chunk_index=i,
                        content=text,
                        context_header=header,
                        embedding=vector,
                    )
                    for i, ((page, text, header), vector)
                    in enumerate(zip(pieces, embeddings))
                )
                doc = db.get(Document, document_id)
                job_row = db.get(IngestionJob, job_id)
                if doc:
                    doc.status = "ready"
                    doc.chunk_count = len(pieces)
                if job_row:
                    job_row.status = "ready"
                    job_row.stage = "ready"  # "finalizing" is folded into this commit
                    job_row.progress = 100
                    job_row.pdf_bytes = None  # retry source no longer needed
                    job_row.error = None
                    job_row.heartbeat_at = _now()
                db.commit()
            logger.info("Ingested document %s (%d chunks)", document_id, len(pieces))
        except Exception as exc:
            logger.exception("Ingestion failed for document %s", document_id)
            final = attempts >= self._settings.job_max_attempts
            with self._session_factory() as db:
                job_row = db.get(IngestionJob, job_id)
                doc = db.get(Document, document_id)
                if job_row:
                    job_row.status = "failed" if final else "pending"
                    if not final:  # requeued: start over; a final failure keeps its stage
                        job_row.stage = "queued"
                        job_row.progress = 0
                    job_row.error = str(exc)[:1000]
                    job_row.heartbeat_at = _now()
                    if final:
                        job_row.pdf_bytes = None
                if doc:
                    doc.status = "failed" if final else "pending"
                db.commit()
        return True
