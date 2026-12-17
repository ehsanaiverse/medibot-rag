"""Eval set + pure metric functions + local-database guard (no DB, no network)."""

import json
import re
from pathlib import Path

import pytest

from evals.metrics import (
    CitationScore,
    Hit,
    Question,
    QuestionResult,
    cited_numbers,
    first_match_rank,
    format_summary,
    hit_rate,
    load_questions,
    mean_reciprocal_rank,
    score_citations,
    summarize,
)
from evals.run_eval import DEFAULT_LOCAL_DATABASE_URL, resolve_database_url
from evals.safety import describe_database_url, ensure_local_database_url

EVALS = Path(__file__).resolve().parent.parent / "evals"
TITLE = "nhlbi dash eating plan"


def _q(qid="q1", pages=(7,), kind="lookup", title=TITLE) -> Question:
    return Question(id=qid, kind=kind, question="?", expected_title=title,
                    expected_pages=tuple(pages), evidence="x")


# --- the shipped question set -------------------------------------------

@pytest.fixture(scope="module")
def corpus():
    """{title: {page: normalised text}} for every PDF in evals/data."""
    from app.services.ingestion import parse_pdf_pages, title_from_filename

    out = {}
    for pdf in sorted((EVALS / "data").glob("*.pdf")):
        pages = parse_pdf_pages(pdf.read_bytes())
        out[title_from_filename(pdf.name).lower()] = {
            n: " ".join(text.lower().split()) for n, text in pages
        }
    return out


def test_shipped_questions_load_and_are_varied():
    questions = load_questions(EVALS / "questions.jsonl")
    assert 20 <= len(questions) <= 25
    assert {q.kind for q in questions} == {"lookup", "paraphrase", "term"}


def test_shipped_questions_point_at_real_pdf_pages(corpus):
    assert len(corpus) >= 1
    for q in load_questions(EVALS / "questions.jsonl"):
        assert q.expected_title.lower() in corpus, f"{q.id}: unknown title"
        pages = corpus[q.expected_title.lower()]
        evidence = " ".join(q.evidence.lower().split())
        assert any(evidence in pages.get(p, "") for p in q.expected_pages), (
            f"{q.id}: evidence {q.evidence!r} not found on pages {q.expected_pages}"
        )


# --- load_questions ---------------------------------------------------------

def _write(tmp_path, *rows) -> Path:
    path = tmp_path / "q.jsonl"
    path.write_text("\n".join(json.dumps(r) if isinstance(r, dict) else r for r in rows),
                    encoding="utf-8")
    return path


def _row(**over):
    row = {"id": "a", "kind": "lookup", "question": "Q?", "expected_title": "T",
           "expected_pages": [1], "evidence": "e"}
    row.update(over)
    return row


def test_load_questions_accepts_valid_rows_and_blank_lines(tmp_path):
    path = _write(tmp_path, _row(), "", _row(id="b", expected_pages=[2, 3]))
    questions = load_questions(path)
    assert [q.id for q in questions] == ["a", "b"]
    assert questions[1].expected_pages == (2, 3)


@pytest.mark.parametrize("bad", [
    {"kind": "weird"},
    {"expected_pages": []},
    {"expected_pages": [0]},
    {"expected_pages": ["1"]},
    {"question": ""},
])
def test_load_questions_rejects_bad_rows(tmp_path, bad):
    with pytest.raises(ValueError, match="line 1"):
        load_questions(_write(tmp_path, _row(**bad)))


def test_load_questions_rejects_missing_field_bad_json_and_duplicates(tmp_path):
    row = _row()
    del row["evidence"]
    with pytest.raises(ValueError, match="evidence"):
        load_questions(_write(tmp_path, row))
    with pytest.raises(ValueError, match="line 1"):
        load_questions(_write(tmp_path, "{not json"))
    with pytest.raises(ValueError, match="duplicate"):
        load_questions(_write(tmp_path, _row(), _row()))


# --- retrieval metrics ------------------------------------------------------

def test_first_match_rank_is_one_based_and_checks_title_and_page():
    hits = [Hit("Other Doc", 7), Hit(TITLE, 9), Hit(TITLE.upper(), 7)]
    assert first_match_rank(hits, _q(pages=(7,))) == 3  # title match is case-insensitive
    assert first_match_rank(hits, _q(pages=(9,))) == 2
    assert first_match_rank(hits, _q(pages=(1,))) is None  # right doc, wrong page
    assert first_match_rank([], _q()) is None


def test_hit_rate_and_mrr():
    ranks = [1, 3, None, 5, 2]
    assert hit_rate(ranks, 1) == pytest.approx(1 / 5)
    assert hit_rate(ranks, 3) == pytest.approx(3 / 5)
    assert hit_rate(ranks, 5) == pytest.approx(4 / 5)
    assert mean_reciprocal_rank(ranks) == pytest.approx((1 + 1 / 3 + 0 + 1 / 5 + 1 / 2) / 5)
    assert hit_rate([], 5) == 0.0 and mean_reciprocal_rank([]) == 0.0


# --- citation metrics -------------------------------------------------------

@pytest.mark.parametrize("answer, expected", [
    ("Salt is limited [1].", [1]),
    ("See [1][2] and [2] again", [1, 2]),
    ("Both agree [1, 3].", [1, 3]),
    ("No citations here.", []),
    ("Not a citation [a] or (1).", []),
    ("Out of range [0] and [12]", [0, 12]),
])
def test_cited_numbers(answer, expected):
    assert cited_numbers(answer) == expected


def test_score_citations_all_correct():
    cites = [Hit(TITLE, 7, 1), Hit("Other", 3, 2)]
    score = score_citations("Answer [1].", cites, _q(pages=(7,)))
    assert score == CitationScore(cited=(1,), invalid=(), correct=(1,))
    assert score.has_citation and score.all_valid and score.any_correct
    assert score.precision == 1.0


def test_score_citations_mixed_and_invalid_numbers():
    cites = [Hit(TITLE, 7, 1), Hit("Other", 3, 2)]
    score = score_citations("A [1] and B [2] and C [5].", cites, _q(pages=(7,)))
    assert score.cited == (1, 2, 5)
    assert score.invalid == (5,)
    assert score.correct == (1,)
    assert not score.all_valid and score.any_correct
    assert score.precision == pytest.approx(1 / 2)  # 1 of the 2 valid cites is right


def test_score_citations_none_cited_or_none_correct():
    cites = [Hit("Other", 3, 1)]
    none = score_citations("No cites.", cites, _q())
    assert not none.has_citation and not none.any_correct and none.precision is None
    wrong = score_citations("Wrong [1].", cites, _q())
    assert wrong.has_citation and wrong.all_valid and not wrong.any_correct
    assert wrong.precision == 0.0


def test_score_citations_matches_by_index_not_position():
    # A filtered citation list may keep original numbers: [1] absent, [3] present.
    cites = [Hit(TITLE, 7, 3)]
    score = score_citations("Fact [3].", cites, _q(pages=(7,)))
    assert score.all_valid and score.any_correct
    assert not score_citations("Fact [1].", cites, _q(pages=(7,))).all_valid


# --- summary ------------------------------------------------------------------

def _result(qid, kind, rank, *, retrieved=1, score=None, grounded=None, error=None):
    return QuestionResult(
        question=_q(qid, kind=kind), rank=rank,
        retrieved=[Hit(TITLE, 7, i + 1) for i in range(retrieved)],
        grounded=grounded, answer="x" if score else None, citation=score, error=error,
    )


def test_summarize_retrieval_only():
    results = [
        _result("a", "lookup", 1),
        _result("b", "lookup", 4),
        _result("c", "term", None, retrieved=0),  # nothing passed the threshold
        _result("d", "term", None),
    ]
    s = summarize(results, ks=(1, 3, 5))
    assert s["questions"] == 4
    assert s["retrieval"]["hit@1"] == 0.25
    assert s["retrieval"]["hit@3"] == 0.25
    assert s["retrieval"]["hit@5"] == 0.5
    assert s["retrieval"]["mrr"] == pytest.approx((1 + 1 / 4) / 4)
    assert s["retrieval"]["no_match"] == 1
    assert s["by_kind"]["lookup"] == {"n": 2, "hit@5": 1.0}
    assert s["by_kind"]["term"] == {"n": 2, "hit@5": 0.0}
    assert s["citations"] is None


def test_summarize_citations_counts_only_grounded_answers():
    good = CitationScore(cited=(1,), invalid=(), correct=(1,))
    bad = CitationScore(cited=(1, 9), invalid=(9,), correct=())
    uncited = CitationScore(cited=(), invalid=(), correct=())
    results = [
        _result("a", "lookup", 1, score=good, grounded=True),
        _result("b", "lookup", 1, score=bad, grounded=True),
        _result("c", "lookup", 1, score=uncited, grounded=True),
        _result("d", "lookup", None, grounded=False),  # LLM refused / no match
        _result("e", "lookup", 1, error="rate limited"),
    ]
    c = summarize(results, ks=(5,))["citations"]
    assert c["grounded"] == 3 and c["not_grounded"] == 1 and c["errors"] == 1
    assert c["with_citation_rate"] == pytest.approx(2 / 3)
    assert c["valid_rate"] == pytest.approx(1 / 3)   # only "good" cites and has none invalid
    assert c["correct_rate"] == pytest.approx(1 / 3)
    assert c["mean_precision"] == pytest.approx((1.0 + 0.0) / 2)  # over answers with a valid cite


def test_format_summary_mentions_every_metric():
    results = [_result("a", "lookup", 1, score=CitationScore((1,), (), (1,)), grounded=True)]
    text = format_summary(summarize(results, ks=(1, 5)))
    for needle in ("hit@1", "hit@5", "mrr", "lookup", "correct_rate", "valid_rate"):
        assert needle in text


# --- safety guard & database url ----------------------------------------------

@pytest.mark.parametrize("url", [
    "postgresql+psycopg://medibot:medibot@localhost:5432/medibot",
    "postgresql://medibot:medibot@127.0.0.1:5432/medibot",
    "postgresql+psycopg://medibot:medibot@[::1]:5432/medibot",
])
def test_guard_accepts_local_postgres(url):
    assert ensure_local_database_url(url) == url


@pytest.mark.parametrize("url", [
    "postgresql://u:p@ep-cool-123.us-east-2.aws.neon.tech/db?sslmode=require",
    "postgresql://u:p@localhost.evil.example/db",
    "postgresql://u:p@db.internal:5432/medibot",
    "postgresql://u:p@/medibot",  # unix socket / no host
    "postgresql+psycopg://u:p@localhost/db?host=ep-cool-123.neon.tech",  # query host wins in libpq
    "postgresql+psycopg://u:p@localhost/db?hostaddr=203.0.113.9",
    "postgresql+psycopg://u:p@localhost/db?service=prod",
    "sqlite:///./medibot.db",
    "mysql://u:p@localhost/db",
    "not a url",
    "",
])
def test_guard_refuses_everything_else(url):
    with pytest.raises(ValueError):
        ensure_local_database_url(url)


def test_describe_database_url_hides_the_password():
    text = describe_database_url("postgresql://medibot:secret@localhost:5432/medibot")
    assert "secret" not in text and "localhost" in text and "medibot" in text


def test_resolve_database_url_precedence_and_ignores_database_url_env():
    env = {"DATABASE_URL": "postgresql://u:p@ep-x.neon.tech/db",
           "EVAL_DATABASE_URL": "postgresql://a:b@localhost:5433/other"}
    assert resolve_database_url("postgresql://x:y@127.0.0.1/z", env) == "postgresql://x:y@127.0.0.1/z"
    assert resolve_database_url(None, env) == "postgresql://a:b@localhost:5433/other"
    assert resolve_database_url(None, {"DATABASE_URL": "postgresql://u:p@neon.tech/db"}) \
        == DEFAULT_LOCAL_DATABASE_URL
    assert re.search(r"@localhost:5432/medibot$", DEFAULT_LOCAL_DATABASE_URL)
    # a non-local value is refused at resolve time, whichever source it came from
    with pytest.raises(ValueError):
        resolve_database_url("postgresql://u:p@ep-x.neon.tech/db", {})
    with pytest.raises(ValueError):
        resolve_database_url(None, {"EVAL_DATABASE_URL": "postgresql://u:p@ep-x.neon.tech/db"})
