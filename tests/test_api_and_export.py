"""Integration tests for SQLite edition curation, FastAPI endpoints, and HTML/PDF export."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend import app as app_mod
from backend.db import connect, init_db, upsert_article
from backend.export.renderer import render_edition_html
from backend.pipeline.edition_builder import build_edition


@pytest.mark.asyncio
async def test_edition_build_curate_publish_and_export(tmp_path, monkeypatch):
    db_file = tmp_path / "test_ai_times.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db(db_file)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    with connect(db_file) as conn:
        upsert_article(
            conn,
            {
                "source_id": "openai_news",
                "source_name": "OpenAI News",
                "source_domain": "openai.com",
                "canonical_url": "https://openai.com/news/test-model",
                "url": "https://openai.com/news/test-model",
                "title": "OpenAI introduces a new reasoning model for developers",
                "raw_summary": "OpenAI released a faster reasoning model with improved coding accuracy. It is available through the API today.",
                "published_at": now,
                "region": "North America",
                "content_hash": "hash1",
                "hn_points": 240,
            },
        )
        upsert_article(
            conn,
            {
                "source_id": "rest_of_world",
                "source_name": "Rest of World",
                "source_domain": "restofworld.org",
                "canonical_url": "https://restofworld.org/2026/india-ai-chips",
                "url": "https://restofworld.org/2026/india-ai-chips",
                "title": "India expands domestic AI data center capacity in Bengaluru",
                "raw_summary": "Indian cloud providers are investing heavily in GPU clusters. The expansion targets local enterprise and startup demand.",
                "published_at": now,
                "region": "India & South Asia",
                "content_hash": "hash2",
            },
        )

    ed = await build_edition(range_days=30, db_path=db_file, allow_llm=False)
    assert ed["stats"]["visible_stories"] == 2
    html = render_edition_html(ed)
    assert "The AI Times" in html
    assert "https://openai.com/news/test-model" in html
    assert "https://restofworld.org/2026/india-ai-chips" in html

    client = TestClient(app_mod.app)
    r_list = client.get("/api/editions")
    assert r_list.status_code == 200
    assert len(r_list.json()["editions"]) == 1

    # Pin & hide controls
    first_story = ed["sections"]["Top Stories"][0]
    cid = first_story["cluster_id"]
    r_pin = client.patch(f"/api/editions/{ed['id']}/items/{cid}", json={"pinned": True})
    assert r_pin.status_code == 200
    assert r_pin.json()["stats"]["pinned_stories"] == 1

    r_hide = client.patch(f"/api/editions/{ed['id']}/items/{cid}", json={"hidden": True})
    assert r_hide.status_code == 200
    assert r_hide.json()["stats"]["hidden_stories"] == 1

    r_restore = client.patch(f"/api/editions/{ed['id']}/items/{cid}", json={"hidden": False})
    assert r_restore.status_code == 200
    assert r_restore.json()["stats"]["hidden_stories"] == 0

    r_pub = client.post(f"/api/editions/{ed['id']}/publish")
    assert r_pub.status_code == 200
    assert r_pub.json()["status"] == "published"

    r_html = client.get(f"/api/editions/{ed['id']}/export/html")
    assert r_html.status_code == 200
    assert "attachment;" in r_html.headers.get("content-disposition", "")
