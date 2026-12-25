"""Comprehensive regression tests for Reader v2, clustering, SSRF/path guards, and API contracts."""

from __future__ import annotations

import json
import socket
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import app as app_mod
from backend.db import connect, init_db, upsert_article
from backend.ingest.rss import _entry_summary
from backend.pipeline.cluster import _is_pdf_url as cluster_is_pdf_url
from backend.pipeline.cluster import _primary_score, cluster_articles
from backend.pipeline.edition_builder import build_edition
from backend.pipeline.normalize import canonicalize_url, compute_content_hash
from backend.pipeline.summarize import extractive_summary
from backend.reader import (
    MAX_HTML_BYTES,
    READER_CACHE_VERSION,
    SENTENCE_SPLIT_RE,
    _extract_bs4_fallback,
    _fetch_url_safely,
    _is_cache_row_valid,
    _is_pdf_url,
    _is_stub_or_url_summary,
    _parse_trafilatura_xml,
    _split_long_paragraph,
    _validate_public_http_url,
    get_article_reader,
)


def _seed_art(conn, **kwargs) -> int:
    url = kwargs["url"]
    item = {
        "source_id": kwargs["source_id"],
        "source_name": kwargs.get("source_name", kwargs["source_id"]),
        "source_domain": urlparse(url).netloc.replace("www.", ""),
        "canonical_url": canonicalize_url(url),
        "url": url,
        "title": kwargs["title"],
        "raw_summary": kwargs.get("raw_summary", ""),
        "published_at": kwargs.get("published_at", "2026-11-15T12:00:00+00:00"),
        "published_source": kwargs.get("published_source", "rss"),
        "region": kwargs.get("region", "North America"),
        "content_hash": compute_content_hash(kwargs["title"], url),
        "hn_points": kwargs.get("hn_points", 0),
        "hn_comments": kwargs.get("hn_comments", 0),
        "arxiv_id": kwargs.get("arxiv_id"),
    }
    aid, _ = upsert_article(conn, item)
    return aid


def test_is_stub_or_url_summary():
    assert _is_stub_or_url_summary("") is True
    assert _is_stub_or_url_summary("   ") is True
    assert _is_stub_or_url_summary("https://epyhia.com/anthropic-ipo-valuation-talks-drop-to-1-3") is True
    assert _is_stub_or_url_summary("Gift Article: https://www.bloomberg.com/news/articles/2026-11-12/test") is True
    assert _is_stub_or_url_summary("Reported by Reuters (2026-06-24) and indexed via Google News date search (AI Policy).") is True
    assert _is_stub_or_url_summary("Discussion on Hacker News (1148 points, 2344 comments).") is True
    assert _is_stub_or_url_summary("International report indexed by GDELT (India).") is True
    assert _is_stub_or_url_summary("OpenAI released a new reasoning model with better math accuracy.") is False
    assert _is_stub_or_url_summary("Read the full benchmark evaluation at https://openai.com/index/test for details.") is False


def test_split_long_paragraph_preserves_every_word():
    sentences = [
        f"Sentence number {i} describes concrete engineering progress on distributed inference systems."
        for i in range(1, 14)
    ]
    text = " ".join(sentences)
    assert len(text) > 1000
    parts = _split_long_paragraph(text, max_chars=400)
    assert len(parts) >= 3
    assert all(len(p) <= 400 for p in parts)
    assert " ".join(parts).split() == text.split()

    # Single huge sentence without breaks is preserved intact.
    huge = "word " * 150
    assert _split_long_paragraph(huge.strip(), max_chars=300) == [huge.strip()]


def test_parse_trafilatura_xml_avoids_nested_duplication_and_splits_long_p():
    long_p = " ".join(
        f"Paragraph detail {i} outlines how latency dropped across production GPU clusters."
        for i in range(1, 12)
    )
    xml = (
        "<doc><main>"
        "<head>Architecture Overview</head>"
        f"<p>{long_p}</p>"
        "<quote><p>Efficiency matters more than raw parameter count in production.</p></quote>"
        "<list><item><p>First bullet item with nested paragraph tag.</p></item></list>"
        "</main></doc>"
    )
    blocks = _parse_trafilatura_xml(xml)
    types = [b["type"] for b in blocks]
    assert types[0] == "h2"
    assert types.count("quote") == 1
    assert types.count("li") == 1
    assert types.count("p") >= 2
    # Ensure nested <p> inside <quote> or <item> did not produce duplicate blocks.
    texts = [b["text"] for b in blocks]
    assert len(texts) == len(set(texts))


def test_extract_bs4_fallback_strips_boilerplate_and_extracts_article():
    html_doc = """
    <html>
      <head><title>Sample</title></head>
      <body>
        <header><nav><a href="/">Home</a></nav></header>
        <article>
          <h1>Frontier Chip Architecture</h1>
          <p>Engineers unveiled a memory-efficient accelerator designed for long-context inference workloads.</p>
          <p>Early tests show substantially lower power draw across rack-scale deployments in multiple regions.</p>
          <p>Accept all cookies</p>
        </article>
        <aside><p>Subscribe to our newsletter for daily alerts.</p></aside>
        <footer><p>All rights reserved.</p></footer>
        <script>console.log("ignore me")</script>
      </body>
    </html>
    """
    blocks = _extract_bs4_fallback(html_doc)
    joined = " ".join(b["text"] for b in blocks)
    assert "Frontier Chip Architecture" in joined
    assert "memory-efficient accelerator" in joined
    assert "Accept all cookies" not in joined
    assert "All rights reserved" not in joined
    assert "Subscribe to our newsletter" not in joined
    assert "console.log" not in joined


def test_is_pdf_url_handles_query_strings():
    assert _is_pdf_url("https://example.com/paper.pdf") is True
    assert _is_pdf_url("https://example.com/paper.PDF?download=1#page=2") is True
    assert _is_pdf_url("https://example.com/article?file=report.html") is False


def test_validate_public_http_url_blocks_ssrf_targets(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):
        if host == "openai.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
        if host == "evil-rebind.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]
        raise socket.gaierror("unknown host")

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    assert _validate_public_http_url("https://openai.com/index/model") == "https://openai.com/index/model"

    for bad in (
        "file:///etc/passwd",
        "ftp://openai.com/file",
        "http://127.0.0.1/admin",
        "http://localhost:8000/api/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/secret",
        "http://192.168.1.5/router",
        "http://[::1]/local",
        "https://user:pass@openai.com/private",
        "http://evil-rebind.example/secret",
    ):
        with pytest.raises(ValueError):
            _validate_public_http_url(bad)


@pytest.mark.asyncio
async def test_fetch_url_safely_blocks_ssrf_redirect_hop(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):
        if host == "news.example.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
        raise socket.gaierror("blocked")

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, follow_redirects=False) as client:
        with pytest.raises(ValueError, match="non-public IP"):
            await _fetch_url_safely(client, "https://news.example.com/story", headers={})


def test_cache_ttl_version_and_legacy_stub_invalidation():
    now = datetime.now(timezone.utc)
    good_blocks = json.dumps([{"type": "p", "text": "Real extracted article body with plenty of factual details."}])
    bad_url_blocks = json.dumps([{"type": "p", "text": "https://epyhia.com/bare-url-only"}])

    def row(status, age_seconds, version=READER_CACHE_VERSION, blocks=good_blocks):
        return {
            "status": status,
            "fetched_at": (now - timedelta(seconds=age_seconds)).isoformat(),
            "cache_version": version,
            "blocks_json": blocks,
        }

    assert _is_cache_row_valid(row("ok", 3600)) is True
    assert _is_cache_row_valid(row("ok", 15 * 86400)) is False
    assert _is_cache_row_valid(row("partial", 3600)) is True
    assert _is_cache_row_valid(row("partial", 7 * 3600)) is False
    assert _is_cache_row_valid(row("blocked", 7 * 3600)) is False
    assert _is_cache_row_valid(row("error", 2 * 3600)) is False
    assert _is_cache_row_valid(row("ok", 60, version=1)) is False
    assert _is_cache_row_valid(row("blocked", 60, version=READER_CACHE_VERSION, blocks=bad_url_blocks)) is False


def test_primary_score_prefers_direct_urls_over_wrappers_pdf_twitter_and_stubs():
    gnews = {
        "source_id": "google_news_rss",
        "url": "https://news.google.com/rss/articles/CBMiTest",
        "raw_summary": "Reported by Reuters (2026-11-10) and indexed via Google News date search (Business).",
        "published_at": "2026-11-10T10:00:00+00:00",
    }
    direct_blank = {
        "source_id": "google_deepmind",
        "url": "https://deepmind.google/discover/blog/new-model/",
        "raw_summary": "",
        "published_at": "2026-11-10T09:00:00+00:00",
    }
    direct_hn = {
        "source_id": "hacker_news",
        "url": "https://nvidianews.nvidia.com/news/release",
        "raw_summary": "Discussion on Hacker News (500 points, 120 comments).",
        "published_at": "2026-11-10T09:30:00+00:00",
    }
    pdf_item = {
        "source_id": "hacker_news",
        "url": "https://example.com/report.pdf?download=1",
        "raw_summary": "https://example.com/report.pdf",
        "published_at": "2026-11-10T11:00:00+00:00",
    }
    tweet_item = {
        "source_id": "hacker_news",
        "url": "https://x.com/example/status/123456",
        "raw_summary": "Discussion on Hacker News (100 points, 50 comments).",
        "published_at": "2026-11-10T11:00:00+00:00",
    }

    assert _primary_score(direct_blank) > _primary_score(gnews)
    assert _primary_score(direct_hn) > _primary_score(gnews)
    assert _primary_score(direct_hn) > _primary_score(pdf_item)
    assert _primary_score(direct_hn) > _primary_score(tweet_item)


def test_summarize_filters_google_news_synthetic_stub():
    gnews = {
        "source_name": "Google News",
        "source_domain": "news.google.com",
        "raw_summary": "Reported by Reuters (2026-11-10) and indexed via Google News date search (Business).",
        "published_at": "2026-11-10T10:00:00+00:00",
        "hn_points": 0,
    }
    out = extractive_summary([gnews], gnews)
    assert "indexed via Google News" not in out
    assert "Published by Google News on 2026-11-10." == out


def test_rss_entry_summary_prefers_longer_content_encoded():
    entry = {
        "summary": "Short teaser.",
        "content": [
            {
                "value": "<p>This is a much fuller RSS content body explaining the full announcement, benchmarks, and deployment timeline in clear detail.</p>"
            }
        ],
    }
    res = _entry_summary(entry)
    assert "much fuller RSS content body" in res


@pytest.mark.asyncio
async def test_edition_builder_persists_resolved_days_in_story_clusters(tmp_path):
    db_file = tmp_path / "resolved_days.db"
    init_db(db_file)
    with connect(db_file) as conn:
        _seed_art(
            conn,
            source_id="openai_news",
            title="OpenAI launches updated developer tools in November",
            url="https://openai.com/index/nov-tools",
            raw_summary="OpenAI shipped updated developer tools for structured reasoning and evaluations.",
            published_at="2026-11-12T10:00:00+00:00",
        )
    await build_edition(
        range_days=30,
        start_date="2026-11-01",
        end_date="2026-11-15",
        db_path=db_file,
        allow_llm=False,
    )
    with connect(db_file) as conn:
        row = conn.execute("SELECT range_days FROM story_clusters LIMIT 1").fetchone()
    assert int(row["range_days"]) == 15


@pytest.mark.asyncio
async def test_cluster_reader_auto_fallback_and_article_reader_auto_cluster_lookup(tmp_path, monkeypatch):
    db_file = tmp_path / "cluster_fallback.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db(db_file)

    with connect(db_file) as conn:
        # Scenario 1: GNews wrapper marked is_primary=1, direct alternate cached ok.
        gnews_id = _seed_art(
            conn,
            source_id="google_news_rss",
            source_name="Google News",
            title="NVIDIA announces major GPU architecture update",
            url="https://news.google.com/rss/articles/CBMiNvidiaTest",
            raw_summary="Reported by Reuters (2026-11-10) and indexed via Google News date search (Business).",
        )
        direct_id = _seed_art(
            conn,
            source_id="techcrunch_ai",
            source_name="TechCrunch AI",
            title="NVIDIA announces major GPU architecture update",
            url="https://techcrunch.com/2026/11/10/nvidia-gpu-update",
            raw_summary="NVIDIA unveiled a new GPU architecture for enterprise inference workloads.",
        )
        now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        full_blocks = json.dumps([
            {"type": "p", "text": " ".join(["NVIDIA unveiled a major GPU architecture update today."] * 18)}
        ])
        conn.execute(
            """
            INSERT INTO article_reader_cache (
                article_id, status, http_status, blocks_json, comments_json,
                word_count, read_minutes, message, fetched_at, cache_version
            ) VALUES (?, 'ok', 200, ?, '[]', 144, 1, NULL, ?, ?)
            """,
            (direct_id, full_blocks, now_iso, READER_CACHE_VERSION),
        )
        conn.execute(
            """
            INSERT INTO story_clusters (
                cluster_key, window_start, window_end, range_days, headline, summary,
                primary_date, latest_date, region, section, created_at
            ) VALUES ('ck1', '2026-11-01', '2026-11-30', 30, 'NVIDIA GPU', 'Summary',
                      '2026-11-10', '2026-11-10', 'North America', 'Business', ?)
            """,
            (now_iso,),
        )
        cid1 = int(conn.execute("SELECT id FROM story_clusters WHERE cluster_key = 'ck1'").fetchone()["id"])
        conn.execute("INSERT INTO story_cluster_articles (cluster_id, article_id, is_primary) VALUES (?, ?, 1)", (cid1, gnews_id))
        conn.execute("INSERT INTO story_cluster_articles (cluster_id, article_id, is_primary) VALUES (?, ?, 0)", (cid1, direct_id))

        # Scenario 2: Blocked HTTP 403 primary -> falls back to readable alternate.
        blocked_id = _seed_art(
            conn,
            source_id="anthropic_news_mirror",
            source_name="Bloomberg",
            title="Anthropic raises compute partnership funding",
            url="https://www.bloomberg.com/news/articles/2026-11-12/test",
            raw_summary="https://epyhia.com/bare-url-should-not-show",
        )
        alt_ok_id = _seed_art(
            conn,
            source_id="theverge_ai",
            source_name="The Verge",
            title="Anthropic raises compute partnership funding",
            url="https://www.theverge.com/2026/11/12/anthropic-funding",
            raw_summary="Anthropic expanded its cloud compute partnerships.",
        )
        conn.execute(
            """
            INSERT INTO article_reader_cache (
                article_id, status, http_status, blocks_json, comments_json,
                word_count, read_minutes, message, fetched_at, cache_version
            ) VALUES (?, 'blocked', 403, '[]', '[]', 0, 0, 'Blocked', ?, ?)
            """,
            (blocked_id, now_iso, READER_CACHE_VERSION),
        )
        conn.execute(
            """
            INSERT INTO article_reader_cache (
                article_id, status, http_status, blocks_json, comments_json,
                word_count, read_minutes, message, fetched_at, cache_version
            ) VALUES (?, 'ok', 200, ?, '[]', 144, 1, NULL, ?, ?)
            """,
            (alt_ok_id, full_blocks, now_iso, READER_CACHE_VERSION),
        )
        conn.execute(
            """
            INSERT INTO story_clusters (
                cluster_key, window_start, window_end, range_days, headline, summary,
                primary_date, latest_date, region, section, created_at
            ) VALUES ('ck2', '2026-11-01', '2026-11-30', 30, 'Anthropic Funding', 'Summary',
                      '2026-11-12', '2026-11-12', 'North America', 'Business', ?)
            """,
            (now_iso,),
        )
        cid2 = int(conn.execute("SELECT id FROM story_clusters WHERE cluster_key = 'ck2'").fetchone()["id"])
        conn.execute("INSERT INTO story_cluster_articles (cluster_id, article_id, is_primary) VALUES (?, ?, 1)", (cid2, blocked_id))
        conn.execute("INSERT INTO story_cluster_articles (cluster_id, article_id, is_primary) VALUES (?, ?, 0)", (cid2, alt_ok_id))

    client = TestClient(app_mod.app)

    # Cluster 1 auto-switches away from GNews wrapper primary.
    r1 = client.get(f"/api/clusters/{cid1}/reader")
    assert r1.status_code == 200
    p1 = r1.json()
    assert p1["article_id"] == direct_id
    assert p1["status"] == "ok"
    assert p1["switched_from"]["article_id"] == gnews_id
    assert len(p1["alternate_sources"]) == 2
    assert any(a["article_id"] == gnews_id for a in p1["alternate_sources"])

    # Cluster 2 switches from blocked HTTP 403 primary to readable alternate.
    r2 = client.get(f"/api/clusters/{cid2}/reader")
    assert r2.status_code == 200
    p2 = r2.json()
    assert p2["article_id"] == alt_ok_id
    assert p2["switched_from"]["article_id"] == blocked_id
    assert len(p2["alternate_sources"]) == 2
    statuses = {a["article_id"]: a["reader_status"] for a in p2["alternate_sources"]}
    assert statuses[blocked_id] == "blocked"
    assert statuses[alt_ok_id] == "ok"

    # Article reader without cluster_id auto-populates cluster_id & alternate_sources.
    r3 = client.get(f"/api/articles/{direct_id}/reader")
    assert r3.status_code == 200
    p3 = r3.json()
    assert p3["cluster_id"] == cid1
    assert len(p3["alternate_sources"]) == 2
    assert p3["switched_from"] is None

    # PDF query string URL returns honest partial with no bare URL block.
    with connect(db_file) as conn:
        pdf_id = _seed_art(
            conn,
            source_id="hacker_news",
            title="New Paper PDF",
            url="https://example.com/paper.pdf?download=1",
            raw_summary="https://example.com/paper.pdf?download=1",
        )
    pdf_payload = await get_article_reader(pdf_id, refresh=True)
    assert pdf_payload["status"] == "partial"
    assert pdf_payload["blocks"] == []


def test_magazine_cluster_metadata_direct_preference_and_cache(tmp_path, monkeypatch):
    db_file = tmp_path / "mag_meta.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db(db_file)

    with connect(db_file) as conn:
        gnews_id = _seed_art(
            conn,
            source_id="google_news_rss",
            source_name="Google News",
            title="Anthropic introduces Claude 5.2 enterprise release",
            url="https://news.google.com/rss/articles/CBMiClaude52",
            raw_summary="Reported by Reuters (2026-11-14) and indexed via Google News date search (Models).",
            published_at="2026-11-14T12:00:00+00:00",
        )
        direct_id = _seed_art(
            conn,
            source_id="anthropic_news_mirror",
            source_name="Anthropic News",
            title="Anthropic introduces Claude 5.2 enterprise release",
            url="https://anthropic.com/news/claude-5-2",
            raw_summary="Anthropic released Claude 5.2 with stronger reasoning and coding benchmarks.",
            published_at="2026-11-14T11:00:00+00:00",
            hn_points=320,
        )
        _seed_art(
            conn,
            source_id="cloudflare_blog",
            source_name="Cloudflare Blog",
            title="Scaling global edge inference routing",
            url="https://blog.cloudflare.com/edge-inference-routing",
            raw_summary="Cloudflare engineering details low-latency edge routing.",
            published_at="2026-11-16T09:00:00+00:00",
        )
        conn.execute(
            """
            INSERT INTO story_clusters (
                cluster_key, window_start, window_end, range_days, headline, summary,
                primary_date, latest_date, region, section, created_at
            ) VALUES ('mag_ck1', '2026-11-01', '2026-11-30', 30, 'Claude 5.2', 'Summary',
                      '2026-11-14', '2026-11-14', 'North America', 'Models & Products', '2026-11-14T12:00:00+00:00')
            """
        )
        cid = int(conn.execute("SELECT id FROM story_clusters WHERE cluster_key = 'mag_ck1'").fetchone()["id"])
        conn.execute("INSERT INTO story_cluster_articles (cluster_id, article_id, is_primary) VALUES (?, ?, 1)", (cid, direct_id))
        conn.execute("INSERT INTO story_cluster_articles (cluster_id, article_id, is_primary) VALUES (?, ?, 0)", (cid, gnews_id))

    client = TestClient(app_mod.app)
    r1 = client.get("/api/magazine/2026-11")
    assert r1.status_code == 200
    mag1 = r1.json()
    top = mag1["defining_stories"][0]
    assert top["primary_url"] == "https://anthropic.com/news/claude-5-2"
    assert top["cluster_id"] == cid
    assert top["is_official_blog"] is False
    assert len(top["alternate_sources"]) == 2
    assert top["alternate_sources"][0]["source_id"] != "google_news_rss"
    assert mag1["company_blogs"][0]["is_official_blog"] is True
    assert mag1["timeline"][0]["is_official_blog"] is False
    assert "cluster_id" in mag1["timeline"][0]

    # Cache hit returns identical generated_at timestamp.
    r2 = client.get("/api/magazine/2026-11")
    assert r2.status_code == 200
    assert r2.json()["generated_at"] == mag1["generated_at"]

    # Adding an article invalidates cache automatically.
    with connect(db_file) as conn:
        _seed_art(
            conn,
            source_id="techcrunch_ai",
            title="New AI startup raises seed round in November",
            url="https://techcrunch.com/2026/11/20/new-ai-seed",
            raw_summary="A new startup raised funding for developer tooling.",
            published_at="2026-11-20T12:00:00+00:00",
        )
    r3 = client.get("/api/magazine/2026-11")
    assert r3.status_code == 200
    assert r3.json()["stats"]["total_articles"] == mag1["stats"]["total_articles"] + 1


def test_blogs_unknown_company_and_cors_and_path_traversal(tmp_path, monkeypatch):
    db_file = tmp_path / "blogs_sec.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db(db_file)

    client = TestClient(app_mod.app)
    r = client.get("/api/blogs?company=DoesNotExist")
    assert r.status_code == 200
    data = r.json()
    assert data["posts"] == []
    assert data["total_posts"] == 0
    assert "total_matching" not in data

    # Path traversal must never leak files outside frontend/dist.
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        app_mod.serve_spa("../../.env")
    assert exc_info.value.status_code == 404
    with pytest.raises(HTTPException) as exc_info2:
        app_mod.serve_spa("../../pyproject.toml")
    assert exc_info2.value.status_code == 404

    r_trav1 = client.get("/../../.env")
    assert r_trav1.status_code in (200, 404)
    assert "SECRET" not in r_trav1.text and "API_KEY" not in r_trav1.text
    r_trav2 = client.get("/%2e%2e/%2e%2e/pyproject.toml")
    assert r_trav2.status_code == 404
    assert "[project]" not in r_trav2.text

    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    assert "http://localhost:8002" in app_mod._parse_allowed_origins()
    assert "*" not in app_mod._parse_allowed_origins()
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://news.example.com, https://app.example.com")
    assert app_mod._parse_allowed_origins() == ["https://news.example.com", "https://app.example.com"]
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    assert app_mod._parse_allowed_origins() == ["*"]


def test_cache_valid_allows_real_multiblock_ok_articles_and_short_headings():
    now_iso = datetime.now(timezone.utc).isoformat()
    real_blocks = json.dumps([
        {"type": "h2", "text": "Abstract"},
        {"type": "h2", "text": "Overview"},
        {"type": "h2", "text": "Results"},
        {"type": "li", "text": "Python 3.10+."},
        {"type": "p", "text": "Source: https://firebase.google.com/support/guides/security-checklist#api-keys-not-secret"},
        {"type": "p", "text": "Full technical evaluation with extensive benchmark results across multiple clusters."},
    ])
    row = {
        "status": "ok",
        "fetched_at": now_iso,
        "cache_version": READER_CACHE_VERSION,
        "blocks_json": real_blocks,
    }
    assert _is_cache_row_valid(row) is True

    # Single-block arXiv heading without abstract text is not a bare URL or synthetic stub.
    assert _is_cache_row_valid({
        **row,
        "blocks_json": json.dumps([{"type": "h2", "text": "Abstract"}]),
    }) is True

    # All-bare-URL multi-block ok row and single-block bare-URL row are still rejected.
    assert _is_cache_row_valid({
        **row,
        "blocks_json": json.dumps([
            {"type": "p", "text": "https://example.com/a"},
            {"type": "p", "text": "Gift Article: https://example.com/b"},
        ]),
    }) is False
    assert _is_cache_row_valid({
        **row,
        "blocks_json": json.dumps([{"type": "p", "text": "https://example.com/only"}]),
    }) is False

    # Synthetic Google News / HN / GDELT stubs remain rejected on non-ok or single-block rows.
    assert _is_cache_row_valid({
        **row,
        "status": "partial",
        "blocks_json": json.dumps([{"type": "p", "text": "Discussion on Hacker News (42 points, 10 comments)."}]),
    }) is False


def test_hn_prose_not_flagged_as_stub():
    prose = "Discussion on Hacker News about scaling laws sparked a wide research response today."
    assert _is_stub_or_url_summary(prose) is False
    assert _is_stub_or_url_summary("Discussion on Hacker News (1148 points, 2344 comments).") is True


def test_serve_spa_null_byte_returns_404():
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        app_mod.serve_spa("index.html\x00.png")
    assert exc_info.value.status_code == 404

    client = TestClient(app_mod.app)
    r = client.get("/index.html%00.png")
    assert r.status_code == 404


def test_ssrf_blocks_cgnat_metadata_and_empty_userinfo(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    for bad in (
        "http://100.64.0.1/",
        "http://100.100.100.200/",
        "http://[::ffff:100.64.0.1]/",
        "http://@example.com/",
    ):
        with pytest.raises(ValueError):
            _validate_public_http_url(bad)


@pytest.mark.asyncio
async def test_fetch_url_safely_streams_with_max_html_bytes_cap(monkeypatch):
    def fake_getaddrinfo(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    bytes_yielded = 0
    chunk = b"x" * 250_000

    class OversizedStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            nonlocal bytes_yielded
            for _ in range(30):  # 7.5 MB total (> 3 MB cap)
                bytes_yielded += len(chunk)
                yield chunk

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html; charset=utf-8"},
            stream=OversizedStream(),
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, follow_redirects=False) as client:
        resp = await _fetch_url_safely(client, "https://example.com/huge", headers={})

    assert len(resp.content) == MAX_HTML_BYTES
    # Streaming stopped early rather than consuming all 7.5 MB.
    assert bytes_yielded < 30 * len(chunk)


@pytest.mark.asyncio
async def test_reader_dns_failure_returns_error_not_ssrf_blocked(tmp_path, monkeypatch):
    db_file = tmp_path / "dns_err.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db(db_file)

    def fake_getaddrinfo(host, port, type=0):
        raise socket.gaierror("name not resolved")

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    with connect(db_file) as conn:
        aid = _seed_art(
            conn,
            source_id="techcrunch_ai",
            title="Unresolvable host test",
            url="https://nonexistent.invalid/story",
            raw_summary="A short factual summary stored by the feed for testing DNS failures.",
        )

    payload = await get_article_reader(aid, refresh=True)
    assert payload["status"] == "error"
    assert "Refused to fetch URL for safety" not in (payload["message"] or "")
    assert "DNS resolution failed" in (payload["message"] or "")


def test_blogs_filtered_total_offset_pagination_and_v1_cache_gating(tmp_path, monkeypatch):
    db_file = tmp_path / "blogs_pag.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db(db_file)

    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with connect(db_file) as conn:
        oai_ids = []
        for idx in range(5):
            aid = _seed_art(
                conn,
                source_id="openai_news",
                source_name="OpenAI News",
                title=f"OpenAI post {idx}",
                url=f"https://openai.com/index/post-{idx}",
                raw_summary="OpenAI technical blog announcement.",
                published_at=f"2026-11-1{idx}T12:00:00+00:00",
            )
            oai_ids.append(aid)
        meta_id = _seed_art(
            conn,
            source_id="engineering_meta",
            source_name="Engineering at Meta",
            title="Meta PyTorch post",
            url="https://engineering.fb.com/post-meta",
            raw_summary="Meta engineering notes on distributed training.",
            published_at="2026-11-20T12:00:00+00:00",
        )
        # Legacy v1 cache row on OpenAI post 4 (most recent) must be hidden.
        conn.execute(
            """
            INSERT INTO article_reader_cache (
                article_id, status, http_status, blocks_json, comments_json,
                word_count, read_minutes, message, fetched_at, cache_version
            ) VALUES (?, 'ok', 200, '[]', '[]', 200, 1, NULL, ?, 1)
            """,
            (oai_ids[-1], now_iso),
        )
        # Valid v2 cache row on Meta post must be shown.
        conn.execute(
            """
            INSERT INTO article_reader_cache (
                article_id, status, http_status, blocks_json, comments_json,
                word_count, read_minutes, message, fetched_at, cache_version
            ) VALUES (?, 'ok', 200, '[]', '[]', 200, 1, NULL, ?, ?)
            """,
            (meta_id, now_iso, READER_CACHE_VERSION),
        )

    client = TestClient(app_mod.app)

    r_page = client.get("/api/blogs?company=OpenAI&limit=2&offset=1")
    assert r_page.status_code == 200
    d_page = r_page.json()
    assert d_page["total_posts"] == 5
    assert d_page["archive_total_posts"] == 6
    assert [p["title"] for p in d_page["posts"]] == ["OpenAI post 3", "OpenAI post 2"]

    r_all = client.get("/api/blogs?company=OpenAI&limit=5&offset=0")
    by_id = {p["id"]: p for p in r_all.json()["posts"]}
    assert by_id[oai_ids[-1]]["reader_status"] is None

    r_meta = client.get("/api/blogs?company=Meta")
    assert r_meta.json()["posts"][0]["reader_status"] == "ok"
    assert r_meta.json()["total_posts"] == 1
    assert r_meta.json()["archive_total_posts"] == 6

    r_none = client.get("/api/blogs?q=zzzznomatch")
    assert r_none.status_code == 200
    assert r_none.json()["total_posts"] == 0
    assert r_none.json()["archive_total_posts"] == 6
    assert r_none.json()["posts"] == []

    r_unk = client.get("/api/blogs?company=NoSuchCompany")
    assert r_unk.status_code == 200
    assert r_unk.json()["total_posts"] == 0
    assert r_unk.json()["archive_total_posts"] == 6


def test_magazine_cache_invalidates_on_story_cluster_articles_change(tmp_path, monkeypatch):
    db_file = tmp_path / "mag_sig.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db(db_file)

    with connect(db_file) as conn:
        aid = _seed_art(
            conn,
            source_id="openai_news",
            source_name="OpenAI News",
            title="OpenAI launches model release in November",
            url="https://openai.com/index/nov-release",
            raw_summary="OpenAI shipped a new model release with faster reasoning.",
            published_at="2026-11-12T10:00:00+00:00",
        )

    client = TestClient(app_mod.app)
    r1 = client.get("/api/magazine/2026-11")
    assert r1.status_code == 200
    m1 = r1.json()
    assert m1["defining_stories"][0]["cluster_id"] is None

    # Populate story_cluster_articles without inserting into articles.
    with connect(db_file) as conn:
        conn.execute(
            """
            INSERT INTO story_clusters (
                cluster_key, window_start, window_end, range_days, headline, summary,
                primary_date, latest_date, region, section, created_at
            ) VALUES ('sig_ck1', '2026-11-01', '2026-11-30', 30, 'OpenAI release', 'Summary',
                      '2026-11-12', '2026-11-12', 'North America', 'Models & Products', '2026-11-12T12:00:00+00:00')
            """
        )
        cid = int(conn.execute("SELECT id FROM story_clusters WHERE cluster_key = 'sig_ck1'").fetchone()["id"])
        conn.execute(
            "INSERT INTO story_cluster_articles (cluster_id, article_id, is_primary) VALUES (?, ?, 1)",
            (cid, aid),
        )

    r2 = client.get("/api/magazine/2026-11")
    assert r2.status_code == 200
    m2 = r2.json()
    assert m2["defining_stories"][0]["cluster_id"] == cid


def test_summarize_strips_leading_punct_and_filters_gift_article_urls():
    comma_art = {
        "source_name": "Reuters",
        "source_domain": "reuters.com",
        "raw_summary": ", , Statement from Nvidia regarding supply chain expansions across Asia.",
        "published_at": "2026-11-15T10:00:00+00:00",
        "hn_points": 0,
    }
    out1 = extractive_summary([comma_art], comma_art)
    assert out1.startswith("Statement from Nvidia")

    gift_art = {
        "source_name": "Bloomberg",
        "source_domain": "bloomberg.com",
        "raw_summary": "Gift Article: https://www.bloomberg.com/news/articles/2026-11-12/test.",
        "published_at": "2026-11-12T10:00:00+00:00",
        "hn_points": 0,
    }
    out2 = extractive_summary([gift_art], gift_art)
    assert "gift article" not in out2.lower()
    assert out2 == "Published by Bloomberg on 2026-11-12."


def test_bs4_fallback_preserves_article_header_and_prefers_rich_main():
    html_header = """
    <html><body>
      <article>
        <header><h1>Article Title Inside Header</h1></header>
        <p>First substantive body paragraph discussing measured performance improvements across clusters.</p>
        <p>Second substantive body paragraph detailing evaluation methodology and power savings.</p>
      </article>
    </body></html>
    """
    blocks1 = _extract_bs4_fallback(html_header)
    assert any(b["type"] == "h2" and b["text"] == "Article Title Inside Header" for b in blocks1)

    html_tiny_article = """
    <html><body>
      <article><p>Breadcrumb</p></article>
      <main>
        <h1>Real Main Article Heading</h1>
        <p>Substantive engineering report describing distributed training reliability and checkpoint optimizations in production.</p>
        <p>Detailed measurements show significant latency reductions over baseline scheduling policies.</p>
      </main>
    </body></html>
    """
    blocks2 = _extract_bs4_fallback(html_tiny_article)
    assert any("Real Main Article Heading" in b["text"] for b in blocks2)
    assert any("distributed training reliability" in b["text"] for b in blocks2)


def test_sentence_split_handles_smart_quotes_and_abbreviations():
    sample = "Dr. Sarah Chen met U.S. officials about suites, e.g. MLPerf Inference, today. “We shipped it.” Next week starts rollout."
    parts = SENTENCE_SPLIT_RE.split(sample)
    assert len(parts) == 3
    assert parts[0].startswith("Dr. Sarah Chen")
    assert "U.S. officials" in parts[0]
    assert "e.g. MLPerf" in parts[0]
    assert parts[1] == "“We shipped it.”"
    assert parts[2] == "Next week starts rollout."


def test_cluster_is_pdf_url_handles_invalid_url():
    assert cluster_is_pdf_url("https://[invalid-ipv6/paper.pdf") is False


def test_api_cluster_reader_reports_cached_blocked_reason(tmp_path, monkeypatch):
    db_file = tmp_path / "cluster_reason.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db(db_file)

    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    full_blocks = json.dumps([
        {"type": "p", "text": " ".join(["Detailed reporting on AI hardware roadmap."] * 20)}
    ])
    with connect(db_file) as conn:
        blocked_id = _seed_art(
            conn,
            source_id="techcrunch_ai",
            source_name="Example Times",
            title="AI Hardware Roadmap Update",
            url="https://exampletimes.com/hw-roadmap",
            raw_summary="",
        )
        ok_id = _seed_art(
            conn,
            source_id="theverge_ai",
            source_name="The Verge",
            title="AI Hardware Roadmap Update",
            url="https://www.theverge.com/2026/11/15/hw-roadmap",
            raw_summary="Hardware roadmap coverage.",
        )
        conn.execute(
            """
            INSERT INTO article_reader_cache (
                article_id, status, http_status, blocks_json, comments_json,
                word_count, read_minutes, message, fetched_at, cache_version
            ) VALUES (?, 'blocked', 403, '[]', '[]', 0, 0, 'Blocked', ?, ?)
            """,
            (blocked_id, now_iso, READER_CACHE_VERSION),
        )
        conn.execute(
            """
            INSERT INTO article_reader_cache (
                article_id, status, http_status, blocks_json, comments_json,
                word_count, read_minutes, message, fetched_at, cache_version
            ) VALUES (?, 'ok', 200, ?, '[]', 140, 1, NULL, ?, ?)
            """,
            (ok_id, full_blocks, now_iso, READER_CACHE_VERSION),
        )
        conn.execute(
            """
            INSERT INTO story_clusters (
                cluster_key, window_start, window_end, range_days, headline, summary,
                primary_date, latest_date, region, section, created_at
            ) VALUES ('cr1', '2026-11-01', '2026-11-30', 30, 'HW Roadmap', 'Summary',
                      '2026-11-15', '2026-11-15', 'North America', 'Business', ?)
            """,
            (now_iso,),
        )
        cid = int(conn.execute("SELECT id FROM story_clusters WHERE cluster_key = 'cr1'").fetchone()["id"])
        conn.execute("INSERT INTO story_cluster_articles (cluster_id, article_id, is_primary) VALUES (?, ?, 1)", (cid, blocked_id))
        conn.execute("INSERT INTO story_cluster_articles (cluster_id, article_id, is_primary) VALUES (?, ?, 0)", (cid, ok_id))

    client = TestClient(app_mod.app)
    r = client.get(f"/api/clusters/{cid}/reader")
    assert r.status_code == 200
    payload = r.json()
    assert payload["article_id"] == ok_id
    assert payload["switched_from"]["article_id"] == blocked_id
    assert "blocked" in payload["switched_from"]["reason"].lower()

