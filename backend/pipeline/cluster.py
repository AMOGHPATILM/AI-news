"""Two-stage deduplication and cross-source story clustering."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from backend.config import SOURCE_BY_ID
from backend.pipeline.normalize import parse_datetime_utc

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "as", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could", "should",
    "may", "might", "can", "it", "its", "this", "that", "these", "those", "into",
    "over", "after", "before", "about", "more", "new", "says", "said", "how",
    "why", "what", "when", "where", "who", "up", "out", "now", "just", "all",
    "also", "than", "their", "they", "our", "your", "his", "her", "we", "you",
    "ai", "artificial", "intelligence", "model", "models", "llm", "llms", "report",
    "news", "announces", "announced", "launches", "launched", "introduces",
    "introduced", "introducing", "release", "releases", "released", "blog",
    "post", "via", "using", "show", "hn", "ask", "discussion", "year", "years",
    "company", "companies", "tech", "technology", "first", "next", "make", "makes",
}

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9.\-+]*")


def _informative_tokens(text: str) -> set[str]:
    tokens = TOKEN_RE.findall(text.lower())
    return {t for t in tokens if len(t) >= 3 and t not in STOPWORDS}


def _is_stub_summary(article: dict[str, Any]) -> bool:
    if article.get("published_source") == "gdelt_doc_2":
        return True
    raw = (article.get("raw_summary") or "").strip()
    if not raw:
        return True
    low = raw.lower()
    if low.startswith(("http://", "https://", "gift article: http://", "gift article: https://")):
        return True
    if raw.startswith(("Discussion on Hacker News", "International report indexed by GDELT")):
        return True
    if raw.startswith("Reported by ") and "indexed via Google News" in raw:
        return True
    return False


def _is_google_news_wrapper(article: dict[str, Any]) -> bool:
    url = (article.get("url") or "").lower()
    return article.get("source_id") == "google_news_rss" or "news.google.com/rss/articles/" in url


def _is_pdf_url(url: str) -> bool:
    try:
        return urlparse((url or "").strip()).path.lower().endswith(".pdf")
    except ValueError:
        return False


def _is_twitter_url(url: str) -> bool:
    try:
        host = urlparse((url or "").strip()).netloc.lower()
    except ValueError:
        return False
    for prefix in ("www.", "mobile.", "m."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    return host in ("twitter.com", "x.com")


def _primary_score(article: dict[str, Any]) -> tuple[float, int, int, str]:
    src = SOURCE_BY_ID.get(article["source_id"])
    tier = src.quality_tier if src else 3.0
    url = (article.get("url") or "").strip()
    is_gnews = _is_google_news_wrapper(article)
    is_pdf = _is_pdf_url(url)
    is_twitter = _is_twitter_url(url)
    is_stub = _is_stub_summary(article)

    # Strongly prefer direct readable publisher URLs over wrappers, PDFs, and X/Twitter links.
    if is_gnews:
        tier -= 2.5
    if is_pdf:
        tier -= 1.5
    if is_twitter:
        tier -= 1.8

    summary_bonus = 0 if (is_gnews or is_pdf or is_twitter or is_stub) else 1
    summary_len = 0 if is_stub else min(len(article.get("raw_summary") or ""), 800)
    return (tier + (0.6 if summary_bonus else 0.0), summary_bonus, summary_len, article.get("published_at", ""))


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


@dataclass
class StoryClusterDraft:
    cluster_key: str
    articles: list[dict[str, Any]] = field(default_factory=list)
    primary_article: dict[str, Any] | None = None
    primary_date: str = ""
    latest_date: str = ""
    domain_count: int = 1
    hn_points: int = 0
    hn_comments: int = 0


def cluster_articles(
    articles: list[dict[str, Any]],
    similarity_threshold: float = 0.28,
    max_date_gap_days: int = 7,
) -> list[StoryClusterDraft]:
    """Deduplicate identical items and cluster multi-source coverage of the same story."""
    if not articles:
        return []

    n = len(articles)
    uf = _UnionFind(n)

    parsed_dates: list[datetime | None] = [parse_datetime_utc(a.get("published_at")) for a in articles]
    title_tokens: list[set[str]] = [_informative_tokens(a.get("title") or "") for a in articles]

    # Stage 1: Exact merges (canonical URL, arXiv ID, normalized title hash).
    by_url: dict[str, int] = {}
    by_arxiv: dict[str, int] = {}
    by_hash: dict[str, int] = {}
    for i, a in enumerate(articles):
        cu = a.get("canonical_url") or ""
        if cu:
            if cu in by_url:
                uf.union(i, by_url[cu])
            else:
                by_url[cu] = i
        ax = a.get("arxiv_id") or ""
        if ax:
            if ax in by_arxiv:
                uf.union(i, by_arxiv[ax])
            else:
                by_arxiv[ax] = i
        ch = a.get("content_hash") or ""
        if ch:
            if ch in by_hash:
                other = by_hash[ch]
                ax_i = a.get("arxiv_id")
                ax_o = articles[other].get("arxiv_id")
                if not (ax_i and ax_o and ax_i != ax_o):
                    uf.union(i, other)
            else:
                by_hash[ch] = i

    # Stage 2: Semantic headline similarity gated by date proximity + shared rare tokens.
    if n > 1:
        corpus = [
            f"{a.get('title', '')} {a.get('title', '')} {(a.get('raw_summary') or '')[:180]}"
            if not _is_stub_summary(a)
            else a.get("title", "")
            for a in articles
        ]
        try:
            vec = TfidfVectorizer(
                lowercase=True,
                token_pattern=r"(?u)\b[a-z0-9][a-z0-9.\-+]*\b",
                ngram_range=(1, 2),
                min_df=1,
                max_df=0.45 if n >= 15 else 1.0,
                sublinear_tf=True,
                stop_words="english",
            )
            matrix = vec.fit_transform(corpus)
            # Block by rough cosine similarity in chunks to stay fast & bounded in memory.
            chunk_size = 250
            for start in range(0, n, chunk_size):
                end = min(start + chunk_size, n)
                sims = cosine_similarity(matrix[start:end], matrix)
                for row_offset in range(end - start):
                    i = start + row_offset
                    if not title_tokens[i]:
                        continue
                    row = sims[row_offset]
                    cand_indices = np.where(row >= similarity_threshold)[0]
                    for j in cand_indices:
                        if j <= i:
                            continue
                        if uf.find(i) == uf.find(j):
                            continue
                        dt_i, dt_j = parsed_dates[i], parsed_dates[j]
                        if dt_i and dt_j and abs((dt_i - dt_j).days) > max_date_gap_days:
                            continue
                        # Avoid falsely merging distinct arXiv papers unless they share exact arXiv ID.
                        if articles[i].get("arxiv_id") and articles[j].get("arxiv_id"):
                            continue
                        overlap = title_tokens[i] & title_tokens[j]
                        if len(overlap) < 2 and row[j] < 0.55:
                            continue
                        min_len = max(1, min(len(title_tokens[i]), len(title_tokens[j])))
                        jaccard = len(overlap) / max(1, len(title_tokens[i] | title_tokens[j]))
                        if jaccard >= 0.25 or len(overlap) / min_len >= 0.45 or row[j] >= 0.52:
                            uf.union(i, j)
        except ValueError:
            pass

    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for i, a in enumerate(articles):
        groups[uf.find(i)].append(a)

    drafts: list[StoryClusterDraft] = []
    for members in groups.values():
        # Preserve max HN engagement across all merged records even if canonical URL collapses them.
        hn_points = max(int(m.get("hn_points") or 0) for m in members)
        hn_comments = max(int(m.get("hn_comments") or 0) for m in members)
        # Deduplicate exact canonical URLs within group just in case.
        seen_cu: set[str] = set()
        unique_members: list[dict[str, Any]] = []
        for m in sorted(members, key=_primary_score, reverse=True):
            cu = m.get("canonical_url") or m.get("url") or ""
            if cu in seen_cu:
                continue
            seen_cu.add(cu)
            unique_members.append(m)

        primary = unique_members[0]
        dates = [m["published_at"] for m in unique_members if m.get("published_at")]
        primary_date = min(dates) if dates else primary.get("published_at", "")
        latest_date = max(dates) if dates else primary_date
        domains = {m.get("source_domain") or m.get("source_id") for m in unique_members}

        # Stable cluster key anchored on earliest/primary canonical URL for override persistence.
        key_seed = primary.get("arxiv_id") or primary.get("canonical_url") or primary.get("title", "")
        cluster_key = hashlib.sha256(key_seed.encode("utf-8")).hexdigest()[:24]

        drafts.append(
            StoryClusterDraft(
                cluster_key=cluster_key,
                articles=unique_members,
                primary_article=primary,
                primary_date=primary_date,
                latest_date=latest_date,
                domain_count=len(domains),
                hn_points=hn_points,
                hn_comments=hn_comments,
            )
        )

    return drafts
