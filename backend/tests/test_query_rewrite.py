"""Phase 4: follow-up detection, search-query expansion, retry forms."""

from app.schemas import HistoryMessage
from app.services.query_rewrite import (
    build_search_query,
    is_follow_up,
    retry_queries,
)

HISTORY = [
    HistoryMessage(role="user", content="What is the metformin dose target?"),
    HistoryMessage(role="assistant", content="850 mg twice daily [1]."),
]


def test_follow_up_detection_english_and_roman_urdu():
    assert is_follow_up("And how often should it be taken?")
    assert is_follow_up("aur is ki dose kitni hai?")
    assert is_follow_up("yeh kab lena chahiye?")
    assert is_follow_up("dose?")
    assert not is_follow_up("What is the sodium limit in the DASH eating plan?")
    assert not is_follow_up("How many vegetable servings per day are recommended?")


def test_search_query_expands_only_follow_ups():
    expanded = build_search_query("aur is ko kab lena hai?", HISTORY)
    assert "metformin dose target" in expanded
    standalone = "What is the sodium limit in the DASH eating plan?"
    assert build_search_query(standalone, HISTORY) == standalone
    assert build_search_query("aur is ki dose?", []) == "aur is ki dose?"


def test_retry_queries_are_broader_and_deduped():
    retries = retry_queries("aur is ki dose?", HISTORY, "aur is ki dose?")
    assert retries and "metformin" in retries[0]
    assert len(retries) == len(set(retries))
    assert "aur is ki dose?" not in retries
