"""Public document list + admin document management."""

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import get_db, get_settings_dep, rate_limit_admin, require_admin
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
        attempts=job.attempts, error=job.error,
        created_at=job.created_at, updated_at=job.updated_at,
    )


@router.get("/api/documents", response_model=list[DocumentOut])
def list_documents(db: Session = Depends(get_db)) -> list[DocumentOut]:
    docs = db.scalars(
        select(Document)
        .where(Document.status == "ready")
        .order_by(Document.created_at.desc())
    ).all()
    return [_doc_out(d) for d in docs]


@router.post(
    "/api/admin/documents",
    response_model=UploadResponse,
    dependencies=[Depends(require_admin), Depends(rate_limit_admin)],
)
async def upload_document(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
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
    except UploadValidationError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc

    document, job, duplicate = create_document_job(
        db, filename=filename, data=bytes(data), page_count=page_count
    )
    if duplicate:
        return UploadResponse(
            document_id=document.id,
            job_id=job.id if job else None,
            status=document.status,
            duplicate=True,
            message="This exact PDF is already in MediBot; nothing was re-indexed.",
        )
    response.status_code = 202  # accepted; ingestion runs in background
    return UploadResponse(
        document_id=document.id,
        job_id=job.id if job else None,
        status=document.status,
        duplicate=False,
        message="Upload accepted. Ingestion is running in the background.",
    )


@router.get(
    "/api/admin/documents/{document_id}",
    response_model=DocumentStatusOut,
    dependencies=[Depends(require_admin), Depends(rate_limit_admin)],
)
def document_status(document_id: str, db: Session = Depends(get_db)) -> DocumentStatusOut:
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.document_id == document_id)
        .order_by(IngestionJob.created_at.desc())
    )
    return DocumentStatusOut(
        document=_doc_out(doc), latest_job=_job_out(job) if job else None
    )


@router.get(
    "/api/admin/jobs/{job_id}",
    response_model=JobOut,
    dependencies=[Depends(require_admin), Depends(rate_limit_admin)],
)
def job_status(job_id: str, db: Session = Depends(get_db)) -> JobOut:
    job = db.get(IngestionJob, job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    return _job_out(job)


@router.delete(
    "/api/admin/documents/{document_id}",
    dependencies=[Depends(require_admin), Depends(rate_limit_admin)],
)
def delete_document(document_id: str, db: Session = Depends(get_db)) -> dict:
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    db.delete(doc)  # chunks + jobs cascade
    db.commit()
    return {"deleted": True, "document_id": document_id}
