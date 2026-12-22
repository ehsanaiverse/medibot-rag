"""RAG eval: retrieval hit rate and (optionally) citation correctness.

Runs ONLY against a local Postgres + pgvector (backend/docker-compose.yml).
It never reads DATABASE_URL or backend/.env for the database, so it cannot
reach Neon/production.

    python -m evals.run_eval                 # retrieval only, no LLM calls
    python -m evals.run_eval --with-llm      # + answers via Groq, throttled

See evals/README.md for the full local setup.
"""

import argparse
import dataclasses
import json
import os
import sys
import time
from collections.abc import Mapping
from pathlib import Path

from evals.metrics import (
    Hit,
    QuestionResult,
    first_match_rank,
    format_summary,
    load_questions,
    score_citations,
    summarize,
)
from evals.safety import describe_database_url, ensure_local_database_url

EVALS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVALS_DIR.parent
DEFAULT_LOCAL_DATABASE_URL = "postgresql+psycopg://medibot:medibot@localhost:5432/medibot"
# One fixed owner: re-runs reuse already-ingested PDFs (dedupe by sha256) and
# retrieval is scoped to it, so nothing else in the local DB is touched.
EVAL_OWNER_ID = "00000000-0000-4000-8000-00000000e7a1"


def resolve_database_url(cli_value: str | None, env: Mapping[str, str]) -> str:
    """--database-url, else EVAL_DATABASE_URL, else the docker-compose default.

    DATABASE_URL is deliberately ignored. Raises ValueError for a non-local URL.
    """
    url = cli_value or env.get("EVAL_DATABASE_URL") or DEFAULT_LOCAL_DATABASE_URL
    return ensure_local_database_url(url)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="MediBot RAG eval (local Postgres only).")
    p.add_argument("--database-url", help="local Postgres URL (default: docker-compose db)")
    p.add_argument("--questions", type=Path, default=EVALS_DIR / "questions.jsonl")
    p.add_argument("--data", type=Path, default=EVALS_DIR / "data", help="folder of PDFs")
    p.add_argument("--top-k", type=int, default=None, help="default: server TOP_K (5)")
    p.add_argument("--threshold", type=float, default=None,
                   help="default: server SIMILARITY_THRESHOLD (0.35)")
    p.add_argument("--reset", action="store_true",
                   help="delete the eval owner's documents first and re-ingest")
    p.add_argument("--with-llm", action="store_true",
                   help="also generate answers with Groq and score their citations")
    p.add_argument("--sleep", type=float, default=2.5,
                   help="seconds between Groq calls (free tier: 30 requests/min)")
    p.add_argument("--retry-wait", type=float, default=30.0,
                   help="seconds to wait before retrying once after a Groq 429")
    p.add_argument("--out", type=Path, help="write a JSON report here (e.g. evals/results/run.json)")
    return p


def _groq_credentials(env: Mapping[str, str]) -> tuple[str | None, str | None]:
    """GROQ_* from the environment, else from backend/.env. Nothing else is read."""
    key, model = env.get("GROQ_API_KEY"), env.get("GROQ_MODEL")
    env_file = BACKEND_DIR / ".env"
    if (not key or not model) and env_file.exists():
        from dotenv import dotenv_values

        values = dotenv_values(env_file)
        key = key or values.get("GROQ_API_KEY")
        model = model or values.get("GROQ_MODEL")
    return key, model


def _make_settings(url: str, args: argparse.Namespace, env: Mapping[str, str]):
    from app.config import Settings

    overrides: dict = {"database_url": url, "worker_enabled": False}
    key, model = _groq_credentials(env) if args.with_llm else (None, None)
    if key:
        overrides["groq_api_key"] = key
    if model:
        overrides["groq_model"] = model
    settings = Settings(_env_file=None, **overrides)  # _env_file=None: no .env DATABASE_URL
    update = {}
    if args.top_k is not None:
        update["top_k"] = args.top_k
    if args.threshold is not None:
        update["similarity_threshold"] = args.threshold
    return settings.model_copy(update=update) if update else settings


def _check_database(settings) -> str | None:
    """Return an error message if the local DB is unreachable or not migrated."""
    from sqlalchemy import inspect, text

    from app.db import get_engine

    engine = get_engine(settings.database_url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        return (f"Cannot connect to {describe_database_url(settings.database_url)} "
                f"({type(exc).__name__}). Start it: docker compose up -d (in backend/).")
    if not inspect(engine).has_table("chunks"):
        return "The local database has no tables yet. Run: alembic upgrade head (see evals/README.md)."
    return None


def ingest_corpus(settings, embeddings, data_dir: Path, reset: bool) -> list[str]:
    """Ingest every PDF in data_dir for the eval owner; returns the ready titles."""
    from sqlalchemy import select

    from app.db import get_session_factory
    from app.models import Document
    from app.services.ingestion import IngestionWorker, create_document_job, validate_pdf

    factory = get_session_factory(settings.database_url)
    if reset:
        with factory() as db:
            for doc in db.scalars(select(Document).where(Document.owner_id == EVAL_OWNER_ID)):
                db.delete(doc)
            db.commit()
    pdfs = sorted(data_dir.glob("*.pdf"))
    if not pdfs:
        raise RuntimeError(f"no PDFs found in {data_dir}")
    for pdf in pdfs:
        data = pdf.read_bytes()
        pages = validate_pdf(data, settings)
        with factory() as db:
            _doc, _job, duplicate = create_document_job(
                db, EVAL_OWNER_ID, pdf.name, data, pages, max_docs=100)
        print(f"  {pdf.name}: {pages} pages, "
              f"{'already ingested' if duplicate else 'queued'}")
    worker = IngestionWorker(settings, embeddings)
    started = time.monotonic()
    while worker.process_next_job():
        print(f"  ... ingestion job finished ({time.monotonic() - started:.0f}s)")
    with factory() as db:
        docs = list(db.scalars(select(Document).where(Document.owner_id == EVAL_OWNER_ID)))
    failed = [d.filename for d in docs if d.status != "ready"]
    if failed:
        raise RuntimeError(f"ingestion did not finish for: {failed}")
    return [d.title for d in docs]


def run_retrieval(db, embeddings, settings, questions) -> list[QuestionResult]:
    from app.services.rerank import get_reranker
    from app.services.retrieval import search_chunks

    results = []
    for q in questions:
        found = search_chunks(
            db, EVAL_OWNER_ID, embeddings.embed_query(q.question),
            top_k=settings.top_k, threshold=settings.similarity_threshold,
            query_text=q.question,
            candidate_k=settings.retrieval_candidates, rrf_k=settings.rrf_k,
            keyword_min_similarity=settings.keyword_min_similarity,
            keyword_min_coverage=settings.keyword_min_coverage,
            reranker=(
                get_reranker(settings.rerank_model, settings.fastembed_cache_path)
                if settings.rerank_enabled else None
            ),
            rerank_candidates=settings.rerank_candidates,
        )
        hits = [Hit(r.title, r.page, i) for i, r in enumerate(found, start=1)]
        results.append(QuestionResult(question=q, rank=first_match_rank(hits, q), retrieved=hits))
    return results


def run_llm(db, embeddings, settings, results: list[QuestionResult],
            sleep: float, retry_wait: float) -> None:
    from app.services.llm import GroqLLM, LLMError
    from app.services.rag import answer_question

    llm = GroqLLM(api_key=settings.groq_api_key, model=settings.groq_model)
    for position, r in enumerate(results):
        if position:
            time.sleep(sleep)  # stay under Groq's free-tier requests/minute
        for attempt in (1, 2):
            try:
                out = answer_question(db, embeddings, llm, settings, EVAL_OWNER_ID,
                                      r.question.question, [])
                break
            except LLMError as exc:
                if exc.status_code == 429 and attempt == 1:
                    print(f"  Groq rate limit; waiting {retry_wait:.0f}s then retrying once")
                    time.sleep(retry_wait)
                    continue
                r.error = str(exc)
                out = None
                break
        if out is None:
            continue
        r.grounded = bool(out["grounded"])
        r.answer = out["answer"]
        if r.grounded:
            cites = [Hit(c.title, c.page, c.index) for c in out["citations"]]
            r.citation = score_citations(out["answer"], cites, r.question)


def _print_results(results: list[QuestionResult]) -> None:
    for r in results:
        status = f"rank {r.rank}" if r.rank else "MISS"
        line = f"  [{status:>7}] {r.question.id:<8} {r.question.kind:<10} {r.question.question[:70]}"
        if r.rank is None:
            tops = ", ".join(f"p{h.page}" for h in r.retrieved[:3]) or "nothing above threshold"
            line += f"\n             expected p{list(r.question.expected_pages)}, got: {tops}"
        if r.citation is not None and not r.citation.any_correct:
            line += f"\n             citations: cited={list(r.citation.cited)} invalid={list(r.citation.invalid)}"
        if r.error:
            line += f"\n             error: {r.error}"
        print(line)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        url = resolve_database_url(args.database_url, os.environ)
        questions = load_questions(args.questions)
    except ValueError as exc:
        print(f"Refusing to run: {exc}", file=sys.stderr)
        return 2
    settings = _make_settings(url, args, os.environ)
    if args.with_llm and not settings.groq_api_key:
        print("--with-llm needs GROQ_API_KEY (environment or backend/.env).", file=sys.stderr)
        return 2
    print(f"Database: {describe_database_url(url)} (local)   owner: {EVAL_OWNER_ID}")
    problem = _check_database(settings)
    if problem:
        print(problem, file=sys.stderr)
        return 2

    from app.db import get_session_factory
    from app.services.embeddings import FastEmbedEmbeddings

    embeddings = FastEmbedEmbeddings(
        model_name=settings.embedding_model, cache_path=settings.fastembed_cache_path,
        batch_size=settings.embed_batch_size,
    )
    print("Ingesting PDFs (first run downloads the embedding model, ~90 MB):")
    titles = ingest_corpus(settings, embeddings, args.data, args.reset)
    known = {t.casefold() for t in titles}
    unknown = sorted({q.expected_title for q in questions if q.expected_title.casefold() not in known})
    if unknown:
        print(f"Questions refer to documents that were not ingested: {unknown}", file=sys.stderr)
        return 2

    print(f"\nRetrieval: top_k={settings.top_k} threshold={settings.similarity_threshold}")
    with get_session_factory(settings.database_url)() as db:
        results = run_retrieval(db, embeddings, settings, questions)
        if args.with_llm:
            print(f"Answering with {settings.groq_model} (sleep {args.sleep}s between calls)")
            run_llm(db, embeddings, settings, results, args.sleep, args.retry_wait)

    print()
    _print_results(results)
    ks = tuple(k for k in (1, 3, 5) if k <= settings.top_k) or (settings.top_k,)
    summary = summarize(results, ks=ks)
    print("\n" + format_summary(summary))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "database": describe_database_url(url),
            "top_k": settings.top_k,
            "threshold": settings.similarity_threshold,
            "with_llm": args.with_llm,
            "summary": summary,
            "results": [dataclasses.asdict(r) for r in results],
        }
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nReport written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
