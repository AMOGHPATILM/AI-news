"""Tests for Company Blogs registry and /api/blogs endpoint."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from backend import app as app_mod
from backend.db import connect, init_db, upsert_article


def test_company_blogs_endpoint_filters_by_company_and_query(tmp_path, monkeypatch):
    db_file = tmp_path / "blogs_test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    init_db(db_file)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    with connect(db_file) as conn:
        upsert_article(
            conn,
            {
                "source_id": "cloudflare_blog",
                "source_name": "Cloudflare Blog",
                "source_domain": "blog.cloudflare.com",
                "canonical_url": "https://blog.cloudflare.com/workers-ai-test",
                "url": "https://blog.cloudflare.com/workers-ai-test",
                "title": "Running fast open models on Cloudflare Workers AI",
                "raw_summary": "Cloudflare launched lower-latency inference at the edge.",
                "published_at": now,
                "content_hash": "cf_hash_1",
            },
        )
        upsert_article(
            conn,
            {
                "source_id": "engineering_meta",
                "source_name": "Engineering at Meta",
                "source_domain": "engineering.fb.com",
                "canonical_url": "https://engineering.fb.com/pytorch-distributed-test",
                "url": "https://engineering.fb.com/pytorch-distributed-test",
                "title": "Scaling PyTorch training clusters efficiently",
                "raw_summary": "Meta engineering shares lessons from large-scale GPU training.",
                "published_at": now,
                "content_hash": "meta_hash_1",
            },
        )

    client = TestClient(app_mod.app)
    r_all = client.get("/api/blogs")
    assert r_all.status_code == 200
    body = r_all.json()
    assert body["total_posts"] == 2
    assert len(body["companies"]) >= 16

    r_cf = client.get("/api/blogs?company=Cloudflare")
    assert r_cf.status_code == 200
    assert len(r_cf.json()["posts"]) == 1
    assert r_cf.json()["posts"][0]["company"] == "Cloudflare"

    r_q = client.get("/api/blogs?q=PyTorch")
    assert r_q.status_code == 200
    assert len(r_q.json()["posts"]) == 1
    assert r_q.json()["posts"][0]["company"] == "Meta"
