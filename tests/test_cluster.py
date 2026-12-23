"""Unit tests for deduplication and cross-source story clustering."""

from backend.pipeline.cluster import cluster_articles
from backend.pipeline.normalize import compute_content_hash


def _art(
    source_id: str,
    title: str,
    url: str,
    date: str,
    summary: str = "",
    arxiv_id: str | None = None,
    hn_points: int = 0,
):
    return {
        "source_id": source_id,
        "source_name": source_id,
        "source_domain": url.split("/")[2],
        "canonical_url": url,
        "url": url,
        "title": title,
        "raw_summary": summary,
        "published_at": date,
        "published_source": "rss",
        "content_hash": compute_content_hash(title, url),
        "arxiv_id": arxiv_id,
        "hn_points": hn_points,
        "hn_comments": 0,
    }


def test_clusters_same_story_across_multiple_sources():
    articles = [
        _art(
            "anthropic_news_mirror",
            "Introducing Claude Opus 5.6 and Claude Sonnet 5.6",
            "https://anthropic.com/news/claude-5-6",
            "2026-12-21T16:00:00+00:00",
            "Anthropic introduces Claude Opus 5.6 and Sonnet 5.6 with improved coding and 3D reasoning.",
        ),
        _art(
            "techcrunch_ai",
            "Anthropic releases new Claude Opus 5.6 and Sonnet 5.6 models",
            "https://techcrunch.com/2026/12/21/anthropic-claude-5-6",
            "2026-12-21T17:30:00+00:00",
            "Anthropic unveiled Claude Opus 5.6 and Sonnet 5.6 today.",
            hn_points=420,
        ),
        _art(
            "theverge_ai",
            "Grammarly settles lawsuit from authors over AI feature",
            "https://theverge.com/2026/12/23/grammarly-lawsuit",
            "2026-12-23T10:00:00+00:00",
            "Grammarly reached a settlement in an author copyright lawsuit.",
        ),
    ]
    clusters = cluster_articles(articles)
    assert len(clusters) == 2
    sizes = sorted(len(c.articles) for c in clusters)
    assert sizes == [1, 2]
    merged = max(clusters, key=lambda c: len(c.articles))
    assert merged.hn_points == 420
    assert merged.domain_count == 2


def test_does_not_merge_distinct_arxiv_papers():
    a1 = _art(
        "arxiv_api",
        "Scaling Reasoning Models with Sparse Verification",
        "https://arxiv.org/abs/2612.00001",
        "2026-12-20T00:00:00+00:00",
        "We study sparse verification for reasoning models.",
        arxiv_id="2612.00001",
    )
    a2 = _art(
        "arxiv_api",
        "Scaling Reasoning Models with Dense Verification",
        "https://arxiv.org/abs/2612.00002",
        "2026-12-20T00:00:00+00:00",
        "We study dense verification for reasoning models.",
        arxiv_id="2612.00002",
    )
    clusters = cluster_articles([a1, a2])
    assert len(clusters) == 2


def test_deduplicates_exact_arxiv_id_from_hn_and_arxiv():
    a1 = _art(
        "arxiv_api",
        "Sparse Transformers at Scale",
        "https://arxiv.org/abs/2612.11111",
        "2026-12-19T00:00:00+00:00",
        "Full abstract from arXiv API describing sparse transformers.",
        arxiv_id="2612.11111",
    )
    a2 = _art(
        "hacker_news",
        "Sparse Transformers at Scale [pdf]",
        "https://arxiv.org/abs/2612.11111",
        "2026-12-20T00:00:00+00:00",
        "Discussion on Hacker News (310 points, 85 comments).",
        arxiv_id="2612.11111",
        hn_points=310,
    )
    clusters = cluster_articles([a1, a2])
    assert len(clusters) == 1
    assert clusters[0].hn_points == 310
    assert clusters[0].primary_article["source_id"] == "arxiv_api"
