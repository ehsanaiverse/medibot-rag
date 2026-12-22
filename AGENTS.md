# MediBot — agent guide

Chat with your own medical PDFs: upload, ask, get answers with `[n]` citations to source pages.
Backend: FastAPI + Neon Postgres/pgvector + fastembed (ONNX MiniLM) + Groq. Frontend: Vite + React + TypeScript + Tailwind.
No accounts: each browser sends an anonymous UUID as `X-User-Id`; that UUID is the document owner.
Deploys: backend on Render Free (Docker, 512 MB RAM, 1 worker, `render.yaml`), frontend on any static host.

## Commands

Backend (from `backend/`; Python venv, `pip install -r requirements-dev.txt`):
- Run: `alembic upgrade head` then `uvicorn app.main:app --reload --port 8000`
- Local Postgres + pgvector: `docker compose up -d`; env template: `.env.example`
- Test all: `python -m pytest`; one file: `python -m pytest tests/test_api.py`
- RAG eval (local docker Postgres only, never Neon): `python -m evals.run_eval`; setup in `backend/evals/README.md`
- New migration: `alembic revision -m "describe change"` (files in `alembic/versions/`)

Frontend (from `frontend/`):
- `npm install`, `npm run dev`, `npm run typecheck`, `npm run lint`, `npm run build`
- Env: `VITE_API_BASE_URL` (see `.env.example`)

## Architecture map (backend/app)

- `main.py` app factory, CORS, health/ready, starts the ingestion worker thread
- `config.py` env settings; `deps.py` DB session, services, owner id, rate limiter
- `routers/chat.py` `/api/chat` and SSE `/api/chat/stream`; `routers/documents.py` upload/list/status/delete
- `services/rag.py` emergency detection, prompt, citations, `answer_question` / `stream_answer`
- `services/retrieval.py` owner-scoped hybrid search: pgvector cosine + Postgres full-text (ts_rank_cd), RRF fusion, no-match gate, then optional cross-encoder rerank of gate-passing candidates; Python cosine + BM25 on SQLite. FTS GIN expression index over context_header + content is migration 0005
- `services/query_rewrite.py` Phase 4 deterministic follow-up expansion (previous user question + follow-up for search only, EN/Roman Urdu pronouns) + corrective retry forms; no LLM rewrite call, gate never lowered
- `services/rerank.py` fastembed ONNX ms-marco-MiniLM-L-6-v2 cross-encoder, lazy-loaded, batch 4 (RAM), `RERANK_ENABLED` kill switch; failure falls back to RRF order
- `services/ingestion.py` durable job worker: pypdf, chunk, embed, swap chunks, delete PDF bytes
- `services/chunking.py` sentence chunking + Phase 3 contextual headers (title/page/heading/table labels, search-only, stored in `chunks.context_header`; pre-Phase-3 documents need re-upload), `embeddings.py`, `llm.py` (Groq), `smalltalk.py` (template replies, no LLM)
- `models.py` Document, Chunk, IngestionJob; migrations in `backend/alembic/versions/`
- Frontend: `src/App.tsx`, `components/` (Composer, Message, Sidebar, IngestCard), `hooks/useChats.ts`, `lib/api.ts` (fetch + SSE), `lib/userId.ts`

## Project rules

1. Every DB query on documents, chunks or jobs is scoped by `owner_id`. Other users' data answers 404.
2. Never call the LLM without retrieved context. No match means the honest no-match reply, no LLM call.
3. Keep the emergency and disclaimer behavior: emergency detection, `EMERGENCY_ANSWER`, `DISCLAIMER` on every reply.
4. No torch, no langchain, no heavy dependencies (Render 512 MB limit). Keep ONNX embeddings and one worker.
5. Any schema change needs an Alembic migration. Never edit an applied migration.
6. Tests use SQLite + fakes (`FakeEmbeddings`, `FakeLLM` in `tests/conftest.py`). No Neon, Groq or model download. The pgvector SQL path is only exercised on real Postgres.

## Workflow rules

- Explain the plan first and wait for approval before editing.
- Never run `git add`, `git commit` or `git push`. At the end, suggest the exact git commands, block by block, for the user to run.
- Run only one subagent at a time.
- Run only the relevant test file, not the whole suite, unless asked.
- Keep reports short.
- Never commit a real `.env` or secrets.
