import pytest

from app.services.smalltalk import classify_smalltalk, no_match_reply, smalltalk_reply, UserDocs
from tests.conftest import HEADERS_A, USER_A, seed_ready_document


@pytest.mark.parametrize("text,kind", [
    ("hello", "greeting"), ("Hello!!", "greeting"), ("hi there", "greeting"),
    ("hey, how are you?", "greeting"), ("Assalam o alaikum", "greeting"),
    ("thanks", "thanks"), ("Thank you so much!", "thanks"), ("shukriya", "thanks"),
    ("bye", "bye"), ("ok", "ack"),
    ("what can you do?", "about"), ("who are you", "about"), ("help", "about"),
    ("hello, what can you do", "about"),
])
def test_small_talk_detected(text, kind):
    assert classify_smalltalk(text) == kind


@pytest.mark.parametrize("text", [
    "hello, what is diabetes?", "What is diabetes?", "thanks but what about asthma",
    "help me understand insulin dosing", "", "   ", "ok so what are the symptoms",
])
def test_real_questions_are_not_small_talk(text):
    assert classify_smalltalk(text) is None


def test_templates_depend_on_user_state():
    none = UserDocs()
    assert "paperclip" in smalltalk_reply("greeting", none)
    assert "still being indexed" in smalltalk_reply("greeting", UserDocs(pending_count=1))
    ready = UserDocs(ready_titles=["A", "B", "C", "D"])
    text = smalltalk_reply("greeting", ready)
    assert '"A", "B" and "C"' not in text and '"A", "B", "C" and 1 more' in text
    assert "haven't uploaded" in no_match_reply(none)
    assert '"A"' in no_match_reply(UserDocs(ready_titles=["A"]))


def _chat(client, text, headers=HEADERS_A):
    return client.post("/api/chat", json={"message": text}, headers=headers).json()


def test_hello_without_documents(client_bundle):
    client, _s, _e, llm = client_bundle
    body = _chat(client, "hello")
    assert body["kind"] == "smalltalk" and body["grounded"] is False
    assert body["citations"] == [] and "paperclip" in body["answer"]
    assert llm.calls == []


def test_hello_with_documents_mentions_titles(client_bundle):
    client, settings, _e, llm = client_bundle
    seed_ready_document(settings, owner_id=USER_A)
    body = _chat(client, "hi")
    assert body["kind"] == "smalltalk" and '"Diabetes Guide"' in body["answer"]
    assert llm.calls == []


def test_greeting_plus_question_still_uses_retrieval(client_bundle):
    client, settings, _e, _llm = client_bundle
    seed_ready_document(settings, owner_id=USER_A)
    body = _chat(client, "hello, what is diabetes?")
    assert body["kind"] == "grounded" and body["grounded"] is True


def test_no_match_is_friendly_and_names_documents(client_bundle):
    client, settings, _e, llm = client_bundle
    seed_ready_document(settings, owner_id=USER_A)
    body = _chat(client, "Tell me about migraines")
    assert body["kind"] == "no_match" and body["grounded"] is False
    assert '"Diabetes Guide"' in body["answer"] and "rephras" in body["answer"]
    assert llm.calls == []


def test_emergency_beats_small_talk(client_bundle):
    client, _s, _e, _l = client_bundle
    body = _chat(client, "I have chest pain")
    assert body["kind"] == "no_match" and "emergency" in body["answer"].lower()


def test_stream_small_talk_events(client_bundle):
    import json
    client, _s, _e, llm = client_bundle
    with client.stream("POST", "/api/chat/stream", json={"message": "thanks"},
                       headers=HEADERS_A) as r:
        events = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]
    assert events[0]["kind"] == "smalltalk" and events[0]["citations"] == []
    assert "welcome" in events[1]["content"].lower() and events[-1]["type"] == "done"
    assert llm.calls == []
