"""Pure eval logic: question loading, retrieval and citation metrics, summary.

No database, network or model imports here, so everything is unit-testable.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

KINDS = ("lookup", "paraphrase", "term")
_CITATION_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


@dataclass(frozen=True)
class Question:
    id: str
    kind: str  # lookup | paraphrase | term
    question: str
    expected_title: str
    expected_pages: tuple[int, ...]  # 1-based PDF pages that contain the answer
    evidence: str  # short verbatim phrase from the source, used to verify the page labels


@dataclass(frozen=True)
class Hit:
    """A retrieved chunk or a returned citation."""

    title: str
    page: int
    index: int | None = None  # the [n] number; defaults to list position + 1


@dataclass(frozen=True)
class CitationScore:
    cited: tuple[int, ...]  # every distinct [n] in the answer, in order
    invalid: tuple[int, ...]  # cited numbers with no matching citation
    correct: tuple[int, ...]  # cited numbers pointing at the expected doc/page

    @property
    def has_citation(self) -> bool:
        return bool(self.cited)

    @property
    def all_valid(self) -> bool:
        return not self.invalid

    @property
    def any_correct(self) -> bool:
        return bool(self.correct)

    @property
    def precision(self) -> float | None:
        valid = len(self.cited) - len(self.invalid)
        return len(self.correct) / valid if valid else None


@dataclass
class QuestionResult:
    question: Question
    rank: int | None  # 1-based rank of the first matching chunk, None = miss
    retrieved: list[Hit]
    grounded: bool | None = None  # None = the LLM was not run
    answer: str | None = None
    citation: CitationScore | None = None
    error: str | None = None


# --- questions -------------------------------------------------------------

def load_questions(path: str | Path) -> list[Question]:
    path = Path(path)
    questions: list[Question] = []
    seen: set[str] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        where = f"{path.name} line {number}"
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{where}: invalid JSON ({exc.msg})") from exc
        if not isinstance(row, dict):
            raise ValueError(f"{where}: expected a JSON object")
        for key in ("id", "kind", "question", "expected_title", "expected_pages", "evidence"):
            if key not in row:
                raise ValueError(f"{where}: missing field {key!r}")
        for key in ("id", "question", "expected_title", "evidence"):
            if not isinstance(row[key], str) or not row[key].strip():
                raise ValueError(f"{where}: {key!r} must be a non-empty string")
        if row["kind"] not in KINDS:
            raise ValueError(f"{where}: kind must be one of {KINDS}")
        pages = row["expected_pages"]
        if (not isinstance(pages, list) or not pages
                or not all(isinstance(p, int) and not isinstance(p, bool) and p >= 1
                           for p in pages)):
            raise ValueError(f"{where}: expected_pages must be a non-empty list of ints >= 1")
        if row["id"] in seen:
            raise ValueError(f"{where}: duplicate id {row['id']!r}")
        seen.add(row["id"])
        questions.append(Question(
            id=row["id"], kind=row["kind"], question=row["question"],
            expected_title=row["expected_title"], expected_pages=tuple(pages),
            evidence=row["evidence"],
        ))
    return questions


# --- retrieval ---------------------------------------------------------------

def _matches(hit: Hit, question: Question) -> bool:
    return (hit.title.casefold() == question.expected_title.casefold()
            and hit.page in question.expected_pages)


def first_match_rank(hits: list[Hit], question: Question) -> int | None:
    for rank, hit in enumerate(hits, start=1):
        if _matches(hit, question):
            return rank
    return None


def hit_rate(ranks: list[int | None], k: int) -> float:
    if not ranks:
        return 0.0
    return sum(1 for r in ranks if r is not None and r <= k) / len(ranks)


def mean_reciprocal_rank(ranks: list[int | None]) -> float:
    if not ranks:
        return 0.0
    return sum(1 / r for r in ranks if r) / len(ranks)


# --- citations -----------------------------------------------------------------

def cited_numbers(answer: str) -> list[int]:
    """Distinct [n] markers in order of appearance; handles [1], [1][2] and [1, 2]."""
    numbers: list[int] = []
    for match in _CITATION_RE.finditer(answer or ""):
        for part in match.group(1).split(","):
            number = int(part)
            if number not in numbers:
                numbers.append(number)
    return numbers


def score_citations(answer: str, citations: list[Hit], question: Question) -> CitationScore:
    by_index = {(c.index if c.index is not None else pos): c
                for pos, c in enumerate(citations, start=1)}
    cited = cited_numbers(answer)
    return CitationScore(
        cited=tuple(cited),
        invalid=tuple(n for n in cited if n not in by_index),
        correct=tuple(n for n in cited if n in by_index and _matches(by_index[n], question)),
    )


# --- summary ---------------------------------------------------------------------

def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def summarize(results: list[QuestionResult], ks: tuple[int, ...] = (1, 3, 5)) -> dict:
    ranks = [r.rank for r in results]
    top = max(ks)
    retrieval = {f"hit@{k}": hit_rate(ranks, k) for k in ks}
    retrieval["mrr"] = mean_reciprocal_rank(ranks)
    retrieval["no_match"] = sum(1 for r in results if not r.retrieved)

    by_kind: dict[str, dict] = {}
    for kind in KINDS:
        subset = [r.rank for r in results if r.question.kind == kind]
        if subset:
            by_kind[kind] = {"n": len(subset), f"hit@{top}": hit_rate(subset, top)}

    citations = None
    if any(r.grounded is not None or r.error for r in results):
        grounded = [r for r in results if r.grounded and r.citation is not None]
        scores = [r.citation for r in grounded]
        precisions = [s.precision for s in scores if s.precision is not None]
        citations = {
            "grounded": len(grounded),
            "not_grounded": sum(1 for r in results if r.grounded is False),
            "errors": sum(1 for r in results if r.error),
            "with_citation_rate": _mean([float(s.has_citation) for s in scores]),
            "valid_rate": _mean([float(s.has_citation and s.all_valid) for s in scores]),
            "correct_rate": _mean([float(s.any_correct) for s in scores]),
            "mean_precision": _mean(precisions) if precisions else None,
        }
    return {"questions": len(results), "retrieval": retrieval,
            "by_kind": by_kind, "citations": citations}


def format_summary(summary: dict) -> str:
    lines = [f"Questions: {summary['questions']}", "", "Retrieval"]
    for key, value in summary["retrieval"].items():
        lines.append(f"  {key:<10} {value}" if key == "no_match" else f"  {key:<10} {value:.3f}")
    lines.append("")
    lines.append("By question kind")
    for kind, row in summary["by_kind"].items():
        extra = "  ".join(f"{k}={v:.3f}" for k, v in row.items() if k != "n")
        lines.append(f"  {kind:<11} n={row['n']:<3} {extra}")
    cites = summary["citations"]
    if cites is not None:
        lines += ["", "Citations (LLM answers)",
                  f"  grounded={cites['grounded']}  not_grounded={cites['not_grounded']}  "
                  f"errors={cites['errors']}"]
        for key in ("with_citation_rate", "valid_rate", "correct_rate"):
            lines.append(f"  {key:<20} {cites[key]:.3f}")
        precision = cites["mean_precision"]
        lines.append(f"  {'mean_precision':<20} "
                     f"{'n/a' if precision is None else format(precision, '.3f')}")
    return "\n".join(lines)
