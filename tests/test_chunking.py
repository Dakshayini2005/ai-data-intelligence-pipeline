from src.llm.chunking import ContentSections, build_prioritized_payload, chunk_text, estimate_tokens


def test_build_prioritized_payload_includes_title_first():
    sections = ContentSections(title="Big News", main_content="A" * 5000)
    payload = build_prioritized_payload(sections, max_chars=200)
    assert "Big News" in payload
    assert payload.index("TITLE") < payload.index("MAIN_CONTENT")


def test_build_prioritized_payload_respects_budget():
    sections = ContentSections(title="T", main_content="X" * 10000)
    payload = build_prioritized_payload(sections, max_chars=500)
    assert len(payload) <= 700  # some overhead allowed for section headers/truncation markers


def test_build_prioritized_payload_drops_low_priority_when_over_budget():
    sections = ContentSections(title="T" * 50, main_content="M" * 50, remaining_text="R" * 5000)
    payload = build_prioritized_payload(sections, max_chars=60)
    assert "TITLE" in payload
    # remaining_text is lowest priority - with a tiny budget it should be truncated away or absent
    assert "REMAINING" not in payload or "[truncated]" in payload


def test_chunk_text_no_split_when_under_size():
    assert chunk_text("short text", chunk_size=100, overlap=10) == ["short text"]


def test_chunk_text_splits_with_overlap():
    text = "0123456789" * 10  # 100 chars
    chunks = chunk_text(text, chunk_size=30, overlap=5)
    assert len(chunks) > 1
    # verify overlap: end of chunk[0] should reappear at start of chunk[1]
    assert chunks[0][-5:] == chunks[1][:5]


def test_chunk_text_rejects_bad_overlap():
    import pytest

    with pytest.raises(ValueError):
        chunk_text("x" * 100, chunk_size=10, overlap=10)


def test_estimate_tokens_roughly_four_chars_per_token():
    assert estimate_tokens("a" * 400) == 100
