"""On-demand safe in-app Reader View extractor with SQLite caching."""

from __future__ import annotations

import html
import json
import math
import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx
import trafilatura
from bs4 import BeautifulSoup

from backend.config import USER_AGENT
from backend.db import connect, utc_now_iso

MAX_HTML_BYTES = 3_000_000
WHITESPACE_RE = re.compile(r"\s+")
HTTP_TAG_RE = re.compile(r"<[^>]+>")


def _clean_text(s: str) -> str:
    if not s:
        return ""
    s = html.unescape(s)
    if "<" in s and ">" in s:
        s = BeautifulSoup(s, "html.parser").get_text(" ", strip=True)
    return WHITESPACE_RE.sub(" ", s).strip()


def _parse_trafilatura_xml(xml_str: str) -> list[dict[str, str]]:
    """Convert trafilatura XML output into safe, XSS-free structured content blocks."""
    if not xml_str:
        return []
    blocks: list[dict[str, str]] = []
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError:
        # Fallback plain-text paragraph split.
        for para in xml_str.splitlines():
            p = _clean_text(para)
            if len(p) >= 20:
                blocks.append({"type": "p", "text": p})
        return blocks

    main = root.find(".//main")
    target = main if main is not None else root

    for el in target.iter():
        tag = el.tag.lower().split("}")[-1]
        if tag in ("head", "h1", "h2", "h3", "h4"):
            txt = _clean_text("".join(el.itertext()))
            if txt and len(txt) >= 2:
                blocks.append({"type": "h2", "text": txt})
        elif tag == "p":
            txt = _clean_text("".join(el.itertext()))
            if txt and len(txt) >= 15:
                blocks.append({"type": "p", "text": txt})
        elif tag == "quote":
            txt = _clean_text("".join(el.itertext()))
            if txt and len(txt) >= 15:
                blocks.append({"type": "quote", "text": txt})
        elif tag == "item":
            txt = _clean_text("".join(el.itertext()))
            if txt and len(txt) >= 8:
                blocks.append({"type": "li", "text": txt})

    # Deduplicate adjacent identical blocks.
    deduped: list[dict[str, str]] = []
    for b in blocks:
        if deduped and deduped[-1]["text"] == b["text"]:
            continue
        deduped.append(b)
    return deduped


def _word_stats(blocks: list[dict[str, str]]) -> tuple[int, int]:
    words = sum(len(b["text"].split()) for b in blocks)
    minutes = max(1, math.ceil(words / 220)) if words else 0
    return words, minutes


async def _fetch_hn_comments(client: httpx.AsyncClient, hn_object_id: str, limit: int = 12) -> list[dict[str, Any]]:
    try:
        resp = await client.get(
            f"https://hn.algolia.com/api/v1/items/{hn_object_id}",
            headers={"User-Agent": USER_AGENT},
            timeout=15.0,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        children = data.get("children") or []
        comments: list[dict[str, Any]] = []
        for c in children:
            raw_text = c.get("text") or ""
            txt = _clean_text(raw_text)
            if not txt or len(txt) < 12:
                continue
            comments.append(
                {
                    "id": str(c.get("id") or ""),
                    "author": str(c.get("author") or "anonymous"),
                    "created_at": str(c.get("created_at") or "")[:10],
                    "text": txt[:1400],
                    "reply_count": len(c.get("children") or []),
                }
            )
            if len(comments) >= limit:
                break
        return comments
    except Exception:
        return []


def _format_reader_payload(
    article: dict[str, Any],
    status: str,
    blocks: list[dict[str, str]],
    comments: list[dict[str, Any]],
    http_status: int | None = None,
    extracted_title: str | None = None,
    author: str | None = None,
    published_at: str | None = None,
    message: str | None = None,
    cached: bool = False,
    alternate_sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    words, read_minutes = _word_stats(blocks)
    arxiv_id = article.get("arxiv_id")
    extra_links: dict[str, str] = {}
    if arxiv_id:
        extra_links["arxiv_html"] = f"https://arxiv.org/html/{arxiv_id}"
        extra_links["arxiv_pdf"] = f"https://arxiv.org/pdf/{arxiv_id}"
    if article.get("hn_object_id"):
        extra_links["hn_discussion"] = f"https://news.ycombinator.com/item?id={article['hn_object_id']}"

    return {
        "article_id": article["id"],
        "source_id": article["source_id"],
        "source_name": article["source_name"],
        "source_domain": article["source_domain"],
        "url": article["url"],
        "title": extracted_title or article["title"],
        "author": author or article.get("author") or "",
        "published_at": published_at or article.get("published_at") or "",
        "region": article.get("region") or "Global",
        "status": status,  # ok | partial | blocked | error
        "http_status": http_status,
        "blocks": blocks,
        "comments": comments,
        "word_count": words,
        "read_minutes": read_minutes,
        "message": message,
        "cached": cached,
        "extra_links": extra_links,
        "alternate_sources": alternate_sources or [],
    }


async def get_article_reader(
    article_id: int,
    refresh: bool = False,
    cluster_id: int | None = None,
) -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        if row is None:
            raise KeyError(f"Article {article_id} not found")
        article = dict(row)

        # Fetch alternate sources from cluster if provided (or any cluster containing this article).
        alt_rows = []
        if cluster_id is not None:
            alt_rows = conn.execute(
                """
                SELECT a.id, a.source_id, a.source_name, a.source_domain, a.url, a.title,
                       a.published_at, a.hn_object_id, a.arxiv_id
                FROM story_cluster_articles sca
                JOIN articles a ON a.id = sca.article_id
                WHERE sca.cluster_id = ?
                ORDER BY sca.is_primary DESC, a.published_at ASC
                """,
                (cluster_id,),
            ).fetchall()
        alternate_sources = [dict(r) for r in alt_rows]

        if not refresh:
            cached = conn.execute(
                "SELECT * FROM article_reader_cache WHERE article_id = ?", (article_id,)
            ).fetchone()
            if cached is not None:
                return _format_reader_payload(
                    article=article,
                    status=cached["status"],
                    blocks=json.loads(cached["blocks_json"] or "[]"),
                    comments=json.loads(cached["comments_json"] or "[]"),
                    http_status=cached["http_status"],
                    extracted_title=cached["extracted_title"],
                    author=cached["author"],
                    published_at=cached["published_at"],
                    message=cached["message"],
                    cached=True,
                    alternate_sources=alternate_sources,
                )

    url = article["url"]
    hn_id = article.get("hn_object_id")
    arxiv_id = article.get("arxiv_id")
    blocks: list[dict[str, str]] = []
    comments: list[dict[str, Any]] = []
    http_status: int | None = None
    status = "partial"
    message: str | None = None
    extracted_title: str | None = None
    author: str | None = None
    pub_date: str | None = None

    async with httpx.AsyncClient(follow_redirects=True, timeout=20.0) as client:
        # Always pull HN discussion comments when an HN object ID is attached.
        if hn_id:
            comments = await _fetch_hn_comments(client, str(hn_id), limit=12)

        # Case 1: arXiv preprint — show clean structured abstract & direct HTML/PDF links.
        if arxiv_id or article["source_id"] == "arxiv_api":
            raw_abs = (article.get("raw_summary") or "").strip()
            blocks = [{"type": "h2", "text": "Abstract"}]
            if raw_abs:
                blocks.append({"type": "p", "text": raw_abs})
            status = "ok"
            message = "Showing the full arXiv abstract and metadata. Use the HTML or PDF buttons below to open the complete paper."

        # Case 2: Self-post on Hacker News (Ask HN / Show HN text post).
        elif "news.ycombinator.com/item?id=" in url:
            raw_txt = (article.get("raw_summary") or "").strip()
            if raw_txt and not raw_txt.startswith("Discussion on Hacker News"):
                for part in re.split(r"\n{2,}|(?<=[.!?])\s+(?=[A-Z])", raw_txt):
                    pt = part.strip()
                    if pt:
                        blocks.append({"type": "p", "text": pt})
            status = "ok" if (blocks or comments) else "partial"
            message = "Loaded Hacker News post and top community comments directly inside The AI Times."

        # Case 3: Google News RSS redirect wrapper — note transparently if page blocks extraction.
        elif "news.google.com/rss/articles/" in url:
            raw_sum = (article.get("raw_summary") or "").strip()
            if raw_sum:
                blocks.append({"type": "p", "text": raw_sum})
            status = "partial"
            message = (
                "This story came from Google News RSS search, which wraps the publisher URL behind a redirect link. "
                "Click 'Open original site' below (or choose another source tab above) to read the full article."
            )

        # Case 4: PDF link — cannot render prose cleanly as paragraphs; show summary + open PDF CTA.
        elif url.lower().endswith(".pdf"):
            raw_sum = (article.get("raw_summary") or "").strip()
            if raw_sum:
                blocks.append({"type": "p", "text": raw_sum})
            status = "partial"
            message = "This source is a PDF document. Open the original link below to view the full PDF."

        # Case 5: Normal web article — fetch & extract full reader text via trafilatura.
        else:
            try:
                resp = await client.get(
                    url,
                    headers={
                        "User-Agent": (
                            "Mozilla/5.0 (compatible; TheAITimesReader/1.0; "
                            "+https://github.com/AMOGHPATILM/AI-news)"
                        ),
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    },
                )
                http_status = resp.status_code
                if http_status in (401, 402, 403, 405, 429):
                    status = "blocked"
                    message = (
                        f"Publisher returned HTTP {http_status} (paywall or automated-reader protection). "
                        "We do not bypass paywalls or bot checks — showing the saved summary instead."
                    )
                    if article.get("raw_summary"):
                        blocks = [{"type": "p", "text": article["raw_summary"]}]
                elif http_status >= 400:
                    status = "error"
                    message = f"Could not load article page (HTTP {http_status}). Showing saved summary instead."
                    if article.get("raw_summary"):
                        blocks = [{"type": "p", "text": article["raw_summary"]}]
                elif "text/html" not in resp.headers.get("content-type", "").lower() and "xml" not in resp.headers.get("content-type", "").lower():
                    status = "partial"
                    message = f"Non-HTML response ({resp.headers.get('content-type', 'unknown')}). Open original link to view."
                    if article.get("raw_summary"):
                        blocks = [{"type": "p", "text": article["raw_summary"]}]
                else:
                    html_bytes = resp.content[:MAX_HTML_BYTES]
                    html_text = html_bytes.decode(resp.encoding or "utf-8", errors="replace")
                    xml_out = trafilatura.extract(
                        html_text,
                        url=str(resp.url),
                        output_format="xml",
                        include_comments=False,
                        include_tables=False,
                        favor_recall=True,
                    )
                    meta = trafilatura.extract_metadata(html_text, default_url=str(resp.url))
                    if meta:
                        extracted_title = meta.title or None
                        author = meta.author or None
                        pub_date = meta.date or None

                    blocks = _parse_trafilatura_xml(xml_out or "")
                    words, _ = _word_stats(blocks)
                    if words >= 60:
                        status = "ok"
                        message = None
                    else:
                        status = "partial"
                        message = (
                            "Only a short excerpt could be extracted (the site may use client-side JS or a soft paywall). "
                            "Showing the saved summary plus any extracted text."
                        )
                        if article.get("raw_summary"):
                            raw_s = article["raw_summary"].strip()
                            if not any(b["text"][:40] in raw_s for b in blocks):
                                blocks.insert(0, {"type": "p", "text": raw_s})
            except Exception as exc:
                status = "error"
                message = f"Could not fetch original page ({type(exc).__name__}). Showing saved summary instead."
                if article.get("raw_summary"):
                    blocks = [{"type": "p", "text": article["raw_summary"]}]

    words, read_minutes = _word_stats(blocks)
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO article_reader_cache (
                article_id, status, http_status, extracted_title, author, published_at,
                blocks_json, comments_json, word_count, read_minutes, message, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(article_id) DO UPDATE SET
                status = excluded.status,
                http_status = excluded.http_status,
                extracted_title = excluded.extracted_title,
                author = excluded.author,
                published_at = excluded.published_at,
                blocks_json = excluded.blocks_json,
                comments_json = excluded.comments_json,
                word_count = excluded.word_count,
                read_minutes = excluded.read_minutes,
                message = excluded.message,
                fetched_at = excluded.fetched_at
            """,
            (
                article_id,
                status,
                http_status,
                extracted_title,
                author,
                pub_date,
                json.dumps(blocks, ensure_ascii=False),
                json.dumps(comments, ensure_ascii=False),
                words,
                read_minutes,
                message,
                utc_now_iso(),
            ),
        )

    return _format_reader_payload(
        article=article,
        status=status,
        blocks=blocks,
        comments=comments,
        http_status=http_status,
        extracted_title=extracted_title,
        author=author,
        published_at=pub_date,
        message=message,
        cached=False,
        alternate_sources=alternate_sources,
    )
