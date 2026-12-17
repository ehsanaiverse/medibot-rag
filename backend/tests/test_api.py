import json

from tests.conftest import (
    HEADERS_A, HEADERS_B, USER_A, USER_B, make_pdf_bytes, seed_ready_document,
)


def _upload(client, headers, pdf=None, name="guide.pdf"):
    pdf = pdf if pdf is not None else make_pdf_bytes()
    return client.post(
        "/api/documents", files={"file": (name, pdf, "application/pdf")},
        headers=headers,
    )


def test_health_and_ready(client_bundle):
    client, _settings, _emb, _llm = client_bundle
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "ok"


def test_user_id_required_and_validated(client_bundle):
    client, _s, _e, _l = client_bundle
    assert client.get("/api/documents").status_code == 400
    assert client.get("/api/documents", headers={"X-User-Id": "nope"}).status_code == 400
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 400
    assert _upload(client, {}).status_code == 400


def test_list_documents_scoped_to_owner(client_bundle):
    client, settings, _emb, _llm = client_bundle
    assert client.get("/api/documents", headers=HEADERS_A).json() == []
    seed_ready_document(settings, owner_id=USER_A)
    docs = client.get("/api/documents", headers=HEADERS_A).json()
    assert len(docs) == 1
    assert docs[0]["title"] == "Diabetes Guide"
    assert client.get("/api/documents", headers=HEADERS_B).json() == []


def test_upload_validation_duplicate_status_delete(client_bundle):
    client, _settings, _emb, _llm = client_bundle
    bad = _upload(client, HEADERS_A, pdf=b"not a pdf at all", name="notes.pdf")
    assert bad.status_code == 422

    pdf = make_pdf_bytes()
    ok = _upload(client, HEADERS_A, pdf=pdf)
    assert ok.status_code == 202
    body = ok.json()
    assert body["duplicate"] is False and body["status"] == "pending"

    again = _upload(client, HEADERS_A, pdf=pdf)
    assert again.json()["duplicate"] is True
    assert again.json()["document_id"] == body["document_id"]

    url = f"/api/documents/{body['document_id']}"
    status = client.get(url, headers=HEADERS_A)
    assert status.status_code == 200
    assert status.json()["latest_job"]["status"] == "pending"
    assert client.delete(url, headers=HEADERS_A).json()["deleted"] is True
    assert client.get(url, headers=HEADERS_A).status_code == 404


def test_dedupe_is_per_user(client_bundle):
    client, _s, _e, _l = client_bundle
    pdf = make_pdf_bytes()
    a = _upload(client, HEADERS_A, pdf=pdf).json()
    b = _upload(client, HEADERS_B, pdf=pdf)
    assert b.status_code == 202
    assert b.json()["duplicate"] is False
    assert b.json()["document_id"] != a["document_id"]


def test_other_users_document_is_404_for_status_and_delete(client_bundle):
    client, _s, _e, _l = client_bundle
    doc_id = _upload(client, HEADERS_A).json()["document_id"]
    url = f"/api/documents/{doc_id}"
    assert client.get(url, headers=HEADERS_B).status_code == 404
    assert client.delete(url, headers=HEADERS_B).status_code == 404
    assert client.get(url, headers=HEADERS_A).status_code == 200  # still there


def test_document_limit_per_user(make_client):
    client, _s, _e, _l = make_client(max_docs_per_user=2, upload_rate_limit=50)
    for pages in (1, 2):
        assert _upload(client, HEADERS_A, pdf=make_pdf_bytes(pages)).status_code == 202
    over = _upload(client, HEADERS_A, pdf=make_pdf_bytes(3))
    assert over.status_code == 409
    # A duplicate of an existing doc is not "new", and other users are unaffected.
    assert _upload(client, HEADERS_A, pdf=make_pdf_bytes(1)).json()["duplicate"] is True
    assert _upload(client, HEADERS_B, pdf=make_pdf_bytes(3)).status_code == 202
    # Deleting frees a slot.
    first = client.get("/api/documents", headers=HEADERS_A).json()[0]["id"]
    client.delete(f"/api/documents/{first}", headers=HEADERS_A)
    assert _upload(client, HEADERS_A, pdf=make_pdf_bytes(3)).status_code == 202


def test_upload_rate_limit_per_ip(make_client):
    client, _s, _e, _l = make_client(upload_rate_limit=2, max_docs_per_user=50)
    assert _upload(client, HEADERS_A, pdf=make_pdf_bytes(1)).status_code == 202
    assert _upload(client, HEADERS_B, pdf=make_pdf_bytes(2)).status_code == 202
    assert _upload(client, HEADERS_A, pdf=make_pdf_bytes(3)).status_code == 429


def test_admin_routes_are_gone(client_bundle):
    client, _s, _e, _l = client_bundle
    assert client.post(
        "/api/admin/documents",
        files={"file": ("g.pdf", make_pdf_bytes(), "application/pdf")},
    ).status_code == 404


def test_upload_oversize_rejected(make_client):
    client, _settings, _emb, _llm = make_client(max_upload_mb=0)
    assert _upload(client, HEADERS_A).status_code == 413


def test_chat_no_context_never_calls_llm(client_bundle):
    client, _settings, _emb, fake_llm = client_bundle
    response = client.post("/api/chat", json={"message": "What is diabetes?"},
                           headers=HEADERS_A)
    assert response.status_code == 200
    body = response.json()
    assert body["grounded"] is False
    assert body["citations"] == []
    assert "don't have enough information" in body["answer"]
    assert fake_llm.calls == []


def test_chat_emergency_without_context(client_bundle):
    client, _settings, _emb, fake_llm = client_bundle
    response = client.post("/api/chat", json={"message": "I have chest pain"},
                           headers=HEADERS_A)
    assert "emergency" in response.json()["answer"].lower()
    assert fake_llm.calls == []


def test_chat_happy_path_with_citations(client_bundle):
    client, settings, _emb, fake_llm = client_bundle
    seed_ready_document(settings, owner_id=USER_A)
    response = client.post(
        "/api/chat",
        json={"message": "What is diabetes?",
              "history": [{"role": "user", "content": "Hello"}]},
        headers=HEADERS_A,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["grounded"] is True
    assert "[1]" in body["answer"]
    assert body["citations"][0]["page"] == 2
    assert body["citations"][0]["title"] == "Diabetes Guide"
    assert "not a substitute" in body["disclaimer"]
    assert len(fake_llm.calls) == 1


def test_chat_cannot_retrieve_other_users_documents(client_bundle):
    client, settings, _emb, fake_llm = client_bundle
    seed_ready_document(settings, owner_id=USER_A)
    response = client.post("/api/chat", json={"message": "What is diabetes?"},
                           headers=HEADERS_B)
    assert response.json()["grounded"] is False
    assert response.json()["citations"] == []
    assert fake_llm.calls == []


def test_chat_stream_events(client_bundle):
    client, settings, _emb, _llm = client_bundle
    seed_ready_document(settings, owner_id=USER_A)
    with client.stream("POST", "/api/chat/stream",
                       json={"message": "What is diabetes?"},
                       headers=HEADERS_A) as response:
        assert response.status_code == 200
        events = [
            json.loads(line[len("data: "):])
            for line in response.iter_lines()
            if line.startswith("data: ")
        ]
    assert events[0]["type"] == "citations"
    assert events[0]["citations"][0]["index"] == 1
    tokens = "".join(e["content"] for e in events if e["type"] == "token")
    assert "[1]" in tokens
    assert events[-1]["type"] == "done"


def test_chat_stream_isolated_per_user(client_bundle):
    client, settings, _emb, _llm = client_bundle
    seed_ready_document(settings, owner_id=USER_A)
    with client.stream("POST", "/api/chat/stream",
                       json={"message": "What is diabetes?"},
                       headers=HEADERS_B) as response:
        events = [json.loads(l[6:]) for l in response.iter_lines() if l.startswith("data: ")]
    assert events[0]["citations"] == [] and events[0]["grounded"] is False


def test_chat_rate_limit(make_client):
    client, _settings, _emb, _llm = make_client(chat_rate_limit=2)
    for _ in range(2):
        assert client.post("/api/chat", json={"message": "hi"},
                           headers=HEADERS_A).status_code == 200
    assert client.post("/api/chat", json={"message": "hi"},
                       headers=HEADERS_A).status_code == 429


def test_status_endpoint_returns_stage_and_progress(client_bundle):
    client, _s, _e, _l = client_bundle
    doc_id = _upload(client, HEADERS_A).json()["document_id"]
    job = client.get(f"/api/documents/{doc_id}", headers=HEADERS_A).json()["latest_job"]
    assert job["stage"] == "queued" and job["progress"] == 0


def test_status_polling_is_not_rate_limited(make_client):
    # Upload limit of 1/hour and a tiny chat limit must not affect polling.
    client, _s, _e, _l = make_client(upload_rate_limit=1, chat_rate_limit=1)
    doc_id = _upload(client, HEADERS_A).json()["document_id"]
    for _ in range(60):
        assert client.get(f"/api/documents/{doc_id}", headers=HEADERS_A).status_code == 200
        assert client.get("/api/documents", headers=HEADERS_A).status_code == 200


def test_deleting_a_failed_document_frees_its_slot_and_bytes(make_client):
    from app.db import get_session_factory
    from app.models import Document, IngestionJob
    client, settings, _e, _l = make_client(max_docs_per_user=1, upload_rate_limit=50)
    doc_id = _upload(client, HEADERS_A).json()["document_id"]
    with get_session_factory(settings.database_url)() as db:
        db.get(Document, doc_id).status = "failed"
        db.commit()
    assert _upload(client, HEADERS_A, pdf=make_pdf_bytes(2)).status_code == 409  # cap holds
    assert client.delete(f"/api/documents/{doc_id}", headers=HEADERS_A).status_code == 200
    with get_session_factory(settings.database_url)() as db:
        assert db.query(IngestionJob).filter_by(document_id=doc_id).count() == 0
    assert _upload(client, HEADERS_A, pdf=make_pdf_bytes(2)).status_code == 202
