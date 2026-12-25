"""Builds grounded Monthly Magazine issues for any YYYY-MM directly from SQLite."""

from __future__ import annotations

import asyncio
import calendar
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import SOURCE_BY_ID, SOURCES
from backend.db import connect, get_source_health_snapshot, init_db
from backend.pipeline.classify import NON_US_REGIONS, classify_region, classify_section
from backend.pipeline.cluster import cluster_articles
from backend.pipeline.normalize import is_ai_relevant
from backend.pipeline.rank import score_cluster
from backend.pipeline.summarize import summarize_cluster
from backend.reader import COMPANY_NAME_MAP

CHAPTER_LIMITS: dict[str, int] = {
    "Models & Products": 6,
    "Research": 6,
    "Business": 5,
    "Policy": 5,
    "Around the World": 6,
}

COMPANY_MENTION_TERMS: tuple[tuple[str, str], ...] = (
    ("OpenAI", "openai"),
    ("Anthropic", "anthropic"),
    ("Google / DeepMind", "gemini"),
    ("Google / DeepMind", "deepmind"),
    ("NVIDIA", "nvidia"),
    ("Meta", "meta "),
    ("Mistral", "mistral"),
    ("DeepSeek", "deepseek"),
    ("Microsoft", "microsoft"),
    ("AWS / Amazon", "bedrock"),
    ("Hugging Face", "hugging face"),
    ("xAI", "grok"),
    ("Apple", "apple "),
)


def parse_year_month(year_month: str) -> tuple[int, int, datetime, datetime]:
    parts = year_month.strip().split("-")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError("year_month must be in YYYY-MM format (e.g. 2026-11)")
    year, month = int(parts[0]), int(parts[1])
    if month < 1 or month > 12 or year < 2007 or year > 2100:
        raise ValueError("Invalid year or month")
    last_day = calendar.monthrange(year, month)[1]
    ws = datetime(year, month, 1, 0, 0, 0, tzinfo=timezone.utc)
    we = datetime(year, month, last_day, 23, 59, 59, tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    if we > now:
        we = now
    return year, month, ws, we


def list_available_months(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT substr(published_at, 1, 7) AS ym, COUNT(*) AS cnt
            FROM articles
            WHERE length(published_at) >= 7
            GROUP BY ym
            HAVING ym GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'
            ORDER BY ym DESC
            """
        ).fetchall()
    out = []
    for r in rows:
        try:
            year, month, ws, _ = parse_year_month(r["ym"])
        except ValueError:
            continue
        out.append(
            {
                "year_month": r["ym"],
                "label": ws.strftime("%B %Y"),
                "issue_label": f"Vol. {year} · No. {month:02d}",
                "article_count": int(r["cnt"]),
            }
        )
    return out


async def build_magazine_issue(
    year_month: str,
    db_path: Path | str | None = None,
    allow_llm: bool = False,
) -> dict[str, Any]:
    """Assemble a complete, grounded Monthly Magazine issue for YYYY-MM."""
    init_db(db_path)
    year, month, ws, we = parse_year_month(year_month)
    ws_iso = ws.replace(microsecond=0).isoformat()
    we_iso = we.replace(microsecond=0).isoformat()
    month_name = ws.strftime("%B %Y")

    blog_source_ids = {s.id for s in SOURCES if s.category in ("official_lab", "engineering_blog")}

    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT a.*, s.category AS source_category
            FROM articles a
            LEFT JOIN sources s ON s.id = a.source_id
            WHERE a.published_at >= ? AND a.published_at <= ?
            ORDER BY a.published_at DESC
            """,
            (ws_iso, we_iso),
        ).fetchall()
        all_rows = [dict(r) for r in rows]

        # Per-source counts inside this specific month for honest transparency table.
        src_month_counts: dict[str, int] = Counter(r["source_id"] for r in all_rows)
        src_month_oldest: dict[str, str] = {}
        for r in all_rows:
            sid = r["source_id"]
            dt_s = (r.get("published_at") or "")[:10]
            if dt_s and (sid not in src_month_oldest or dt_s < src_month_oldest[sid]):
                src_month_oldest[sid] = dt_s
        latest_health = get_source_health_snapshot(conn)
        cluster_rows = conn.execute(
            """
            SELECT article_id, cluster_id
            FROM story_cluster_articles
            ORDER BY is_primary DESC, cluster_id DESC
            """
        ).fetchall()
        cluster_id_by_article: dict[int, int] = {}
        for cr in cluster_rows:
            aid = int(cr["article_id"])
            if aid not in cluster_id_by_article:
                cluster_id_by_article[aid] = int(cr["cluster_id"])

    # Separate AI news items vs official company tech/engineering blogs.
    news_articles = [
        r for r in all_rows
        if r.get("source_category") != "engineering_blog"
        or is_ai_relevant(r.get("title") or "", r.get("raw_summary") or "")
    ]
    blog_articles = [r for r in all_rows if r["source_id"] in blog_source_ids]

    drafts = cluster_articles(news_articles)
    drafts.sort(
        key=lambda d: (
            d.domain_count,
            d.hn_points,
            SOURCE_BY_ID.get(d.primary_article["source_id"]).quality_tier
            if SOURCE_BY_ID.get(d.primary_article["source_id"])
            else 3.0,
            d.latest_date,
        ),
        reverse=True,
    )

    llm_sem = asyncio.Semaphore(4)

    def _is_gnews(a: dict[str, Any]) -> bool:
        return a.get("source_id") == "google_news_rss" or "news.google.com/rss/articles/" in (a.get("url") or "").lower()

    async def _score_one(d):
        primary = d.primary_article
        region = classify_region(d.articles, primary)
        section = classify_section(d.articles, primary, region)
        sc = score_cluster(
            articles=d.articles,
            primary=primary,
            domain_count=d.domain_count,
            hn_points=d.hn_points,
            hn_comments=d.hn_comments,
            window_start=ws,
            window_end=we,
        )
        async with llm_sem:
            summary, method = await summarize_cluster(d.articles, primary, allow_llm=allow_llm)

        # Prefer direct non-GNews sources first in both sources & alternate_sources.
        ordered_articles = sorted(
            d.articles,
            key=lambda a: (1 if _is_gnews(a) else 0, 0 if a["id"] == primary["id"] else 1),
        )
        sources_list = []
        seen_labels = set()
        alternate_sources = []
        for a in ordered_articles:
            alternate_sources.append(
                {
                    "article_id": a["id"],
                    "source_id": a["source_id"],
                    "source_name": a["source_name"],
                    "url": a["url"],
                    "is_primary": a["id"] == primary["id"],
                }
            )
            lbl = (
                a["source_domain"]
                if a["source_id"] == "hacker_news" and a["source_domain"] != "news.ycombinator.com"
                else a["source_name"]
            )
            if lbl in seen_labels:
                continue
            seen_labels.add(lbl)
            sources_list.append(
                {
                    "article_id": a["id"],
                    "source_id": a["source_id"],
                    "label": lbl,
                    "url": a["url"],
                    "published_at": a["published_at"][:10],
                    "hn_discussion_url": f"https://news.ycombinator.com/item?id={a['hn_object_id']}"
                    if a.get("hn_object_id")
                    else None,
                }
            )

        linked_cluster_id = cluster_id_by_article.get(int(primary["id"]))
        if linked_cluster_id is None:
            for a in ordered_articles:
                cid = cluster_id_by_article.get(int(a["id"]))
                if cid is not None:
                    linked_cluster_id = cid
                    break

        return {
            "article_id": primary["id"],
            "cluster_id": linked_cluster_id,
            "cluster_key": d.cluster_key,
            "headline": primary["title"],
            "summary": summary,
            "summary_method": method,
            "date": (d.primary_date or primary.get("published_at") or "")[:10],
            "region": region,
            "section": section,
            "total_score": sc["total_score"],
            "quality_score": sc["quality_score"],
            "impact_score": sc["impact_score"],
            "breadth_score": sc["breadth_score"],
            "domain_count": d.domain_count,
            "hn_points": d.hn_points,
            "hn_comments": d.hn_comments,
            "sources": sources_list[:5],
            "alternate_sources": alternate_sources,
            "primary_url": primary["url"],
            "is_arxiv": primary.get("source_id") == "arxiv_api",
            "is_official_blog": False,
        }

    scored = await asyncio.gather(*[_score_one(d) for d in drafts[:260]])
    scored.sort(key=lambda c: c["total_score"], reverse=True)

    # 1. Defining Top 5 stories (prefer multi-source & high-impact non-stub articles).
    defining: list[dict[str, Any]] = []
    used_keys: set[str] = set()
    for c in scored:
        if len(defining) >= 5:
            break
        if c["is_arxiv"] and c["domain_count"] < 2 and c["hn_points"] < 80:
            continue
        defining.append(c)
        used_keys.add(c["cluster_key"])

    # 2. Curated chapters (no duplicates with defining 5).
    chapters: dict[str, list[dict[str, Any]]] = {k: [] for k in CHAPTER_LIMITS}
    for c in scored:
        if c["cluster_key"] in used_keys:
            continue
        sec = c["section"]
        if sec in chapters and len(chapters[sec]) < CHAPTER_LIMITS[sec]:
            chapters[sec].append(c)
            used_keys.add(c["cluster_key"])

    # Ensure Around the World includes strong non-US stories even if tagged Policy/Business.
    for c in scored:
        if len(chapters["Around the World"]) >= CHAPTER_LIMITS["Around the World"]:
            break
        if c["cluster_key"] in used_keys:
            continue
        if c["region"] in NON_US_REGIONS:
            chapters["Around the World"].append(c)
            used_keys.add(c["cluster_key"])

    # 3. Inside Company Engineering Blogs (diverse companies, newest/highest HN first).
    blog_articles_sorted = sorted(
        blog_articles,
        key=lambda a: (int(a.get("hn_points") or 0) > 0, int(a.get("hn_points") or 0), a.get("published_at") or ""),
        reverse=True,
    )
    company_blogs: list[dict[str, Any]] = []
    seen_blog_comp: set[str] = set()
    seen_blog_urls: set[str] = set()
    for b in blog_articles_sorted:
        comp = COMPANY_NAME_MAP.get(b["source_id"], b["source_name"])
        if comp in seen_blog_comp or b["canonical_url"] in seen_blog_urls:
            continue
        seen_blog_comp.add(comp)
        seen_blog_urls.add(b["canonical_url"])
        company_blogs.append(
            {
                "article_id": b["id"],
                "cluster_id": cluster_id_by_article.get(int(b["id"])),
                "company": comp,
                "source_name": b["source_name"],
                "title": b["title"],
                "summary": (b.get("raw_summary") or "")[:320],
                "date": (b.get("published_at") or "")[:10],
                "url": b["url"],
                "hn_points": int(b.get("hn_points") or 0),
                "alternate_sources": [],
                "is_official_blog": True,
            }
        )
        if len(company_blogs) >= 10:
            break

    # 4. Chronological Month Timeline (top 12 milestones sorted oldest -> newest).
    timeline_candidates = defining + [s for lst in chapters.values() for s in lst[:2]]
    timeline_seen: set[str] = set()
    timeline_unique = []
    for t in timeline_candidates:
        if t["cluster_key"] in timeline_seen:
            continue
        timeline_seen.add(t["cluster_key"])
        timeline_unique.append(t)
    timeline_unique.sort(key=lambda x: x["total_score"], reverse=True)
    timeline = sorted(
        timeline_unique[:12],
        key=lambda x: (x["date"], -x["total_score"]),
    )
    timeline_out = [
        {
            "article_id": t["article_id"],
            "cluster_id": t["cluster_id"],
            "date": t["date"],
            "headline": t["headline"],
            "section": t["section"],
            "region": t["region"],
            "url": t["primary_url"],
            "hn_points": t["hn_points"],
            "alternate_sources": t["alternate_sources"],
            "is_official_blog": False,
        }
        for t in timeline
    ]

    # 5. Grounded analytics ("Month in Numbers").
    region_counts: Counter[str] = Counter(c["region"] for c in scored)
    total_scored = max(1, sum(region_counts.values()))
    region_breakdown = [
        {"region": reg, "count": cnt, "pct": round(cnt / total_scored * 100)}
        for reg, cnt in region_counts.most_common()
    ]

    company_mentions: Counter[str] = Counter()
    for r in all_rows:
        txt = f" {r.get('title', '').lower()} "
        matched_here = set()
        for label, kw in COMPANY_MENTION_TERMS:
            if kw in txt and label not in matched_here:
                company_mentions[label] += 1
                matched_here.add(label)
    top_companies = [
        {"company": k, "mentions": v}
        for k, v in company_mentions.most_common(8)
    ]

    # Honest per-source coverage report for this month.
    source_rows = []
    covered_sources = 0
    for s in SOURCES:
        cnt = src_month_counts.get(s.id, 0)
        if cnt > 0:
            covered_sources += 1
        note = ""
        if cnt == 0:
            if s.source_type == "api_gdelt":
                note = "Outside GDELT ~90-day API window."
            elif s.source_type in ("rss", "mirror_rss"):
                note = "Rolling RSS feed did not reach this month."
            else:
                note = "No matching items indexed for this month."
        elif s.source_type == "api_gnews_rss":
            note = "Date-exact Google News RSS search."
        elif s.source_type == "api_hn":
            note = "Date-exact Hacker News Algolia archive."
        elif s.source_type == "api_arxiv":
            note = "Date-exact arXiv preprint search."
        source_rows.append(
            {
                "id": s.id,
                "name": s.name,
                "category": s.category,
                "count": cnt,
                "oldest_in_month": src_month_oldest.get(s.id),
                "status": "covered" if cnt > 0 else "gap",
                "note": note or "Entries stored in local SQLite.",
            }
        )
    source_rows.sort(key=lambda x: (-x["count"], x["name"]))

    unique_domains = len({r.get("source_domain") for r in all_rows if r.get("source_domain")})
    official_lab_posts = sum(1 for r in all_rows if r.get("source_category") == "official_lab")
    eng_blog_posts = sum(1 for r in all_rows if r.get("source_category") == "engineering_blog")

    return {
        "year_month": f"{year:04d}-{month:02d}",
        "month_label": month_name,
        "issue_label": f"Vol. {year} · No. {month:02d}",
        "window_start": ws.date().isoformat(),
        "window_end": we.date().isoformat(),
        "is_current_month": (year == datetime.now(timezone.utc).year and month == datetime.now(timezone.utc).month),
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "stats": {
            "total_articles": len(all_rows),
            "unique_clusters": len(drafts),
            "unique_domains": unique_domains,
            "sources_with_data": covered_sources,
            "sources_total": len(SOURCES),
            "official_lab_posts": official_lab_posts,
            "engineering_blog_posts": eng_blog_posts,
            "curated_stories": len(defining) + sum(len(v) for v in chapters.values()) + len(company_blogs),
        },
        "region_breakdown": region_breakdown,
        "top_companies": top_companies,
        "defining_stories": defining,
        "chapters": chapters,
        "company_blogs": company_blogs,
        "timeline": timeline_out,
        "source_coverage": source_rows,
        "available_months": list_available_months(db_path),
        "latest_health_summary": latest_health.get("summary", {}),
    }
