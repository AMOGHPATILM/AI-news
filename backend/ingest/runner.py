"""Orchestrates concurrent fetching across all configured sources and logs health in SQLite."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

from backend.config import SOURCES, SourceConfig
from backend.db import connect, get_source_health_snapshot, init_db, upsert_article, utc_now_iso
from backend.ingest.arxiv import fetch_arxiv
from backend.ingest.gdelt import fetch_gdelt
from backend.ingest.google_news import fetch_google_news
from backend.ingest.hackernews import fetch_hackernews
from backend.ingest.rss import FetchResult, fetch_rss


async def _run_source(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    source: SourceConfig,
    window_start: datetime,
    window_end: datetime,
) -> FetchResult:
    if source.source_type in ("rss", "mirror_rss"):
        async with sem:
            return await fetch_rss(client, source, window_start, window_end)
    if source.source_type == "api_gnews_rss":
        return await fetch_google_news(client, source, window_start, window_end)
    if source.source_type == "api_hn":
        return await fetch_hackernews(client, source, window_start, window_end)
    if source.source_type == "api_arxiv":
        return await fetch_arxiv(client, source, window_start, window_end)
    if source.source_type == "api_gdelt":
        return await fetch_gdelt(client, source, window_start, window_end)
    return FetchResult(source_id=source.id, status="skipped", error_message=f"Unknown type: {source.source_type}")


def resolve_window(
    range_days: int | None = 30,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[datetime, datetime, int]:
    """Resolve explicit YYYY-MM-DD bounds or relative range_days into UTC datetimes + day count."""
    now = datetime.now(timezone.utc)
    if start_date:
        ws = datetime.strptime(start_date[:10], "%Y-%m-%d").replace(
            hour=0, minute=0, second=0, tzinfo=timezone.utc
        )
        if end_date:
            we = datetime.strptime(end_date[:10], "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, tzinfo=timezone.utc
            )
        else:
            we = now
        if we > now:
            we = now
        if ws >= we:
            raise ValueError("start_date must be earlier than end_date")
        days = max(1, (we.date() - ws.date()).days + 1)
        return ws, we, days
    days = max(1, min(730, int(range_days or 30)))
    we = now
    ws = we - timedelta(days=days)
    return ws, we, days


async def run_ingestion(
    range_days: int = 30,
    start_date: str | None = None,
    end_date: str | None = None,
    db_path: Path | str | None = None,
    include_source_ids: set[str] | None = None,
    skip_gdelt: bool = False,
) -> dict[str, Any]:
    """Fetch all enabled sources for any date window, persist items and health logs."""
    init_db(db_path)
    window_start, window_end, resolved_days = resolve_window(range_days, start_date, end_date)
    started_at = utc_now_iso()

    with connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO fetch_runs (started_at, range_days, window_start, window_end, status)
            VALUES (?, ?, ?, ?, 'running')
            """,
            (started_at, resolved_days, window_start.replace(microsecond=0).isoformat(), window_end.replace(microsecond=0).isoformat()),
        )
        run_id = int(cur.lastrowid)

    active_sources = [
        s for s in SOURCES
        if (include_source_ids is None or s.id in include_source_ids)
        and not (skip_gdelt and s.source_type == "api_gdelt")
    ]

    sem = asyncio.Semaphore(6)
    limits = httpx.Limits(max_connections=16, max_keepalive_connections=8)
    async with httpx.AsyncClient(limits=limits, http2=False) as client:
        tasks = [
            _run_source(client, sem, src, window_start, window_end)
            for src in active_sources
        ]
        results: list[FetchResult] = await asyncio.gather(*tasks)

    total_fetched = 0
    total_new = 0
    sources_ok = 0
    sources_partial = 0
    sources_failed = 0
    now_iso = utc_now_iso()

    with connect(db_path) as conn:
        for res in results:
            total_fetched += res.items_fetched
            new_count = 0
            for item in res.items:
                _, is_new = upsert_article(conn, item)
                if is_new:
                    new_count += 1
            total_new += new_count

            if res.status == "ok":
                sources_ok += 1
            elif res.status in ("partial", "skipped"):
                sources_partial += 1
            elif res.status == "rate_limited":
                sources_partial += 1
            else:
                sources_failed += 1

            conn.execute(
                """
                INSERT INTO fetch_source_logs (
                    run_id, source_id, status, http_status,
                    items_fetched, items_in_window, items_new,
                    oldest_item_date, newest_item_date, duration_ms,
                    gap_note, error_message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    res.source_id,
                    res.status,
                    res.http_status,
                    res.items_fetched,
                    res.items_in_window,
                    new_count,
                    res.oldest_item_date,
                    res.newest_item_date,
                    res.duration_ms,
                    res.gap_note,
                    res.error_message,
                    now_iso,
                ),
            )

            if res.status == "ok":
                conn.execute(
                    """
                    UPDATE sources SET
                        last_fetched_at = ?, last_status = ?, last_error = NULL,
                        consecutive_failures = 0
                    WHERE id = ?
                    """,
                    (now_iso, res.status, res.source_id),
                )
            elif res.status in ("partial", "rate_limited"):
                conn.execute(
                    """
                    UPDATE sources SET
                        last_fetched_at = ?, last_status = ?, last_error = ?
                    WHERE id = ?
                    """,
                    (now_iso, res.status, res.error_message or res.gap_note, res.source_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE sources SET
                        last_fetched_at = ?, last_status = ?, last_error = ?,
                        consecutive_failures = consecutive_failures + 1
                    WHERE id = ?
                    """,
                    (now_iso, res.status, res.error_message, res.source_id),
                )

        run_status = "completed" if sources_failed == 0 else ("partial" if sources_ok + sources_partial > 0 else "failed")
        conn.execute(
            """
            UPDATE fetch_runs SET
                finished_at = ?, status = ?, total_fetched = ?, total_new = ?,
                sources_ok = ?, sources_partial = ?, sources_failed = ?
            WHERE id = ?
            """,
            (utc_now_iso(), run_status, total_fetched, total_new, sources_ok, sources_partial, sources_failed, run_id),
        )
        snapshot = get_source_health_snapshot(conn, run_id=run_id)

    return snapshot
