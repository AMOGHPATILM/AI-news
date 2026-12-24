"""Tests for Monthly Magazine issue builder, renderer, and API endpoints."""

from __future__ import annotations

from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

import backend.app as app_module
from backend.db import connect, init_db, upsert_article
from backend.export.magazine_renderer import render_magazine_html
from backend.pipeline.magazine import (
    build_magazine_issue,
    list_available_months,
    parse_year_month,
)
from backend.pipeline.normalize import canonicalize_url, compute_content_hash


def _seed_articles(db_path):
    init_db(db_path)
    items = [
        {
            "source_id": "openai_news",
            "source_name": "OpenAI News",
            "title": "OpenAI releases reasoning model update for developers",
            "url": "https://openai.com/index/reasoning-update",
            "published_at": "2026-11-18T12:00:00+00:00",
            "raw_summary": "OpenAI announced an update to its reasoning model with lower latency and improved coding benchmarks across enterprise workflows.",
            "region_hint": "United States",
            "hn_points": 420,
            "hn_comments": 180,
        },
        {
            "source_id": "techcrunch_ai",
            "source_name": "TechCrunch AI",
            "title": "OpenAI releases reasoning model update for developers",
            "url": "https://techcrunch.com/2026/11/18/openai-reasoning-update",
            "published_at": "2026-11-18T15:00:00+00:00",
            "raw_summary": "Developers gain faster tool-calling performance in the new reasoning update announced by OpenAI today.",
            "region_hint": "United States",
            "hn_points": 0,
            "hn_comments": 0,
        },
        {
            "source_id": "arxiv_api",
            "source_name": "arXiv AI Papers",
            "title": "Sparse Attention Scaling Laws for Long-Context Transformers",
            "url": "https://arxiv.org/abs/2611.01234",
            "published_at": "2026-11-10T09:00:00+00:00",
            "raw_summary": "We study sparse attention scaling laws and demonstrate strong perplexity gains on 1M-token evaluation benchmarks.",
            "region_hint": "Global",
            "arxiv_id": "2611.01234",
        },
        {
            "source_id": "rest_of_world",
            "source_name": "Rest of World",
            "title": "India expands sovereign AI compute cluster in Bengaluru and Hyderabad",
            "url": "https://restofworld.org/2026/india-sovereign-ai-cluster",
            "published_at": "2026-11-05T08:00:00+00:00",
            "raw_summary": "India announced expanded GPU capacity across national research centers to support regional language AI models.",
            "region_hint": "India",
        },
        {
            "source_id": "cloudflare_blog",
            "source_name": "Cloudflare Blog",
            "title": "Building low-latency AI inference gateways at the edge",
            "url": "https://blog.cloudflare.com/edge-ai-gateways-2026",
            "published_at": "2026-11-12T10:00:00+00:00",
            "raw_summary": "How Cloudflare routes inference workloads across global PoPs with automatic failover and caching.",
            "region_hint": "Global",
        },
        {
            "source_id": "techcrunch_ai",
            "source_name": "TechCrunch AI",
            "title": "European Union publishes updated AI compliance guidance for startups",
            "url": "https://techcrunch.com/2026/11/22/eu-ai-compliance-guidance",
            "published_at": "2026-11-22T14:00:00+00:00",
            "raw_summary": "Regulators in Brussels released streamlined compliance documentation templates for smaller AI model providers.",
            "region_hint": "Europe",
        },
    ]
    with connect(db_path) as conn:
        for it in items:
            it["source_domain"] = urlparse(it["url"]).netloc.replace("www.", "")
            it["canonical_url"] = canonicalize_url(it["url"])
            it["content_hash"] = compute_content_hash(it["title"], it["url"])
            upsert_article(conn, it)


def test_parse_year_month_valid_and_invalid():
    year, month, ws, we = parse_year_month("2026-11")
    assert year == 2026
    assert month == 11
    assert ws.day == 1
    assert we.day == 30

    for bad in ("2026-13", "2026-00", "nov-2026", "1999-01", "2026"):
        with pytest.raises(ValueError):
            parse_year_month(bad)


def test_list_available_months(tmp_path):
    db_path = tmp_path / "mag.db"
    _seed_articles(db_path)
    months = list_available_months(db_path=db_path)
    assert len(months) == 1
    assert months[0]["year_month"] == "2026-11"
    assert months[0]["label"] == "November 2026"
    assert months[0]["article_count"] == 6


@pytest.mark.asyncio
async def test_build_magazine_issue_and_render_html(tmp_path):
    db_path = tmp_path / "mag.db"
    _seed_articles(db_path)
    issue = await build_magazine_issue("2026-11", db_path=db_path)

    assert issue["year_month"] == "2026-11"
    assert issue["month_label"] == "November 2026"
    assert issue["stats"]["total_articles"] == 6
    assert issue["stats"]["unique_clusters"] >= 4
    assert len(issue["defining_stories"]) >= 1
    assert len(issue["company_blogs"]) >= 1
    assert len(issue["timeline"]) >= 1
    assert len(issue["region_breakdown"]) >= 1
    assert len(issue["source_coverage"]) >= 1

    html = render_magazine_html(issue)
    assert "The AI Times" in html
    assert "November 2026" in html
    assert "Chapter 07" in html or "Company Engineering Blogs" in html
    assert "OpenAI releases reasoning model update" in html


def test_api_ready_and_magazine_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "api_mag.db"
    _seed_articles(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    with TestClient(app_module.app) as client:
        ready = client.get("/api/ready")
        assert ready.status_code == 200
        assert ready.json() == {"ready": True}

        months = client.get("/api/magazine/months")
        assert months.status_code == 200
        data = months.json()
        assert any(m["year_month"] == "2026-11" for m in data["months"])

        bad = client.get("/api/magazine/not-a-month")
        assert bad.status_code == 400

        issue = client.get("/api/magazine/2026-11")
        assert issue.status_code == 200
        assert issue.json()["month_label"] == "November 2026"

        html_resp = client.get("/api/magazine/2026-11/export/html")
        assert html_resp.status_code == 200
        assert "text/html" in html_resp.headers["content-type"]
        assert "November 2026" in html_resp.text
