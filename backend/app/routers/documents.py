"""Per-user document management: every query is scoped to X-User-Id."""

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import get_db, get_owner_id, get_settings_dep, rate_limit_upload
from app.models import Document, IngestionJob
from app.schemas import DocumentOut, DocumentStatusOut, JobOut, UploadResponse
from app.services.ingestion import (
    UploadValidationError,
    create_document_job,
    validate_pdf,
)

router = APIRouter(tags=["documents"])


def _doc_out(doc: Document) -> DocumentOut:
    return DocumentOut(
        id=doc.id, filename=doc.filename, title=doc.title,
        page_count=doc.page_count, chunk_count=doc.chunk_count,
        status=doc.status, created_at=doc.created_at,
    )


def _job_out(job: IngestionJob) -> JobOut:
    return JobOut(
        id=job.id, document_id=job.document_id, status=job.status,
        attempts=job.attempts, stage=job.stage, progress=job.progress,
        error=job.error,
        created_at=job.created_at, updated_at=job.updated_at,
    )


def _get_owned(db: Session, document_id: str, owner_id: str) -> Document:
    """Fetch a document the caller owns; someone else's looks like 404."""
    doc = db.get(Document, document_id)
    if doc is None or doc.owner_id != owner_id:
        raise HTTPException(404, "Document not found.")
    return doc


@router.get("/api/documents", response_model=list[DocumentOut])
def list_documents(
    db: Session = Depends(get_db), owner_id: str = Depends(get_owner_id)
) -> list[DocumentOut]:
    docs = db.scalars(
        select(Document)
        .where(Document.owner_id == owner_id)
        .order_by(Document.created_at.desc())
    ).all()
    return [_doc_out(d) for d in docs]


@router.post(
    "/api/documents",
    response_model=UploadResponse,
    dependencies=[Depends(rate_limit_upload)],
)
async def upload_document(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    owner_id: str = Depends(get_owner_id),
) -> UploadResponse:
    # Read with a hard cap so a huge upload cannot exhaust 512 MB of RAM.
    data = bytearray()
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(
                413, f"File exceeds the {settings.max_upload_mb} MB limit."
            )
    filename = (file.filename or "document.pdf").split("/")[-1].split("\\")[-1]
    try:
        page_count = validate_pdf(bytes(data), settings)
        document, job, duplicate = create_document_job(
            db, owner_id=owner_id, filename=filename, data=bytes(data),
            page_count=page_count, max_docs=settings.max_docs_per_user,
        )
    except UploadValidationError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    if duplicate:
        return UploadResponse(
            document_id=document.id,
            job_id=job.id if job else None,
            status=document.status,
            duplicate=True,
            message="You already uploaded this exact PDF; nothing was re-indexed.",
        )
    response.status_code = 202  # accepted; ingestion runs in background
    return UploadResponse(
        document_id=document.id,
        job_id=job.id if job else None,
        status=document.status,
        duplicate=False,
        message="Upload accepted. Ingestion is running in the background.",
    )


@router.get("/api/documents/{document_id}", response_model=DocumentStatusOut)
def document_status(
    document_id: str,
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
) -> DocumentStatusOut:
    doc = _get_owned(db, document_id, owner_id)
    job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.document_id == document_id)
        .order_by(IngestionJob.created_at.desc())
    )
    return DocumentStatusOut(
        document=_doc_out(doc), latest_job=_job_out(job) if job else None
    )


@router.delete("/api/documents/{document_id}")
def delete_document(
    document_id: str,
    db: Session = Depends(get_db),
    owner_id: str = Depends(get_owner_id),
) -> dict:
    doc = _get_owned(db, document_id, owner_id)
    db.delete(doc)  # chunks + jobs cascade
    db.commit()
    return {"deleted": True, "document_id": document_id}
