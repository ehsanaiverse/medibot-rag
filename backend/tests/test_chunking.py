from app.services.chunking import chunk_pages, chunk_text, split_sentences


def test_split_sentences():
    assert split_sentences("One. Two! Three?") == ["One.", "Two!", "Three?"]
    assert split_sentences("   ") == []


def test_chunk_text_packs_sentences_within_size():
    text = " ".join(f"Sentence number {i} about health." for i in range(40))
    chunks = chunk_text(text, chunk_size=200, overlap=40)
    assert len(chunks) > 1
    assert all(len(c) <= 200 for c in chunks)


def test_chunk_text_hard_splits_long_sentence():
    chunks = chunk_text("word " * 400, chunk_size=300, overlap=50)
    assert len(chunks) > 1
    assert all(len(c) <= 300 for c in chunks)


def test_chunk_pages_preserves_page_numbers():
    pages = [(1, "Diabetes basics. " * 5), (7, "Asthma basics. " * 5)]
    pieces = chunk_pages(pages, chunk_size=120, overlap=20)
    assert {page for page, _ in pieces} == {1, 7}
    assert all(text for _page, text in pieces)
