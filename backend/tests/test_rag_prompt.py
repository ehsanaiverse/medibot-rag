from app.schemas import HistoryMessage
from app.services.rag import (
    build_citations,
    build_messages,
    detect_emergency,
    truncate_history,
)
from app.services.retrieval import RetrievedChunk


def _retrieved():
    return [
        RetrievedChunk("doc1", "Diabetes Guide", "diabetes.pdf", 2,
                       "Diabetes affects blood sugar.", 0.91),
        RetrievedChunk("doc1", "Diabetes Guide", "diabetes.pdf", 5,
                       "Insulin helps control glucose.", 0.83),
    ]


def test_citations_are_numbered_to_match_prompt():
    citations = build_citations(_retrieved())
    assert [c.index for c in citations] == [1, 2]
    assert citations[0].page == 2
    messages = build_messages("What is diabetes?", [], _retrieved())
    user = messages[-1]["content"]
    assert "[1] (Source: Diabetes Guide, page 2)" in user
    assert "[2] (Source: Diabetes Guide, page 5)" in user
    system = messages[0]["content"]
    assert "ONLY from the numbered context" in system
    assert "definitive diagnosis" in system


def test_history_is_truncated():
    history = [HistoryMessage(role="user", content=f"msg {i} " + "x" * 2000)
               for i in range(10)]
    truncated = truncate_history(history)
    assert len(truncated) == 6
    assert all(len(m["content"]) <= 1000 for m in truncated)
    assert truncated[-1]["content"].startswith("msg 9")


def test_emergency_detection():
    assert detect_emergency("I have severe chest pain")
    assert detect_emergency("he is unconscious and not breathing")
    assert not detect_emergency("What are symptoms of diabetes?")
