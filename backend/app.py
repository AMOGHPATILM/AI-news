"""FastAPI backend for The AI Times."""

from __future__ import annotations

import asyncio
import os
import weakref
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.config import BASE_DIR, SECTIONS, SOURCES, get_settings
from backend.db import connect, get_db_path, get_source_health_snapshot, init_db, utc_now_iso
from backend.export.magazine_renderer import render_magazine_html, render_magazine_pdf
from backend.export.renderer import render_edition_html, render_edition_pdf
from backend.ingest.runner import resolve_window, run_ingestion
from backend.pipeline.cluster import _is_google_news_wrapper, _is_pdf_url, _is_twitter_url
from backend.pipeline.edition_builder import build_edition, get_edition_detail
from backend.pipeline.magazine import build_magazine_issue, list_available_months, parse_year_month
from backend.reader import COMPANY_NAME_MAP, READER_CACHE_VERSION, get_article_reader

DEFAULT_ALLOWED_ORIGINS = [
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "http://localhost:8002",
    "http://127.0.0.1:8002",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def _parse_allowed_origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "").strip()
    if not raw:
        return list(DEFAULT_ALLOWED_ORIGINS)
    if raw == "*":
        return ["*"]
    return [o.strip() for o in raw.split(",") if o.strip()]


_MAGAZINE_CACHE: OrderedDict[tuple[str, str, int, int, int, int, str], dict] = OrderedDict()
_MAGAZINE_CACHE_MAX = 24
_PDF_SEMAPHORES: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = weakref.WeakKeyDictionary()


def _get_pdf_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _PDF_SEMAPHORES.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(1)
        _PDF_SEMAPHORES[loop] = sem
    return sem


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="The AI Times API", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_parse_allowed_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class BuildEditionRequest(BaseModel):
    range_days: int = Field(default=30, ge=1, le=730)
    start_date: str | None = None
    end_date: str | None = None
    refresh_sources: bool = False
    skip_gdelt: bool = False
    edition_id: int | None = None


class UpdateItemRequest(BaseModel):
    pinned: bool | None = None
    hidden: bool | None = None
    section: str | None = None
    sort_order: int | None = None
    custom_headline: str | None = Field(default=None, max_length=280)
    custom_summary: str | None = Field(default=None, max_length=1200)


class ReorderRequest(BaseModel):
    section: str
    cluster_ids: list[int]


@app.get("/api/health")
def api_health() -> dict:
    settings = get_settings()
    with connect() as conn:
        article_count = int(conn.execute("SELECT COUNT(*) AS c FROM articles").fetchone()["c"])
        edition_count = int(conn.execute("SELECT COUNT(*) AS c FROM editions").fetchone()["c"])
    return {
        "status": "ok",
        "version": "2.0.0",
        "articles_stored": article_count,
        "editions_stored": edition_count,
        "sources_configured": len(SOURCES),
        "summary_provider": settings.summary_provider,
    }


@app.get("/api/ready")
def api_ready() -> dict:
    """Readiness probe verifying SQLite database connectivity."""
    try:
        with connect() as conn:
            conn.execute("SELECT 1").fetchone()
        return {"ready": True}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database not ready: {exc}")


@app.get("/api/sources/health")
def api_sources_health(run_id: int | None = Query(default=None)) -> dict:
    with connect() as conn:
        return get_source_health_snapshot(conn, run_id=run_id)


@app.get("/api/articles/{article_id}/reader")
async def api_article_reader(
    article_id: int,
    refresh: bool = Query(default=False),
    cluster_id: int | None = Query(default=None),
) -> dict:
    try:
        return await get_article_reader(article_id, refresh=refresh, cluster_id=cluster_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Article not found")


@app.get("/api/blogs")
def api_company_blogs(
    company: str = Query(default=""),
    q: str = Query(default=""),
    limit: int = Query(default=120, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict:
    blog_sources = [s for s in SOURCES if s.category in ("official_lab", "engineering_blog")]
    blog_ids = [s.id for s in blog_sources]
    placeholders = ",".join("?" for _ in blog_ids)

    with connect() as conn:
        stats_rows = conn.execute(
            f"""
            SELECT source_id, COUNT(*) AS cnt, MAX(published_at) AS latest_dt
            FROM articles
            WHERE source_id IN ({placeholders})
            GROUP BY source_id
            """,
            blog_ids,
        ).fetchall()
        stats = {r["source_id"]: r for r in stats_rows}

        by_company: dict[str, dict] = {}
        for s in blog_sources:
            comp = COMPANY_NAME_MAP.get(s.id, s.extra.get("company") or s.name)
            st = stats.get(s.id)
            cnt = int(st["cnt"]) if st else 0
            latest = st["latest_dt"] if st else None
            if comp not in by_company:
                by_company[comp] = {
                    "company": comp,
                    "source_ids": [s.id],
                    "category": s.category,
                    "count": cnt,
                    "latest_date": latest,
                    "url": s.url,
                }
            else:
                by_company[comp]["source_ids"].append(s.id)
                by_company[comp]["count"] += cnt
                if latest and (not by_company[comp]["latest_date"] or latest > by_company[comp]["latest_date"]):
                    by_company[comp]["latest_date"] = latest

        companies_list = sorted(by_company.values(), key=lambda x: (-x["count"], x["company"]))
        archive_total_posts = sum(c["count"] for c in companies_list)

        where_sql = f"WHERE a.source_id IN ({placeholders})"
        where_params: list = list(blog_ids)
        if company.strip():
            matching_ids = [
                sid for sid in blog_ids
                if COMPANY_NAME_MAP.get(sid, "").lower() == company.strip().lower()
            ]
            if not matching_ids:
                return {
                    "companies": companies_list,
                    "posts": [],
                    "total_posts": 0,
                    "archive_total_posts": archive_total_posts,
                }
            mp = ",".join("?" for _ in matching_ids)
            where_sql += f" AND a.source_id IN ({mp})"
            where_params.extend(matching_ids)
        if q.strip():
            like = f"%{q.strip()}%"
            where_sql += " AND (a.title LIKE ? OR a.raw_summary LIKE ? OR a.source_name LIKE ?)"
            where_params.extend([like, like, like])

        filtered_total = int(
            conn.execute(
                f"SELECT COUNT(*) AS c FROM articles a {where_sql}",
                where_params,
            ).fetchone()["c"]
        )

        sql = f"""
            SELECT a.id, a.source_id, a.source_name, a.source_domain, a.url, a.title,
                   a.raw_summary, a.author, a.published_at, a.region, a.hn_points,
                   (SELECT status FROM article_reader_cache rc
                    WHERE rc.article_id = a.id AND rc.cache_version >= ?) AS reader_status
            FROM articles a
            {where_sql}
            ORDER BY a.published_at DESC
            LIMIT ? OFFSET ?
        """
        rows = conn.execute(sql, [READER_CACHE_VERSION, *where_params, limit, offset]).fetchall()

    posts = [
        {
            **dict(r),
            "company": COMPANY_NAME_MAP.get(r["source_id"], r["source_name"]),
        }
        for r in rows
    ]
    return {
        "companies": companies_list,
        "posts": posts,
        "total_posts": filtered_total,
        "archive_total_posts": archive_total_posts,
    }


@app.post("/api/blogs/refresh")
async def api_refresh_company_blogs() -> dict:
    blog_ids = {s.id for s in SOURCES if s.category in ("official_lab", "engineering_blog")}
    snap = await run_ingestion(range_days=365, include_source_ids=blog_ids, skip_gdelt=True)
    return {"health": snap, "blogs": api_company_blogs(company="", q="", limit=150, offset=0)}


@app.get("/api/magazine/months")
def api_magazine_months() -> dict:
    return {"months": list_available_months()}


def _magazine_cache_sig(conn) -> tuple[int, int, int, int, str]:
    row = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM articles) AS total,
            (SELECT COALESCE(MAX(id), 0) FROM articles) AS max_id,
            (SELECT COUNT(*) FROM story_cluster_articles) AS sca_total,
            (SELECT COALESCE(MAX(cluster_id), 0) FROM story_cluster_articles) AS sca_max_cid,
            (SELECT COALESCE(MAX(updated_at), '') FROM editions) AS ed_updated
        """
    ).fetchone()
    return (
        int(row["total"]),
        int(row["max_id"]),
        int(row["sca_total"]),
        int(row["sca_max_cid"]),
        str(row["ed_updated"] or ""),
    )


async def _ensure_magazine(year_month: str, refresh: bool = False) -> dict:
    try:
        _, _, ws, we = parse_year_month(year_month)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    with connect() as conn:
        cnt = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM articles WHERE published_at >= ? AND published_at <= ?",
                (ws.replace(microsecond=0).isoformat(), we.replace(microsecond=0).isoformat()),
            ).fetchone()["c"]
        )
        sig = _magazine_cache_sig(conn)
    if refresh or cnt == 0:
        await run_ingestion(
            start_date=ws.date().isoformat(),
            end_date=we.date().isoformat(),
            skip_gdelt=True,
        )
        with connect() as conn:
            sig = _magazine_cache_sig(conn)

    cache_key = (str(get_db_path()), year_month, *sig)
    if not refresh and cache_key in _MAGAZINE_CACHE:
        _MAGAZINE_CACHE.move_to_end(cache_key)
        return _MAGAZINE_CACHE[cache_key]

    issue = await build_magazine_issue(year_month, allow_llm=True)
    _MAGAZINE_CACHE[cache_key] = issue
    _MAGAZINE_CACHE.move_to_end(cache_key)
    while len(_MAGAZINE_CACHE) > _MAGAZINE_CACHE_MAX:
        _MAGAZINE_CACHE.popitem(last=False)
    return issue


@app.get("/api/magazine/{year_month}")
async def api_get_magazine(
    year_month: str,
    refresh: bool = Query(default=False),
) -> dict:
    return await _ensure_magazine(year_month, refresh=refresh)


@app.get("/api/magazine/{year_month}/export/html")
async def api_export_magazine_html(year_month: str) -> HTMLResponse:
    mag = await _ensure_magazine(year_month, refresh=False)
    html = render_magazine_html(mag)
    filename = f"the-ai-times-magazine-{year_month}.html"
    return HTMLResponse(
        content=html,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/magazine/{year_month}/export/pdf")
async def api_export_magazine_pdf(year_month: str) -> Response:
    mag = await _ensure_magazine(year_month, refresh=False)
    try:
        async with _get_pdf_semaphore():
            pdf_bytes = await asyncio.to_thread(render_magazine_pdf, mag)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    filename = f"the-ai-times-magazine-{year_month}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _rank_cluster_candidate(row: dict) -> tuple[int, int, int, int, int, int]:
    status_rank_map = {
        "ok": 0,
        None: 1,
        "partial": 2,
        "blocked": 3,
        "error": 4,
    }
    url = row.get("url") or ""
    return (
        1 if _is_google_news_wrapper(row) else 0,
        1 if _is_pdf_url(url) else 0,
        1 if _is_twitter_url(url) else 0,
        status_rank_map.get(row.get("reader_status"), 1),
        0 if row.get("is_primary") else 1,
        int(row["article_id"]),
    )


def _switch_reason(orig: dict, payload: dict | None = None) -> str:
    if _is_google_news_wrapper(orig):
        return "Google News RSS wrapper skipped in favor of a direct publisher source"
    if _is_pdf_url(orig.get("url") or ""):
        return "PDF link skipped in favor of a readable HTML source"
    if _is_twitter_url(orig.get("url") or ""):
        return "X/Twitter post skipped in favor of a full article source"
    if payload:
        http_st = payload.get("http_status")
        if payload.get("status") == "blocked" and http_st:
            return f"Original source returned HTTP {http_st} (paywall or bot protection)"
        if payload.get("status") == "error" and http_st:
            return f"Original source returned HTTP {http_st}"
        if payload.get("status") == "blocked":
            return "Original source blocked automated reading"
        if payload.get("status") == "error":
            return "Original source could not be loaded"
        return "Original source returned only a short excerpt"
    return "Original source was unavailable in-app"


@app.get("/api/clusters/{cluster_id}/reader")
async def api_cluster_reader(
    cluster_id: int,
    refresh: bool = Query(default=False),
) -> dict:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT a.id AS article_id, a.source_id, a.source_name, a.url,
                   sca.is_primary, rc.status AS reader_status
            FROM story_cluster_articles sca
            JOIN articles a ON a.id = sca.article_id
            LEFT JOIN article_reader_cache rc
                ON rc.article_id = a.id AND rc.cache_version >= ?
            WHERE sca.cluster_id = ?
            ORDER BY sca.is_primary DESC, a.id ASC
            """,
            (READER_CACHE_VERSION, cluster_id),
        ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="Story cluster not found")

    candidates = [dict(r) for r in rows]
    orig_primary = next((c for c in candidates if c["is_primary"]), candidates[0])
    ranked = sorted(candidates, key=_rank_cluster_candidate)

    first_cand = ranked[0]
    first_payload = await get_article_reader(
        int(first_cand["article_id"]),
        refresh=refresh,
        cluster_id=cluster_id,
    )

    needs_fallback = (
        first_payload["status"] in ("blocked", "error")
        or (first_payload["status"] == "partial" and first_payload["word_count"] < 80)
    )

    chosen_payload = first_payload
    switched_from_cand: dict | None = None
    switch_reason_str: str | None = None

    orig_cached_status = orig_primary.get("reader_status")
    orig_cached_payload = {"status": orig_cached_status} if orig_cached_status else None

    if first_cand["article_id"] != orig_primary["article_id"] and (
        first_payload["status"] == "ok" or first_payload["word_count"] >= 80
    ):
        switched_from_cand = orig_primary
        switch_reason_str = _switch_reason(orig_primary, orig_cached_payload)

    if needs_fallback:
        best_alt = None
        best_alt_cand = None
        for alt_cand in ranked[1:4]:
            alt_payload = await get_article_reader(
                int(alt_cand["article_id"]),
                refresh=refresh,
                cluster_id=cluster_id,
            )
            if alt_payload["status"] == "ok":
                best_alt = alt_payload
                best_alt_cand = alt_cand
                break
            if alt_payload["word_count"] >= max(80, first_payload["word_count"] + 60):
                if best_alt is None or alt_payload["word_count"] > best_alt["word_count"]:
                    best_alt = alt_payload
                    best_alt_cand = alt_cand

        if best_alt is not None and best_alt_cand is not None:
            chosen_payload = best_alt
            if best_alt_cand["article_id"] == orig_primary["article_id"]:
                switched_from_cand = None
                switch_reason_str = None
            else:
                switched_from_cand = first_cand
                switch_reason_str = _switch_reason(first_cand, first_payload)

    if chosen_payload["article_id"] != orig_primary["article_id"] and switched_from_cand is None:
        switched_from_cand = orig_primary
        switch_reason_str = _switch_reason(orig_primary, orig_cached_payload)

    if switched_from_cand is not None and switch_reason_str is not None:
        chosen_payload["switched_from"] = {
            "article_id": int(switched_from_cand["article_id"]),
            "source_name": switched_from_cand["source_name"],
            "url": switched_from_cand["url"],
            "reason": switch_reason_str,
        }
        coverage_label = "full coverage" if chosen_payload["status"] == "ok" else "a longer excerpt"
        note = (
            f"{switch_reason_str} ({switched_from_cand['source_name']}). "
            f"Showing {coverage_label} from {chosen_payload['source_name']} in the same cluster."
        )
        chosen_payload["message"] = (
            f"{note} {chosen_payload['message']}" if chosen_payload.get("message") else note
        )
    else:
        chosen_payload.setdefault("switched_from", None)

    return chosen_payload


@app.get("/api/editions")
def api_list_editions() -> dict:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT e.id, e.issue_number, e.title, e.subtitle, e.range_days,
                   e.window_start, e.window_end, e.status, e.created_at,
                   e.updated_at, e.published_at,
                   (SELECT COUNT(*) FROM edition_items ei WHERE ei.edition_id = e.id AND ei.hidden = 0) AS visible_stories
            FROM editions e
            ORDER BY e.updated_at DESC, e.id DESC
            """
        ).fetchall()
    return {"editions": [dict(r) for r in rows]}


@app.post("/api/editions/build")
async def api_build_edition(req: BuildEditionRequest) -> dict:
    try:
        ws, we, _ = resolve_window(req.range_days, req.start_date, req.end_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    fetch_run_id: int | None = None
    with connect() as conn:
        existing_in_window = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM articles WHERE published_at >= ? AND published_at <= ?",
                (ws.replace(microsecond=0).isoformat(), we.replace(microsecond=0).isoformat()),
            ).fetchone()["c"]
        )
    if req.refresh_sources or existing_in_window == 0:
        snapshot = await run_ingestion(
            range_days=req.range_days,
            start_date=req.start_date,
            end_date=req.end_date,
            skip_gdelt=req.skip_gdelt,
        )
        if snapshot.get("run"):
            fetch_run_id = int(snapshot["run"]["id"])

    return await build_edition(
        range_days=req.range_days,
        start_date=req.start_date,
        end_date=req.end_date,
        edition_id=req.edition_id,
        fetch_run_id=fetch_run_id,
    )


@app.get("/api/editions/{edition_id}")
def api_get_edition(edition_id: int) -> dict:
    try:
        return get_edition_detail(edition_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Edition not found")


@app.patch("/api/editions/{edition_id}/items/{cluster_id}")
def api_update_item(edition_id: int, cluster_id: int, req: UpdateItemRequest) -> dict:
    if req.section is not None and req.section not in SECTIONS:
        raise HTTPException(status_code=400, detail=f"Invalid section. Must be one of: {', '.join(SECTIONS)}")

    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM edition_items WHERE edition_id = ? AND cluster_id = ?",
            (edition_id, cluster_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Story item not found in this edition")

        new_pinned = int(req.pinned) if req.pinned is not None else row["pinned"]
        new_hidden = int(req.hidden) if req.hidden is not None else row["hidden"]
        new_section = req.section if req.section is not None else row["section"]
        new_order = req.sort_order if req.sort_order is not None else row["sort_order"]
        new_headline = req.custom_headline if req.custom_headline is not None else row["custom_headline"]
        new_summary = req.custom_summary if req.custom_summary is not None else row["custom_summary"]

        # When moving to a new section without explicit order, place at the top so user sees it right away.
        if req.section is not None and req.section != row["section"] and req.sort_order is None:
            new_order = -1

        conn.execute(
            """
            UPDATE edition_items SET
                pinned = ?, hidden = ?, section = ?, sort_order = ?,
                custom_headline = ?, custom_summary = ?
            WHERE edition_id = ? AND cluster_id = ?
            """,
            (new_pinned, new_hidden, new_section, new_order, new_headline, new_summary, edition_id, cluster_id),
        )
        conn.execute("UPDATE editions SET updated_at = ? WHERE id = ?", (utc_now_iso(), edition_id))

    return get_edition_detail(edition_id)


@app.post("/api/editions/{edition_id}/reorder")
def api_reorder_section(edition_id: int, req: ReorderRequest) -> dict:
    if req.section not in SECTIONS:
        raise HTTPException(status_code=400, detail="Invalid section name")
    with connect() as conn:
        ed = conn.execute("SELECT id FROM editions WHERE id = ?", (edition_id,)).fetchone()
        if ed is None:
            raise HTTPException(status_code=404, detail="Edition not found")
        for idx, cid in enumerate(req.cluster_ids):
            conn.execute(
                """
                UPDATE edition_items
                SET section = ?, sort_order = ?
                WHERE edition_id = ? AND cluster_id = ?
                """,
                (req.section, idx, edition_id, cid),
            )
        conn.execute("UPDATE editions SET updated_at = ? WHERE id = ?", (utc_now_iso(), edition_id))
    return get_edition_detail(edition_id)


@app.post("/api/editions/{edition_id}/publish")
def api_publish_edition(edition_id: int) -> dict:
    now_iso = utc_now_iso()
    with connect() as conn:
        ed = conn.execute("SELECT id FROM editions WHERE id = ?", (edition_id,)).fetchone()
        if ed is None:
            raise HTTPException(status_code=404, detail="Edition not found")
        conn.execute(
            """
            UPDATE editions SET status = 'published', published_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (now_iso, now_iso, edition_id),
        )
    return get_edition_detail(edition_id)


@app.get("/api/editions/{edition_id}/export/html")
def api_export_html(edition_id: int) -> HTMLResponse:
    try:
        edition = get_edition_detail(edition_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Edition not found")
    html = render_edition_html(edition)
    filename = f"the-ai-times-issue-{edition['issue_number']}-{edition['range_days']}d.html"
    return HTMLResponse(
        content=html,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/editions/{edition_id}/export/pdf")
async def api_export_pdf(edition_id: int) -> Response:
    try:
        edition = get_edition_detail(edition_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Edition not found")
    try:
        async with _get_pdf_semaphore():
            pdf_bytes = await asyncio.to_thread(render_edition_pdf, edition)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    filename = f"the-ai-times-issue-{edition['issue_number']}-{edition['range_days']}d.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/editions/{edition_id}/preview")
def api_preview_html(edition_id: int) -> HTMLResponse:
    try:
        edition = get_edition_detail(edition_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Edition not found")
    return HTMLResponse(content=render_edition_html(edition))


# Serve built React frontend if available.
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        if "\x00" in full_path:
            raise HTTPException(status_code=404, detail="Not found")
        try:
            dist_root = FRONTEND_DIST.resolve()
            candidate = (FRONTEND_DIST / full_path).resolve()
            if not candidate.is_relative_to(dist_root):
                raise HTTPException(status_code=404, detail="Not found")
        except (ValueError, OSError):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(dist_root / "index.html"))
