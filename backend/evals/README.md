# RAG eval

Measures, on a small fixed question set:

- **Retrieval**: hit@1 / hit@3 / hit@5 and MRR. A hit is a retrieved chunk from the expected document **and** one of the expected PDF pages. Questions where nothing passes the similarity threshold count as misses (`no_match`).
- **Citations** (only with `--with-llm`): for answers the model actually grounded, how often the answer cites at least one `[n]`, cites only numbers that exist, and cites a chunk from the expected page (`correct_rate`, `mean_precision`).

It calls the real `search_chunks` / `answer_question`, so later changes to retrieval, prompting or citations show up in the numbers. Retrieval is hybrid (vector + keyword, RRF-fused) with cross-encoder reranking when RERANK_ENABLED; the question text is passed through so both are measured.

Measured 2026-12-22 on the 25-question set (SQLite exact-cosine/BM25 harness, same corpus and code path; production uses pgvector HNSW + Postgres FTS, so absolute numbers may differ slightly): vector-only hit@1 0.56, hit@3 0.80, hit@5 0.84, MRR 0.68; hybrid hit@1 0.76, hit@3 0.88, hit@5 0.92, MRR 0.83; hybrid + reranker hit@1 0.84, hit@3 0.88, hit@5 0.92, MRR 0.87 (rerank latency ~0.6 s/query warm, peak RSS 329 MB with both models at batch 4); + contextual headers (corpus re-ingested) hit@1 0.92, hit@3 0.96, hit@5 0.96, MRR 0.94. Only miss left: dash-04 servings table. Five unrelated probe questions returned no chunks before and after (no-match gate intact).

## Safety

The eval runs **only against a local Postgres** (`backend/docker-compose.yml`). It never reads `DATABASE_URL` or `backend/.env` for the database, and `evals/safety.py` refuses any host other than `localhost`, `127.0.0.1` or `::1` (also when a `?host=` URL parameter tries to redirect it). It stores data under one fixed eval owner id. `--with-llm` reads only `GROQ_API_KEY` / `GROQ_MODEL` (environment first, then `backend/.env`).

## Run it

From `backend/` (Git Bash; PowerShell notes below):

```bash
docker compose up -d                      # local Postgres + pgvector on :5432
docker compose ps                         # wait until the db is "healthy"

# Create the tables in the LOCAL db. DATABASE_URL set here overrides backend/.env.
DATABASE_URL=postgresql://medibot:medibot@localhost:5432/medibot .venv/Scripts/python -m alembic upgrade head

.venv/Scripts/python -m evals.run_eval                       # retrieval only, no LLM
.venv/Scripts/python -m evals.run_eval --with-llm --out evals/results/with-llm.json
```

PowerShell: `$env:DATABASE_URL = "postgresql://medibot:medibot@localhost:5432/medibot"; .\.venv\Scripts\python -m alembic upgrade head; Remove-Item Env:DATABASE_URL`

The first run downloads the embedding model (~90 MB) and ingests both PDFs (a few minutes on CPU). Re-runs reuse the ingested documents; use `--reset` to delete and re-ingest them. Other options: `--top-k`, `--threshold`, `--sleep` (seconds between Groq calls, default 2.5 to stay under 30 requests/minute), `--database-url` / `EVAL_DATABASE_URL` (must still be local). A different local port means a different `--database-url`.

## Files

- `questions.jsonl`: 25 questions, one JSON object per line: `id`, `kind` (`lookup`, `paraphrase`, `term`), `question`, `expected_title`, `expected_pages` (1-based PDF page indexes, not the printed page numbers), `evidence` (a short verbatim phrase from the source).
- `expected_title` is the document title MediBot derives from the filename (lowercase words, e.g. `nhlbi dash eating plan`).
- `tests/test_eval_metrics.py` checks that every question's `evidence` phrase really appears on one of its `expected_pages` in the PDFs, so the page labels cannot silently drift.
- `metrics.py` holds the pure metric functions, `safety.py` the local-database guard, `run_eval.py` the runner. `results/` (JSON reports) is git-ignored.

## Source documents (`data/`)

Both are works of the U.S. federal government. Under 17 U.S.C. § 105 such works have no copyright protection in the United States, so they can be committed here. Only their text is used.

1. `nhlbi-dash-eating-plan.pdf`: *Your Guide to Lowering Your Blood Pressure With DASH*, NIH Publication No. 06-4082 (revised April 2006), National Heart, Lung, and Blood Institute, NIH (US Dept. of Health and Human Services). 64 pages. Downloaded from <https://www.nhlbi.nih.gov/files/docs/public/heart/new_dash.pdf>. Public domain as an NIH/NHLBI work; the PDF carries no copyright notice.
2. `niddk-ndep-guiding-principles-diabetes-care.pdf`: *Guiding Principles for the Care of People with or at Risk for Diabetes* (August 2018), National Diabetes Education Program, jointly sponsored by NIH (NIDDK) and CDC. 83 pages. Downloaded from <https://www.niddk.nih.gov/-/media/Files/Health-Information/Health-Professionals/Diabetes/health-care-professionals/Guiding-Principles.pdf>. Public domain as an NIH/CDC work; its last page states "This information is not copyrighted."

Both are older, clinician- or patient-facing guidance, used here only as test data for retrieval. They are not medical advice, and MediBot's answers about them are not either.

## Adding questions

Append a line to `questions.jsonl`, point `expected_pages` at the PDF pages that hold the answer (list every page that does), and give an `evidence` phrase that appears on one of them. Run `python -m pytest tests/test_eval_metrics.py`; it fails if the phrase is not on those pages.
