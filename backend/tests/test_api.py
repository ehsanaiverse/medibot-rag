import json

from tests.conftest import ADMIN_TOKEN, make_pdf_bytes, seed_ready_document

ADMIN = {"X-Admin-Token": ADMIN_TOKEN}


def test_health_and_ready(client_bundle):
    client, _settings, _emb, _llm = client_bundle
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "ok"


def test_public_documents_only_ready(client_bundle):
    client, settings, _emb, _llm = client_bundle
    assert client.get("/api/documents").json() == []
    seed_ready_document(settings)
    docs = client.get("/api/documents").json()
    assert len(docs) == 1
    assert docs[0]["title"] == "Diabetes Guide"
    assert docs[0]["status"] == "ready"


def test_admin_guard(client_bundle):
    client, _settings, _emb, _llm = client_bundle
    pdf = make_pdf_bytes()
    files = {"file": ("guide.pdf", pdf, "application/pdf")}
    assert client.post("/api/admin/documents", files=files).status_code == 401
    files = {"file": ("guide.pdf", pdf, "application/pdf")}
    wrong = client.post("/api/admin/documents", files=files,
                        headers={"X-Admin-Token": "wrong"})
    assert wrong.status_code == 401


def test_upload_validation_and_duplicate(client_bundle):
    client, _settings, _emb, _llm = client_bundle
    bad = client.post(
        "/api/admin/documents",
        files={"file": ("notes.pdf", b"not a pdf at all", "application/pdf")},
        headers=ADMIN,
    )
    assert bad.status_code == 422

    pdf = make_pdf_bytes()
    ok = client.post(
        "/api/admin/documents",
        files={"file": ("diabetes-guide.pdf", pdf, "application/pdf")},
        headers=ADMIN,
    )
    assert ok.status_code == 202
    body = ok.json()
    assert body["duplicate"] is False
    assert body["status"] == "pending"
    assert body["job_id"]

    again = client.post(
        "/api/admin/documents",
        files={"file": ("diabetes-guide.pdf", pdf, "application/pdf")},
        headers=ADMIN,
    )
    assert again.json()["duplicate"] is True
    assert again.json()["document_id"] == body["document_id"]

    status = client.get(f"/api/admin/documents/{body['document_id']}", headers=ADMIN)
    assert status.status_code == 200
    assert status.json()["latest_job"]["status"] == "pending"

    deleted = client.delete(f"/api/admin/documents/{body['document_id']}", headers=ADMIN)
    assert deleted.json()["deleted"] is True
    assert client.get(
        f"/api/admin/documents/{body['document_id']}", headers=ADMIN
    ).status_code == 404


def test_upload_oversize_rejected(make_client):
    client, _settings, _emb, _llm = make_client(max_upload_mb=0)
    response = client.post(
        "/api/admin/documents",
        files={"file": ("guide.pdf", make_pdf_bytes(), "application/pdf")},
        headers=ADMIN,
    )
    assert response.status_code == 413


def test_chat_no_context_never_calls_llm(client_bundle):
    client, _settings, _emb, fake_llm = client_bundle
    response = client.post("/api/chat", json={"message": "What is diabetes?"})
    assert response.status_code == 200
    body = response.json()
    assert body["grounded"] is False
    assert body["citations"] == []
    assert "don't have enough information" in body["answer"]
    assert fake_llm.calls == []


def test_chat_emergency_without_context(client_bundle):
    client, _settings, _emb, fake_llm = client_bundle
    response = client.post("/api/chat", json={"message": "I have chest pain"})
    assert "emergency" in response.json()["answer"].lower()
    assert fake_llm.calls == []


def test_chat_happy_path_with_citations(client_bundle):
    client, settings, _emb, fake_llm = client_bundle
    seed_ready_document(settings)
    response = client.post(
        "/api/chat",
        json={
            "message": "What is diabetes?",
            "history": [{"role": "user", "content": "Hello"}],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["grounded"] is True
    assert "[1]" in body["answer"]
    assert body["citations"][0]["page"] == 2
    assert body["citations"][0]["title"] == "Diabetes Guide"
    assert "not a substitute" in body["disclaimer"]
    assert len(fake_llm.calls) == 1


def test_chat_stream_events(client_bundle):
    client, settings, _emb, _llm = client_bundle
    seed_ready_document(settings)
    with client.stream("POST", "/api/chat/stream",
                       json={"message": "What is diabetes?"}) as response:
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


def test_chat_rate_limit(make_client):
    client, _settings, _emb, _llm = make_client(chat_rate_limit=2)
    for _ in range(2):
        assert client.post("/api/chat", json={"message": "hi"}).status_code == 200
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 429
