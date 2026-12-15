"""MediBot backend entry point.

Run locally:  uvicorn app.main:app --reload --port 8000
Production:   Docker on Render Free (1 worker) + Neon Postgres/pgvector.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import Settings, get_settings
from app.db import get_session_factory
from app.deps import RateLimiter
from app.routers import chat, documents
from app.services.ingestion import IngestionWorker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger("medibot")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = None
        if settings.worker_enabled:
            # Worker shares this process (free tier: one instance). Embedding
            # batches are small and ONNX releases the GIL, so chat stays usable.
            from app.services.embeddings import FastEmbedEmbeddings

            embeddings = FastEmbedEmbeddings(
                model_name=settings.embedding_model,
                cache_path=settings.fastembed_cache_path,
                batch_size=settings.embed_batch_size,
            )
            app.state.embeddings = embeddings
            worker = IngestionWorker(settings, embeddings)
            worker.start()
            logger.info("Ingestion worker started")
        yield
        if worker:
            worker.stop()

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Production RAG backend for MediBot (FastAPI + Neon pgvector + Groq).",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.rate_limiter = RateLimiter()
    app.state.embeddings = None
    app.state.llm = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Admin-Token"],
    )

    @app.get("/", tags=["health"])
    def root() -> dict:
        return {"service": settings.app_name, "status": "ok", "docs": "/docs"}

    @app.get("/health", tags=["health"])
    def health() -> dict:
        # Liveness only: must stay fast and dependency-free for Render.
        return {"status": "ok"}

    @app.get("/ready", tags=["health"])
    def ready(request: Request) -> JSONResponse:
        try:
            with get_session_factory(settings.database_url)() as db:
                db.execute(text("SELECT 1"))
        except Exception:
            logger.exception("Readiness check failed")
            return JSONResponse({"status": "not_ready", "database": "unreachable"},
                                status_code=503)
        return JSONResponse({"status": "ready", "database": "ok"})

    app.include_router(documents.router)
    app.include_router(chat.router)
    return app


app = create_app()
