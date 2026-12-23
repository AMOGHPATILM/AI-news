"""Unit tests for region/section classification, ranking, and extractive summaries."""

from datetime import datetime, timedelta, timezone

from backend.pipeline.classify import classify_region, classify_section
from backend.pipeline.rank import score_cluster
from backend.pipeline.summarize import extractive_summary


def test_region_and_section_classification():
    india_art = {
        "source_id": "techcrunch_ai",
        "title": "Indian nonprofit asks competition regulator to block AI assistant on WhatsApp",
        "raw_summary": "A policy dispute in New Delhi over competition rules for AI assistants.",
        "region": "North America",
        "published_source": "rss",
    }
    region = classify_region([india_art], india_art)
    assert region == "India & South Asia"
    section = classify_section([india_art], india_art, region)
    assert section == "Policy"

    arxiv_art = {
        "source_id": "arxiv_api",
        "title": "Benchmarking Long-Context Reasoning in Transformers",
        "raw_summary": "We introduce a new benchmark for evaluating reasoning.",
        "region": "Global",
        "arxiv_id": "2612.55555",
        "published_source": "arxiv_api",
    }
    assert classify_section([arxiv_art], arxiv_art, "Global") == "Research"


def test_ranking_rewards_multi_source_official_and_impact():
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=30)

    big_story = [
        {
            "source_id": "openai_news",
            "title": "OpenAI introduces frontier GPT-5 reasoning model",
            "published_at": now.isoformat(),
            "published_source": "rss",
        },
        {
            "source_id": "techcrunch_ai",
            "title": "OpenAI launches GPT-5",
            "published_at": now.isoformat(),
            "published_source": "rss",
        },
        {
            "source_id": "theverge_ai",
            "title": "OpenAI GPT-5 release details",
            "published_at": now.isoformat(),
            "published_source": "rss",
        },
    ]
    small_paper = [
        {
            "source_id": "arxiv_api",
            "title": "A small ablation note on toy tasks",
            "published_at": (now - timedelta(days=20)).isoformat(),
            "published_source": "arxiv_api",
        }
    ]

    s_big = score_cluster(big_story, big_story[0], 3, 550, 220, start, now)
    s_small = score_cluster(small_paper, small_paper[0], 1, 0, 0, start, now)
    assert s_big["total_score"] > s_small["total_score"] + 25


def test_extractive_summary_uses_original_sentences():
    art = {
        "source_id": "google_deepmind",
        "source_name": "Google DeepMind",
        "published_at": "2026-12-20T00:00:00+00:00",
        "raw_summary": (
            "DeepMind unveiled a real-time oversight system for autonomous AI agents. "
            "The framework monitors tool calls and flags unsafe actions before execution. "
            "Researchers tested it across five enterprise workflows with low latency. "
            "Additional appendix benchmarks are published separately."
        ),
    }
    summary = extractive_summary([art], art)
    assert "DeepMind unveiled a real-time oversight system" in summary
    assert "monitors tool calls" in summary
    assert "Additional appendix" not in summary
