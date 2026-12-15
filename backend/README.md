# MediBot Backend

Production RAG backend for MediBot: **FastAPI + Neon Postgres/pgvector +
fastembed (ONNX all-MiniLM-L6-v2) + Groq `llama-3.1-8b-instant`**, designed to
run 100% free on Render's free tier (512 MB RAM, 1 worker). No PyTorch, no
LangChain. The Next.js frontend comes after this backend is verified; the old
Streamlit app at the repo root stays frozen until then.

## How it works

- **Public demo:** visitors can list ready documents and chat. Upload/delete
  are admin-only via the `X-Admin-Token` header.
- **Durable ingestion:** an upload stores the PDF bytes + a job row in
  Postgres and returns immediately. A worker thread in the same process
  claims jobs (`SELECT ... FOR UPDATE SKIP LOCKED`), parses with pypdf,
  chunks (~800 chars, sentence-aware, ~120 overlap), embeds in batches with
  heartbeats, swaps chunks in one transaction, then **deletes the stored
  bytes**. If the free instance sleeps/restarts mid-job, a stale heartbeat
  requeues the job; bytes are kept between retries and deleted on success or
  after the final failed attempt. No Redis/Celery, no object storage.
- **Chat:** stateless — the client sends the message + recent history
  (truncated server-side). Retrieval is pgvector cosine top-5 with a
  similarity threshold; below threshold the API answers honestly that the
  documents don't cover it **without calling the LLM**. Answers cite sources
  as `[1]`, `[2]` matching the returned citations (title, page, excerpt,
  score). Medical safety: grounded-only prompt, no definitive
  diagnosis/dosage, emergency red-flag guidance, disclaimer on every answer.
- **Rate limiting:** in-memory per-IP limits on chat and admin endpoints
  (single free instance, so no shared store needed).

## API summary

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | – | Liveness (Render health check) |
| GET | `/ready` | – | Readiness (checks DB) |
| GET | `/api/documents` | – | Ready documents metadata |
| POST | `/api/chat` | – | `{message, history[]}` → answer + citations |
| POST | `/api/chat/stream` | – | SSE events: `citations`, `token`*, `done`/`error` |
| POST | `/api/admin/documents` | `X-Admin-Token` | Upload PDF (≤20 MB, ≤500 pages), deduped by sha256 |
| GET | `/api/admin/documents/{id}` | `X-Admin-Token` | Document + latest job status |
| GET | `/api/admin/jobs/{id}` | `X-Admin-Token` | Ingestion job status |
| DELETE | `/api/admin/documents/{id}` | `X-Admin-Token` | Delete document + chunks + jobs |

Interactive docs at `/docs` when running.

## Run locally

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

# Option A: local Postgres+pgvector (mirrors Neon)
docker compose up -d
cp .env.example .env        # defaults already point at the compose DB
alembic upgrade head

uvicorn app.main:app --reload --port 8000
```

First upload/chat downloads the embedding model (~90 MB) into the fastembed
cache; in Docker it is baked into the image instead.

Upload a document:

```bash
curl -X POST http://localhost:8000/api/admin/documents \
  -H "X-Admin-Token: $ADMIN_TOKEN" \
  -F "file=@medical-guide.pdf"
curl http://localhost:8000/api/admin/documents/<document_id> \
  -H "X-Admin-Token: $ADMIN_TOKEN"   # poll until status=ready
```

## Environment variables

| Variable | Required | Notes |
|---|---|---|
| `DATABASE_URL` | yes (prod) | Neon string with `sslmode=require`; `postgres://` is normalized automatically |
| `GROQ_API_KEY` | yes | Groq free-tier key |
| `GROQ_MODEL` | no | Default `llama-3.1-8b-instant` |
| `ADMIN_TOKEN` | yes | Long random string; admin endpoints return 503 if unset |
| `CORS_ORIGINS` | yes (prod) | Comma-separated frontend origins, e.g. `https://medibot.vercel.app` |
| `WORKER_ENABLED` | no | Default `true` |
| `MAX_UPLOAD_MB` / `MAX_PDF_PAGES` | no | Defaults 20 / 500 |
| `SIMILARITY_THRESHOLD` / `TOP_K` | no | Defaults 0.35 / 5 |

See `.env.example`. Never commit a real `.env`.

## Tests

```bash
cd backend && python -m pytest
```

Tests run on **SQLite with fake embeddings/LLM** — no Neon, Groq, or model
download. The embedding column is a JSON variant on SQLite and retrieval
falls back to Python cosine, so API/chunking/prompt/worker logic is fully
covered; the pgvector SQL path and HNSW index are only exercised against
real Postgres (local compose or Neon), which is the known test gap.

## Deployment (free)

1. **Neon:** create a free project, copy the pooled connection string.
2. **Render:** New → Blueprint → this repo (`render.yaml` at repo root), or a
   Docker web service with root `backend/`. Plan: **Free**. Set
   `DATABASE_URL`, `GROQ_API_KEY`, `ADMIN_TOKEN`, `CORS_ORIGINS` in the
   dashboard. Migrations run at container boot; the embedding model is baked
   into the image.
3. Smoke test: `GET /health`, upload a real medical PDF with the admin
   token, poll until `ready`, ask a question via `/api/chat/stream`.

### Free-tier catches (honest list)

- Render free sleeps after 15 min idle; first request wakes it in ~1 minute.
  The 750 instance-hours/month are shared across the whole Render workspace —
  do **not** attach an uptime pinger.
- 512 MB RAM: one uvicorn worker, ONNX embeddings (~130 MB), small batches.
  Large-PDF ingestion and chat share the process; embedding releases the GIL
  but CPU is shared, so chat can slow during a big ingest.
- Neon free: 1 GB storage (temporary PDF bytes count until ingestion ends,
  hence the 20 MB cap), 100 CU-hours/month, scale-to-zero wake adds a small
  delay to the first query.
- Groq free: 30 req/min, 14,400 req/day, 500K tokens/day on this model;
  429s surface as a clean "try again in a minute" error.
- Scanned/image-only PDFs have no extractable text and fail ingestion
  (OCR is out of scope).
