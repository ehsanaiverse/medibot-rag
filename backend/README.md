# MediBot Backend

Production RAG backend for MediBot: **FastAPI + Neon Postgres/pgvector +
fastembed (ONNX all-MiniLM-L6-v2) + Groq `openai/gpt-oss-20b`**, designed to
run 100% free on Render's free tier (512 MB RAM, 1 worker). No PyTorch, no
LangChain. The Vite + React frontend lives in `../frontend`.

## How it works

- **Per-user documents:** there are no accounts. The browser generates a UUID
  and sends it as `X-User-Id` on every request. Users upload, list, chat with
  and delete only their own PDFs (limits: 5 documents per user, 20 MB, 500
  pages). Other users' documents answer 404, and retrieval filters chunks by
  owner. This is a soft boundary, not authentication: anyone holding a UUID
  can act as that user.
- **Durable ingestion:** an upload stores the PDF bytes + a job row in
  Postgres and returns immediately. A worker thread in the same process
  claims jobs (`SELECT ... FOR UPDATE SKIP LOCKED`), parses with pypdf,
  chunks (~800 chars, sentence-aware, ~120 overlap), embeds in batches with
  heartbeats, swaps chunks in one transaction, then **deletes the stored
  bytes**. If the free instance sleeps/restarts mid-job, a stale heartbeat
  requeues the job; bytes are kept between retries and deleted on success or
  after the final failed attempt. No Redis/Celery, no object storage.
- **Chat:** stateless — the client sends the message + recent history
  (truncated server-side). Each chunk carries a deterministic contextual header (document title, page, section heading, table labels) that is embedded and keyword-searched with it, so context-free chunks like table rows stay findable; citations show the original text. Documents uploaded before this need a re-upload to gain headers. Retrieval is hybrid: pgvector cosine search
  (meaning) and Postgres full-text search (exact medical terms, drug
  names, numbers) each return a candidate pool, merged by reciprocal
  rank fusion, then a cross-encoder reranker (fastembed ONNX
  ms-marco-MiniLM-L-6-v2, ~80 MB) rescores the gate-passing candidates
  by reading question + chunk together and picks the top 5. A candidate reaches the LLM only if its
  cosine score passes the similarity threshold, or it has strong literal
  term coverage with a floor cosine score; otherwise the API answers
  honestly that the documents don't cover it **without calling the LLM**. Answers cite sources
  as `[1]`, `[2]` matching the returned citations (title, page, excerpt,
  score). Medical safety: grounded-only prompt, no definitive
  diagnosis/dosage, emergency red-flag guidance, disclaimer on every answer.
- **Rate limiting:** in-memory limits (single free instance, so no shared store
  needed): chat is limited per client IP and per `X-User-Id`, uploads per IP.
  The client IP is the socket address unless `TRUSTED_PROXY_HOPS` is set (see below).

## API summary

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | – | Liveness (Render health check) |
| GET | `/ready` | – | Readiness (checks DB) |
| GET | `/api/documents` | `X-User-Id` | Own documents (any status) |
| POST | `/api/chat` | `X-User-Id` | `{message, history[]}` → answer + citations |
| POST | `/api/chat/stream` | `X-User-Id` | SSE events: `citations`, `token`*, `done`/`error` |
| POST | `/api/documents` | `X-User-Id` | Upload PDF; deduped per user by sha256; 409 at the document cap; 429 per-IP rate limit |
| GET | `/api/documents/{id}` | `X-User-Id` | Own document + latest job status (poll until `ready`) |
| DELETE | `/api/documents/{id}` | `X-User-Id` | Delete own document + chunks + jobs |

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
UID=$(python -c "import uuid;print(uuid.uuid4())")
curl -X POST http://localhost:8000/api/documents \
  -H "X-User-Id: $UID" -F "file=@medical-guide.pdf"
curl http://localhost:8000/api/documents/<document_id> \
  -H "X-User-Id: $UID"   # poll until status=ready
```

## Environment variables

| Variable | Required | Notes |
|---|---|---|
| `DATABASE_URL` | yes (prod) | Neon string with `sslmode=require`; `postgres://` is normalized automatically |
| `GROQ_API_KEY` | yes | Groq free-tier key |
| `GROQ_MODEL` | no | Default `openai/gpt-oss-20b` |
| `CORS_ORIGINS` | yes (prod) | Comma-separated frontend origins, e.g. `https://medibot.vercel.app` |
| `WORKER_ENABLED` | no | Default `true` |
| `MAX_UPLOAD_MB` / `MAX_PDF_PAGES` | no | Defaults 20 / 500 |
| `MAX_DOCS_PER_USER` | no | Default 5 |
| `UPLOAD_RATE_LIMIT` / `UPLOAD_RATE_WINDOW_SECONDS` | no | Per-IP uploads, default 5 per 3600 s |
| `TRUSTED_PROXY_HOPS` | prod | Proxies in front of the app. Default `0` = socket IP, `X-Forwarded-For` ignored. `N` = Nth entry from the right. On Render the socket IP is the proxy, so set it after checking the one-time `First request: X-Forwarded-For=...` log line |
| `SIMILARITY_THRESHOLD` / `TOP_K` | no | Defaults 0.35 / 5 |
| `RETRIEVAL_CANDIDATES` / `RRF_K` | no | Hybrid candidate pool per retriever / fusion constant, defaults 20 / 60 |
| `KEYWORD_MIN_COVERAGE` / `KEYWORD_MIN_SIMILARITY` | no | Keyword-only gate: literal term coverage / cosine floor, defaults 0.5 / 0.25 |
| `QUERY_REWRITE_ENABLED` | no | Follow-up search-query expansion + corrective retry, default `true` |
| `RERANK_ENABLED` / `RERANK_CANDIDATES` | no | Cross-encoder reranking, defaults `true` / 20. Measured peak RSS 329 MB with both models (batch 4), inside Render Free 512 MB; set `false` as a kill switch. Reranker failure falls back to RRF order |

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
   `DATABASE_URL`, `GROQ_API_KEY`, `CORS_ORIGINS` in the
   dashboard. Migrations run at container boot; the embedding model is baked
   into the image.
3. Smoke test: `GET /health`, upload a real medical PDF with an
   `X-User-Id`, poll until `ready`, ask a question via `/api/chat/stream`.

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
