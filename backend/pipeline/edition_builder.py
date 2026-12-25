"""Builds ranked newspaper editions from stored SQLite articles and preserves editorial overrides."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend.config import SECTIONS, SOURCE_BY_ID
from backend.db import connect, get_source_health_snapshot, init_db, utc_now_iso
from backend.pipeline.classify import NON_US_REGIONS, classify_region, classify_section
from backend.pipeline.cluster import cluster_articles
from backend.pipeline.rank import score_cluster
from backend.pipeline.summarize import summarize_cluster

# Target section capacities keep every edition crisp and scannable like a broadsheet.
SECTION_LIMITS: dict[str, int] = {
    "Top Stories": 8,
    "Models & Products": 14,
    "Research": 14,
    "Business": 12,
    "Policy": 12,
    "Around the World": 16,
}


def _format_subtitle(ws: datetime, we: datetime, days: int, explicit_dates: bool) -> str:
    if explicit_dates and ws.day == 1 and ws.year == we.year and ws.month == we.month:
        return f"{ws.strftime('%B %Y')} Edition · {ws.strftime('%b %d')} – {we.strftime('%b %d, %Y')}"
    return f"{days}-Day Global AI Digest · {ws.strftime('%b %d, %Y')} – {we.strftime('%b %d, %Y')}"


async def build_edition(
    range_days: int = 30,
    start_date: str | None = None,
    end_date: str | None = None,
    db_path: Path | str | None = None,
    edition_id: int | None = None,
    fetch_run_id: int | None = None,
    allow_llm: bool = True,
) -> dict[str, Any]:
    """Cluster, classify, rank, summarize, and persist a curated draft edition."""
    from backend.ingest.runner import resolve_window

    init_db(db_path)
    window_start, window_end, resolved_days = resolve_window(range_days, start_date, end_date)
    explicit_dates = bool(start_date)
    ws_iso = window_start.replace(microsecond=0).isoformat()
    we_iso = window_end.replace(microsecond=0).isoformat()
    now_iso = utc_now_iso()
    window_key = (
        f"w{window_start.strftime('%Y%m%d')}_{window_end.strftime('%Y%m%d')}"
        if explicit_dates
        else f"r{resolved_days}"
    )

    from backend.pipeline.normalize import is_ai_relevant

    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT a.*, s.category AS source_category FROM articles a
            LEFT JOIN sources s ON s.id = a.source_id
            WHERE a.published_at >= ? AND a.published_at <= ?
            ORDER BY a.published_at DESC
            """,
            (ws_iso, we_iso),
        ).fetchall()
        articles = [
            dict(r) for r in rows
            if r["source_category"] != "engineering_blog"
            or is_ai_relevant(r["title"] or "", r["raw_summary"] or "")
        ]

        health = get_source_health_snapshot(conn, run_id=fetch_run_id)
        if fetch_run_id is None and health.get("run"):
            fetch_run_id = health["run"]["id"]

    drafts = cluster_articles(articles)

    # Bound LLM concurrency if enabled (extractive is instant & local).
    llm_sem = asyncio.Semaphore(4)

    async def _process(draft):
        primary = draft.primary_article
        region = classify_region(draft.articles, primary)
        section = classify_section(draft.articles, primary, region)
        scores = score_cluster(
            articles=draft.articles,
            primary=primary,
            domain_count=draft.domain_count,
            hn_points=draft.hn_points,
            hn_comments=draft.hn_comments,
            window_start=window_start,
            window_end=window_end,
        )
        async with llm_sem:
            summary, method = await summarize_cluster(
                draft.articles,
                primary,
                allow_llm=allow_llm,
            )
        return {
            "cluster_key": f"{window_key}:{draft.cluster_key}",
            "headline": primary["title"],
            "summary": summary,
            "summary_method": method,
            "primary_date": draft.primary_date,
            "latest_date": draft.latest_date,
            "region": region,
            "section": section,
            "source_count": len(draft.articles),
            "domain_count": draft.domain_count,
            "hn_points": draft.hn_points,
            "hn_comments": draft.hn_comments,
            "articles": draft.articles,
            "primary_article": primary,
            **scores,
        }

    # Process top clusters (scale slightly higher for multi-month/historical editions).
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
    cap = 320 if resolved_days > 60 else 220
    processed = await asyncio.gather(*[_process(d) for d in drafts[:cap]])
    processed.sort(key=lambda c: c["total_score"], reverse=True)

    # Select balanced items per section.
    by_section: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in processed:
        sec = c["section"]
        if len(by_section[sec]) < SECTION_LIMITS[sec]:
            by_section[sec].append(c)

    # Top Stories: top cross-section stories, preferring multi-source & journalism/official labs.
    top_candidates = [
        c for c in processed
        if c["primary_article"].get("source_id") != "arxiv_api" or c["domain_count"] >= 2 or c["hn_points"] >= 60
    ]
    top_stories: list[dict[str, Any]] = []
    used_keys: set[str] = set()
    for c in top_candidates:
        if len(top_stories) >= SECTION_LIMITS["Top Stories"]:
            break
        # Keep Top Stories diverse — avoid more than 2 pure GDELT stubs.
        if c["breakdown"]["metadata_only"] and sum(1 for t in top_stories if t["breakdown"]["metadata_only"]) >= 1:
            continue
        top_stories.append(c)
        used_keys.add(c["cluster_key"])

    # Ensure Around the World surfaces strong non-US stories even if section classification put them in Policy/Business.
    intl_keys = {c["cluster_key"] for c in by_section["Around the World"]}
    for c in processed:
        if len(by_section["Around the World"]) >= SECTION_LIMITS["Around the World"]:
            break
        if c["region"] in NON_US_REGIONS and c["cluster_key"] not in intl_keys:
            by_section["Around the World"].append(c)
            intl_keys.add(c["cluster_key"])

    # Union of all clusters to persist.
    all_selected_map: dict[str, dict[str, Any]] = {}
    for c in top_stories:
        c["is_top_story"] = True
        all_selected_map[c["cluster_key"]] = c
    for sec in ("Models & Products", "Research", "Business", "Policy", "Around the World"):
        for c in by_section[sec]:
            if c["cluster_key"] not in all_selected_map:
                c["is_top_story"] = False
                all_selected_map[c["cluster_key"]] = c

    with connect(db_path) as conn:
        cluster_id_by_key: dict[str, int] = {}
        for ck, c in all_selected_map.items():
            conn.execute(
                """
                INSERT INTO story_clusters (
                    cluster_key, window_start, window_end, range_days,
                    headline, summary, summary_method, primary_date, latest_date,
                    region, section, is_top_story, source_count, domain_count,
                    quality_score, impact_score, breadth_score, recency_score, total_score,
                    hn_points, hn_comments, score_breakdown_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cluster_key) DO UPDATE SET
                    window_start = excluded.window_start,
                    window_end = excluded.window_end,
                    range_days = excluded.range_days,
                    headline = excluded.headline,
                    summary = excluded.summary,
                    summary_method = excluded.summary_method,
                    primary_date = excluded.primary_date,
                    latest_date = excluded.latest_date,
                    region = excluded.region,
                    section = excluded.section,
                    is_top_story = excluded.is_top_story,
                    source_count = excluded.source_count,
                    domain_count = excluded.domain_count,
                    quality_score = excluded.quality_score,
                    impact_score = excluded.impact_score,
                    breadth_score = excluded.breadth_score,
                    recency_score = excluded.recency_score,
                    total_score = excluded.total_score,
                    hn_points = excluded.hn_points,
                    hn_comments = excluded.hn_comments,
                    score_breakdown_json = excluded.score_breakdown_json,
                    created_at = excluded.created_at
                """,
                (
                    ck,
                    ws_iso,
                    we_iso,
                    resolved_days,
                    c["headline"],
                    c["summary"],
                    c["summary_method"],
                    c["primary_date"],
                    c["latest_date"],
                    c["region"],
                    c["section"],
                    int(c["is_top_story"]),
                    c["source_count"],
                    c["domain_count"],
                    c["quality_score"],
                    c["impact_score"],
                    c["breadth_score"],
                    c["recency_score"],
                    c["total_score"],
                    c["hn_points"],
                    c["hn_comments"],
                    json.dumps(c["breakdown"], ensure_ascii=False),
                    now_iso,
                ),
            )
            cid = int(
                conn.execute(
                    "SELECT id FROM story_clusters WHERE cluster_key = ?", (ck,)
                ).fetchone()["id"]
            )
            cluster_id_by_key[ck] = cid
            conn.execute("DELETE FROM story_cluster_articles WHERE cluster_id = ?", (cid,))
            primary_url = c["primary_article"]["canonical_url"]
            for art in c["articles"]:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO story_cluster_articles (cluster_id, article_id, is_primary)
                    VALUES (?, ?, ?)
                    """,
                    (cid, art["id"], int(art["canonical_url"] == primary_url)),
                )

        # Create or update edition.
        subtitle = _format_subtitle(window_start, window_end, resolved_days, explicit_dates)
        if edition_id is None:
            next_issue = int(
                conn.execute("SELECT COALESCE(MAX(issue_number), 0) + 1 AS n FROM editions").fetchone()["n"]
            )
            cur = conn.execute(
                """
                INSERT INTO editions (
                    issue_number, title, subtitle, range_days, window_start, window_end,
                    status, fetch_run_id, source_health_json, created_at, updated_at
                ) VALUES (?, 'The AI Times', ?, ?, ?, ?, 'draft', ?, ?, ?, ?)
                """,
                (
                    next_issue,
                    subtitle,
                    resolved_days,
                    ws_iso,
                    we_iso,
                    fetch_run_id,
                    json.dumps(health, ensure_ascii=False),
                    now_iso,
                    now_iso,
                ),
            )
            edition_id = int(cur.lastrowid)
        else:
            conn.execute(
                """
                UPDATE editions SET
                    subtitle = ?, range_days = ?, window_start = ?, window_end = ?,
                    fetch_run_id = ?, source_health_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (subtitle, resolved_days, ws_iso, we_iso, fetch_run_id, json.dumps(health, ensure_ascii=False), now_iso, edition_id),
            )

        # Preserve any existing pinned/hidden/sort_order overrides on rebuild.
        existing_overrides = {
            r["cluster_id"]: dict(r)
            for r in conn.execute(
                "SELECT * FROM edition_items WHERE edition_id = ?", (edition_id,)
            ).fetchall()
        }

        conn.execute("DELETE FROM edition_items WHERE edition_id = ?", (edition_id,))

        # Assign each cluster its primary display slot (Top Stories takes precedence for front-page leads).
        placed: set[int] = set()
        for idx, c in enumerate(top_stories):
            cid = cluster_id_by_key[c["cluster_key"]]
            ov = existing_overrides.get(cid)
            conn.execute(
                """
                INSERT INTO edition_items (
                    edition_id, cluster_id, section, pinned, hidden, sort_order,
                    custom_headline, custom_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    edition_id,
                    cid,
                    ov["section"] if ov else "Top Stories",
                    int(ov["pinned"]) if ov else 0,
                    int(ov["hidden"]) if ov else 0,
                    int(ov["sort_order"]) if ov else idx,
                    ov["custom_headline"] if ov else None,
                    ov["custom_summary"] if ov else None,
                ),
            )
            placed.add(cid)

        for sec in ("Models & Products", "Research", "Business", "Policy", "Around the World"):
            order = 0
            for c in by_section[sec]:
                cid = cluster_id_by_key[c["cluster_key"]]
                if cid in placed:
                    continue
                ov = existing_overrides.get(cid)
                conn.execute(
                    """
                    INSERT INTO edition_items (
                        edition_id, cluster_id, section, pinned, hidden, sort_order,
                        custom_headline, custom_summary
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        edition_id,
                        cid,
                        ov["section"] if ov else sec,
                        int(ov["pinned"]) if ov else 0,
                        int(ov["hidden"]) if ov else 0,
                        int(ov["sort_order"]) if ov else order,
                        ov["custom_headline"] if ov else None,
                        ov["custom_summary"] if ov else None,
                    ),
                )
                placed.add(cid)
                order += 1

    return get_edition_detail(edition_id, db_path=db_path)


def get_edition_detail(edition_id: int, db_path: Path | str | None = None) -> dict[str, Any]:
    """Load a full edition payload grouped by sections with real source links and health data."""
    with connect(db_path) as conn:
        ed = conn.execute("SELECT * FROM editions WHERE id = ?", (edition_id,)).fetchone()
        if ed is None:
            raise KeyError(f"Edition {edition_id} not found")

        item_rows = conn.execute(
            """
            SELECT ei.*, sc.cluster_key, sc.headline, sc.summary, sc.summary_method,
                   sc.primary_date, sc.latest_date, sc.region, sc.section AS auto_section,
                   sc.is_top_story, sc.source_count, sc.domain_count,
                   sc.quality_score, sc.impact_score, sc.breadth_score,
                   sc.recency_score, sc.total_score, sc.hn_points, sc.hn_comments,
                   sc.score_breakdown_json
            FROM edition_items ei
            JOIN story_clusters sc ON sc.id = ei.cluster_id
            WHERE ei.edition_id = ?
            ORDER BY ei.pinned DESC, ei.sort_order ASC, sc.total_score DESC
            """,
            (edition_id,),
        ).fetchall()

        cluster_ids = [r["cluster_id"] for r in item_rows]
        sources_by_cluster: dict[int, list[dict[str, Any]]] = defaultdict(list)
        if cluster_ids:
            placeholders = ",".join("?" for _ in cluster_ids)
            art_rows = conn.execute(
                f"""
                SELECT sca.cluster_id, sca.is_primary,
                       a.id, a.source_id, a.source_name, a.source_domain,
                       a.url, a.canonical_url, a.title, a.published_at,
                       a.region, a.hn_points, a.hn_comments, a.hn_object_id, a.arxiv_id
                FROM story_cluster_articles sca
                JOIN articles a ON a.id = sca.article_id
                WHERE sca.cluster_id IN ({placeholders})
                ORDER BY sca.is_primary DESC, a.published_at ASC
                """,
                cluster_ids,
            ).fetchall()
            for ar in art_rows:
                item = dict(ar)
                if item.get("hn_object_id"):
                    item["hn_discussion_url"] = f"https://news.ycombinator.com/item?id={item['hn_object_id']}"
                sources_by_cluster[ar["cluster_id"]].append(item)

        sections_map: dict[str, list[dict[str, Any]]] = {s: [] for s in SECTIONS}
        hidden_stories: list[dict[str, Any]] = []

        for r in item_rows:
            story = {
                "cluster_id": r["cluster_id"],
                "cluster_key": r["cluster_key"],
                "headline": r["custom_headline"] or r["headline"],
                "summary": r["custom_summary"] or r["summary"],
                "summary_method": r["summary_method"],
                "primary_date": r["primary_date"],
                "latest_date": r["latest_date"],
                "region": r["region"],
                "section": r["section"],
                "auto_section": r["auto_section"],
                "pinned": bool(r["pinned"]),
                "hidden": bool(r["hidden"]),
                "sort_order": r["sort_order"],
                "source_count": r["source_count"],
                "domain_count": r["domain_count"],
                "quality_score": r["quality_score"],
                "impact_score": r["impact_score"],
                "breadth_score": r["breadth_score"],
                "recency_score": r["recency_score"],
                "total_score": r["total_score"],
                "hn_points": r["hn_points"],
                "hn_comments": r["hn_comments"],
                "score_breakdown": json.loads(r["score_breakdown_json"] or "{}"),
                "sources": sources_by_cluster.get(r["cluster_id"], []),
            }
            if story["hidden"]:
                hidden_stories.append(story)
            else:
                target = story["section"] if story["section"] in sections_map else "Models & Products"
                sections_map[target].append(story)

        health = json.loads(ed["source_health_json"] or "{}")
        if not health:
            health = get_source_health_snapshot(conn, run_id=ed["fetch_run_id"])

        total_visible = sum(len(v) for v in sections_map.values())
        return {
            "id": ed["id"],
            "issue_number": ed["issue_number"],
            "title": ed["title"],
            "subtitle": ed["subtitle"],
            "range_days": ed["range_days"],
            "window_start": ed["window_start"],
            "window_end": ed["window_end"],
            "status": ed["status"],
            "fetch_run_id": ed["fetch_run_id"],
            "created_at": ed["created_at"],
            "updated_at": ed["updated_at"],
            "published_at": ed["published_at"],
            "stats": {
                "visible_stories": total_visible,
                "hidden_stories": len(hidden_stories),
                "pinned_stories": sum(
                    1 for lst in sections_map.values() for s in lst if s["pinned"]
                ),
            },
            "sections": sections_map,
            "hidden_stories": hidden_stories,
            "source_health": health,
        }
