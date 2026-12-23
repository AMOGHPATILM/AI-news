"""Transparent ranking formula based on source breadth, source quality, impact, and recency."""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

from backend.config import SOURCE_BY_ID
from backend.pipeline.normalize import parse_datetime_utc

HIGH_IMPACT_RE = re.compile(
    r"\b("
    r"gpt-?\d|claude\s+\w+|gemini\s+\w+|llama\s*\d|deepseek|mistral|o[134]-?|"
    r"billion|acquisition|acquires|ban|eu ai act|congress|senate|lawsuit|settlement|"
    r"breakthrough|millennium|frontier|open-weight|blackwell|rubin|scandal|"
    r"cyberattack|cybersecurity|safety|regulation|export control|ipo|layoffs"
    r")\b",
    re.IGNORECASE,
)


def score_cluster(
    articles: list[dict[str, Any]],
    primary: dict[str, Any],
    domain_count: int,
    hn_points: int,
    hn_comments: int,
    window_start: datetime,
    window_end: datetime,
) -> dict[str, Any]:
    """Return normalized 0-100 composite score and transparent component breakdown."""
    # 1. Source breadth (0-100): rewards independent multi-outlet corroboration.
    breadth_score = min(100.0, (math.log2(max(1, domain_count)) / math.log2(6.0)) * 100.0)
    if domain_count >= 2:
        breadth_score = max(breadth_score, 45.0)

    # 2. Source quality (0-100): blend of highest tier source and mean tier.
    tiers = []
    for a in articles:
        src = SOURCE_BY_ID.get(a["source_id"])
        tiers.append(src.quality_tier if src else 3.0)
    max_tier = max(tiers) if tiers else 3.0
    avg_tier = sum(tiers) / len(tiers) if tiers else 3.0
    quality_score = min(100.0, ((0.65 * max_tier + 0.35 * avg_tier) / 5.0) * 100.0)

    # 3. Impact score (0-100): HN discussion + official lab launch + high-impact cues.
    hn_signal = 0.0
    if hn_points > 0:
        hn_signal = min(65.0, math.log1p(hn_points) / math.log1p(600) * 55.0)
    if hn_comments > 0:
        hn_signal += min(20.0, math.log1p(hn_comments) / math.log1p(300) * 20.0)

    has_official_lab = any(
        SOURCE_BY_ID.get(a["source_id"]) and SOURCE_BY_ID[a["source_id"]].category == "official_lab"
        for a in articles
    )
    lab_bonus = 24.0 if has_official_lab else 0.0

    impact_matches = len(HIGH_IMPACT_RE.findall(primary.get("title") or ""))
    keyword_bonus = min(30.0, impact_matches * 12.0)

    # Raw arXiv preprints without press or HN pickup stay modestly scored so journalism leads Top Stories.
    is_pure_arxiv = len(articles) == 1 and primary.get("source_id") == "arxiv_api"
    metadata_only = (
        len(articles) == 1 and primary.get("published_source") == "gdelt_doc_2"
    )
    impact_score = min(100.0, hn_signal + lab_bonus + keyword_bonus)
    if is_pure_arxiv:
        impact_score = min(impact_score, 32.0)
    if metadata_only:
        impact_score = min(impact_score, 42.0)

    # 4. Recency score (0-100): gentle linear decay across the selected window.
    dt = parse_datetime_utc(primary.get("published_at")) or window_end
    span_seconds = max(3600.0, (window_end - window_start).total_seconds())
    age_seconds = max(0.0, (window_end.astimezone(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds())
    recency_score = max(10.0, min(100.0, (1.0 - (age_seconds / span_seconds)) * 90.0 + 10.0))

    total_score = (
        0.30 * breadth_score
        + 0.28 * quality_score
        + 0.30 * impact_score
        + 0.12 * recency_score
    )
    if is_pure_arxiv:
        total_score *= 0.78
    if metadata_only:
        total_score *= 0.88

    return {
        "breadth_score": round(breadth_score, 1),
        "quality_score": round(quality_score, 1),
        "impact_score": round(impact_score, 1),
        "recency_score": round(recency_score, 1),
        "total_score": round(min(100.0, total_score), 1),
        "breakdown": {
            "weights": {"sources": 0.30, "quality": 0.28, "impact": 0.30, "recency": 0.12},
            "unique_domains": domain_count,
            "max_source_tier": round(max_tier, 1),
            "avg_source_tier": round(avg_tier, 2),
            "hn_points": hn_points,
            "hn_comments": hn_comments,
            "official_lab_source": has_official_lab,
            "metadata_only": metadata_only,
        },
    }
