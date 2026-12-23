"""Unit tests for URL canonicalization, HTML cleanup, date parsing, and AI relevance filtering."""

from backend.pipeline.normalize import (
    canonicalize_url,
    clean_html_text,
    compute_content_hash,
    extract_arxiv_id,
    is_ai_relevant,
    parse_datetime_utc,
)


def test_canonicalize_strips_tracking_and_trailing_slash():
    u1 = "http://www.example.com/ai-post/?utm_source=hn&utm_medium=web&ref=abc#top"
    u2 = "https://example.com/ai-post"
    assert canonicalize_url(u1) == "https://example.com/ai-post"
    assert canonicalize_url(u1) == canonicalize_url(u2)


def test_canonicalize_normalizes_arxiv_variants():
    assert extract_arxiv_id("https://arxiv.org/pdf/2612.01234v2.pdf") == "2612.01234"
    assert canonicalize_url("http://arxiv.org/abs/2612.01234v1") == "https://arxiv.org/abs/2612.01234"
    assert canonicalize_url("https://arxiv.org/html/2612.01234v3") == "https://arxiv.org/abs/2612.01234"


def test_clean_html_strips_tags_and_boilerplate():
    raw = "<p>OpenAI announced a new model today. <script>alert(1)</script> Read more</p>"
    cleaned = clean_html_text(raw)
    assert "alert" not in cleaned
    assert "<p>" not in cleaned
    assert cleaned.startswith("OpenAI announced a new model today.")


def test_parse_datetime_formats():
    assert parse_datetime_utc("2026-12-20T14:30:00Z").isoformat() == "2026-12-20T14:30:00+00:00"
    assert parse_datetime_utc("20261220T143000Z").isoformat() == "2026-12-20T14:30:00+00:00"
    assert parse_datetime_utc("20261220143000").isoformat() == "2026-12-20T14:30:00+00:00"
    assert parse_datetime_utc("Sun, 20 Dec 2026 14:30:00 GMT").isoformat() == "2026-12-20T14:30:00+00:00"
    assert parse_datetime_utc("") is None


def test_ai_relevance_filter():
    assert is_ai_relevant("Anthropic releases Claude update for coding agents")
    assert is_ai_relevant("EU AI Act compliance deadlines announced")
    assert not is_ai_relevant("Best sourdough bread recipes for winter mornings")


def test_content_hash_ignores_punctuation_and_case():
    assert compute_content_hash("OpenAI Releases New Model!", "https://a.com") == compute_content_hash(
        "openai releases new model", "https://b.com"
    )
