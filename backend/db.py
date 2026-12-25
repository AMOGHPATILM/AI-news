"""SQLite database layer for The AI Times (WAL mode, zero external DB required)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.config import SOURCES, get_settings

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    source_type TEXT NOT NULL,
    category TEXT NOT NULL,
    quality_tier REAL NOT NULL,
    default_region TEXT NOT NULL,
    section_hint TEXT,
    supports_date_search INTEGER NOT NULL DEFAULT 0,
    ai_filter INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    last_fetched_at TEXT,
    last_status TEXT,
    last_error TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS fetch_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    range_days INTEGER NOT NULL,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    status TEXT NOT NULL,
    total_fetched INTEGER NOT NULL DEFAULT 0,
    total_new INTEGER NOT NULL DEFAULT 0,
    sources_ok INTEGER NOT NULL DEFAULT 0,
    sources_partial INTEGER NOT NULL DEFAULT 0,
    sources_failed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS fetch_source_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    source_id TEXT NOT NULL,
    status TEXT NOT NULL,          -- ok | partial | rate_limited | failed | skipped
    http_status INTEGER,
    items_fetched INTEGER NOT NULL DEFAULT 0,
    items_in_window INTEGER NOT NULL DEFAULT 0,
    items_new INTEGER NOT NULL DEFAULT 0,
    oldest_item_date TEXT,
    newest_item_date TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    gap_note TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES fetch_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_domain TEXT NOT NULL,
    canonical_url TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    raw_summary TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL,
    published_source TEXT NOT NULL DEFAULT 'feed',
    fetched_at TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT 'Global',
    language TEXT NOT NULL DEFAULT 'en',
    section_hint TEXT,
    content_hash TEXT NOT NULL,
    hn_points INTEGER NOT NULL DEFAULT 0,
    hn_comments INTEGER NOT NULL DEFAULT 0,
    hn_object_id TEXT,
    arxiv_id TEXT,
    extra_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (source_id) REFERENCES sources(id)
);

CREATE INDEX IF NOT EXISTS idx_articles_published_at ON articles(published_at);
CREATE INDEX IF NOT EXISTS idx_articles_source_id ON articles(source_id);
CREATE INDEX IF NOT EXISTS idx_articles_arxiv_id ON articles(arxiv_id);
CREATE INDEX IF NOT EXISTS idx_articles_content_hash ON articles(content_hash);

CREATE TABLE IF NOT EXISTS story_clusters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cluster_key TEXT NOT NULL UNIQUE,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    range_days INTEGER NOT NULL,
    headline TEXT NOT NULL,
    summary TEXT NOT NULL,
    summary_method TEXT NOT NULL DEFAULT 'extractive',
    primary_date TEXT NOT NULL,
    latest_date TEXT NOT NULL,
    region TEXT NOT NULL,
    section TEXT NOT NULL,
    is_top_story INTEGER NOT NULL DEFAULT 0,
    source_count INTEGER NOT NULL DEFAULT 1,
    domain_count INTEGER NOT NULL DEFAULT 1,
    quality_score REAL NOT NULL DEFAULT 0,
    impact_score REAL NOT NULL DEFAULT 0,
    breadth_score REAL NOT NULL DEFAULT 0,
    recency_score REAL NOT NULL DEFAULT 0,
    total_score REAL NOT NULL DEFAULT 0,
    hn_points INTEGER NOT NULL DEFAULT 0,
    hn_comments INTEGER NOT NULL DEFAULT 0,
    score_breakdown_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_clusters_range ON story_clusters(range_days, total_score DESC);

CREATE TABLE IF NOT EXISTS story_cluster_articles (
    cluster_id INTEGER NOT NULL,
    article_id INTEGER NOT NULL,
    is_primary INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (cluster_id, article_id),
    FOREIGN KEY (cluster_id) REFERENCES story_clusters(id) ON DELETE CASCADE,
    FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS editions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    issue_number INTEGER NOT NULL,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    range_days INTEGER NOT NULL,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',  -- draft | published
    fetch_run_id INTEGER,
    source_health_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    published_at TEXT,
    FOREIGN KEY (fetch_run_id) REFERENCES fetch_runs(id)
);

CREATE TABLE IF NOT EXISTS edition_items (
    edition_id INTEGER NOT NULL,
    cluster_id INTEGER NOT NULL,
    section TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    hidden INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    custom_headline TEXT,
    custom_summary TEXT,
    PRIMARY KEY (edition_id, cluster_id),
    FOREIGN KEY (edition_id) REFERENCES editions(id) ON DELETE CASCADE,
    FOREIGN KEY (cluster_id) REFERENCES story_clusters(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_edition_items_section
    ON edition_items(edition_id, section, hidden, pinned DESC, sort_order ASC);

CREATE TABLE IF NOT EXISTS article_reader_cache (
    article_id INTEGER PRIMARY KEY,
    status TEXT NOT NULL,           -- ok | partial | blocked | error
    http_status INTEGER,
    extracted_title TEXT,
    author TEXT,
    published_at TEXT,
    blocks_json TEXT NOT NULL DEFAULT '[]',
    comments_json TEXT NOT NULL DEFAULT '[]',
    word_count INTEGER NOT NULL DEFAULT 0,
    read_minutes INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    fetched_at TEXT NOT NULL,
    cache_version INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE
);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_db_path(db_path: Path | str | None = None) -> Path:
    if db_path is not None:
        p = Path(db_path)
    else:
        p = get_settings().database_path
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


@contextmanager
def connect(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    path = get_db_path(db_path)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=15000;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    with connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(SCHEMA_SQL)
        cols = {
            r["name"]
            for r in conn.execute("PRAGMA table_info(article_reader_cache)").fetchall()
        }
        if "cache_version" not in cols:
            conn.execute(
                "ALTER TABLE article_reader_cache ADD COLUMN cache_version INTEGER NOT NULL DEFAULT 1"
            )
        for src in SOURCES:
            conn.execute(
                """
                INSERT INTO sources (
                    id, name, url, source_type, category, quality_tier,
                    default_region, section_hint, supports_date_search, ai_filter, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    url = excluded.url,
                    source_type = excluded.source_type,
                    category = excluded.category,
                    quality_tier = excluded.quality_tier,
                    default_region = excluded.default_region,
                    section_hint = excluded.section_hint,
                    supports_date_search = excluded.supports_date_search,
                    ai_filter = excluded.ai_filter,
                    notes = excluded.notes
                """,
                (
                    src.id,
                    src.name,
                    src.url,
                    src.source_type,
                    src.category,
                    src.quality_tier,
                    src.default_region,
                    src.section_hint,
                    int(src.supports_date_search),
                    int(src.ai_filter),
                    src.notes,
                ),
            )


def upsert_article(conn: sqlite3.Connection, item: dict[str, Any]) -> tuple[int, bool]:
    """Insert or enrich an article by canonical_url. Returns (article_id, is_new)."""
    existing = conn.execute(
        """
        SELECT id, raw_summary, author, hn_points, hn_comments, hn_object_id,
               arxiv_id, region, section_hint, published_at, published_source
        FROM articles WHERE canonical_url = ?
        """,
        (item["canonical_url"],),
    ).fetchone()

    extra_str = json.dumps(item.get("extra") or {}, ensure_ascii=False)
    if existing is None:
        cur = conn.execute(
            """
            INSERT INTO articles (
                source_id, source_name, source_domain, canonical_url, url, title,
                raw_summary, author, published_at, published_source, fetched_at,
                region, language, section_hint, content_hash,
                hn_points, hn_comments, hn_object_id, arxiv_id, extra_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["source_id"],
                item["source_name"],
                item["source_domain"],
                item["canonical_url"],
                item["url"],
                item["title"],
                item.get("raw_summary", ""),
                item.get("author", ""),
                item["published_at"],
                item.get("published_source", "feed"),
                item.get("fetched_at") or utc_now_iso(),
                item.get("region", "Global"),
                item.get("language", "en"),
                item.get("section_hint"),
                item["content_hash"],
                int(item.get("hn_points", 0) or 0),
                int(item.get("hn_comments", 0) or 0),
                item.get("hn_object_id"),
                item.get("arxiv_id"),
                extra_str,
            ),
        )
        return int(cur.lastrowid), True

    # Enrich existing article with higher HN engagement or fuller summary/region.
    new_points = max(int(existing["hn_points"] or 0), int(item.get("hn_points", 0) or 0))
    new_comments = max(int(existing["hn_comments"] or 0), int(item.get("hn_comments", 0) or 0))
    new_hn_id = existing["hn_object_id"] or item.get("hn_object_id")
    new_arxiv_id = existing["arxiv_id"] or item.get("arxiv_id")
    new_summary = existing["raw_summary"] or ""
    cand_summary = item.get("raw_summary") or ""
    if len(cand_summary) > len(new_summary) + 40:
        new_summary = cand_summary
    new_author = existing["author"] or item.get("author", "")
    new_region = existing["region"]
    if (not new_region or new_region == "Global") and item.get("region") not in (None, "", "Global"):
        new_region = item["region"]

    conn.execute(
        """
        UPDATE articles SET
            raw_summary = ?,
            author = ?,
            hn_points = ?,
            hn_comments = ?,
            hn_object_id = ?,
            arxiv_id = ?,
            region = ?
        WHERE id = ?
        """,
        (
            new_summary,
            new_author,
            new_points,
            new_comments,
            new_hn_id,
            new_arxiv_id,
            new_region,
            existing["id"],
        ),
    )
    return int(existing["id"]), False


def get_source_health_snapshot(
    conn: sqlite3.Connection,
    run_id: int | None = None,
) -> dict[str, Any]:
    """Return a full source-health & coverage summary for a fetch run (or latest)."""
    if run_id is None:
        row = conn.execute(
            "SELECT * FROM fetch_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM fetch_runs WHERE id = ?", (run_id,)
        ).fetchone()

    if row is None:
        sources = conn.execute(
            "SELECT * FROM sources ORDER BY quality_tier DESC, name ASC"
        ).fetchall()
        return {
            "run": None,
            "summary": {
                "total": len(sources),
                "ok": 0,
                "partial": 0,
                "rate_limited": 0,
                "failed": 0,
            },
            "sources": [
                {
                    "id": s["id"],
                    "name": s["name"],
                    "url": s["url"],
                    "source_type": s["source_type"],
                    "category": s["category"],
                    "quality_tier": s["quality_tier"],
                    "supports_date_search": bool(s["supports_date_search"]),
                    "notes": s["notes"],
                    "status": "never_run",
                    "http_status": None,
                    "items_fetched": 0,
                    "items_in_window": 0,
                    "items_new": 0,
                    "oldest_item_date": None,
                    "newest_item_date": None,
                    "db_total_articles": 0,
                    "db_oldest_date": None,
                    "gap_note": "Not fetched yet.",
                    "error_message": None,
                }
                for s in sources
            ],
        }

    if run_id is None:
        logs = conn.execute(
            """
            SELECT l.*, s.name, s.url, s.source_type, s.category, s.quality_tier,
                   s.supports_date_search, s.notes
            FROM sources s
            JOIN fetch_source_logs l ON l.id = (
                SELECT id FROM fetch_source_logs
                WHERE source_id = s.id
                ORDER BY id DESC LIMIT 1
            )
            ORDER BY
                CASE l.status
                    WHEN 'failed' THEN 1
                    WHEN 'rate_limited' THEN 2
                    WHEN 'partial' THEN 3
                    ELSE 4
                END,
                s.quality_tier DESC,
                s.name ASC
            """
        ).fetchall()
    else:
        logs = conn.execute(
            """
            SELECT l.*, s.name, s.url, s.source_type, s.category, s.quality_tier,
                   s.supports_date_search, s.notes
            FROM fetch_source_logs l
            JOIN sources s ON s.id = l.source_id
            WHERE l.run_id = ?
            ORDER BY
                CASE l.status
                    WHEN 'failed' THEN 1
                    WHEN 'rate_limited' THEN 2
                    WHEN 'partial' THEN 3
                    ELSE 4
                END,
                s.quality_tier DESC,
                s.name ASC
            """,
            (run_id,),
        ).fetchall()

    db_stats_rows = conn.execute(
        """
        SELECT source_id, COUNT(*) AS cnt, MIN(published_at) AS min_dt, MAX(published_at) AS max_dt
        FROM articles
        GROUP BY source_id
        """
    ).fetchall()
    db_stats = {r["source_id"]: r for r in db_stats_rows}

    counts = {"total": len(logs), "ok": 0, "partial": 0, "rate_limited": 0, "failed": 0}
    items = []
    for l in logs:
        st = l["status"]
        if st in counts:
            counts[st] += 1
        elif st == "skipped":
            counts["partial"] += 1
        ds = db_stats.get(l["source_id"])
        items.append(
            {
                "id": l["source_id"],
                "name": l["name"],
                "url": l["url"],
                "source_type": l["source_type"],
                "category": l["category"],
                "quality_tier": l["quality_tier"],
                "supports_date_search": bool(l["supports_date_search"]),
                "notes": l["notes"],
                "status": st,
                "http_status": l["http_status"],
                "items_fetched": l["items_fetched"],
                "items_in_window": l["items_in_window"],
                "items_new": l["items_new"],
                "oldest_item_date": l["oldest_item_date"],
                "newest_item_date": l["newest_item_date"],
                "duration_ms": l["duration_ms"],
                "db_total_articles": int(ds["cnt"]) if ds else 0,
                "db_oldest_date": ds["min_dt"] if ds else None,
                "gap_note": l["gap_note"],
                "error_message": l["error_message"],
            }
        )

    return {
        "run": dict(row),
        "summary": counts,
        "sources": items,
    }
