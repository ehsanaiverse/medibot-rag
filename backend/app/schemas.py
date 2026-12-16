"""API request/response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=20)


class Citation(BaseModel):
    index: int  # matches the [n] marker in the answer
    document_id: str
    title: str
    filename: str
    page: int
    excerpt: str
    score: float


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    disclaimer: str
    grounded: bool  # False when no retrieved context passed the threshold
    kind: Literal["grounded", "no_match", "smalltalk"] = "grounded"


class DocumentOut(BaseModel):
    id: str
    filename: str
    title: str
    page_count: int
    chunk_count: int
    status: str
    created_at: datetime


class UploadResponse(BaseModel):
    document_id: str
    job_id: str | None
    status: str
    duplicate: bool = False
    message: str


class JobOut(BaseModel):
    id: str
    document_id: str
    status: str
    attempts: int
    stage: str
    progress: int
    error: str | None
    created_at: datetime
    updated_at: datetime


class DocumentStatusOut(BaseModel):
    document: DocumentOut
    latest_job: JobOut | None
