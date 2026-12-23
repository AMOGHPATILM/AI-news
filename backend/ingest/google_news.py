"""Google News RSS date-search adapter for arbitrary historical windows (e.g. Jan 2026)."""

from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import feedparser
import httpx

from backend.config import SourceConfig, USER_AGENT
from backend.ingest.rss import FetchResult
from backend.pipeline.normalize import (
    canonicalize_url,
    clean_html_text,
    clean_title,
    compute_content_hash,
    extract_domain,
    is_ai_relevant,
    parse_datetime_utc,
    to_iso_utc,
)

# Queries cover official labs, models, policy, business, and international developments.
GNEWS_QUERIES: tuple[tuple[str, str, str], ...] = (
    ("Frontier AI Labs", 'OpenAI OR Anthropic OR DeepMind OR Gemini OR Mistral OR DeepSeek', "Global"),
    ("AI Policy & Business", '"artificial intelligence" (regulation OR lawsuit OR funding OR Nvidia OR chip)', "Global"),
    ("AI Europe & UK", '"artificial intelligence" (EU OR Europe OR UK OR France OR Germany)', "Europe"),
    ("AI India & Asia", '"artificial intelligence" (India OR China OR Japan OR "South Korea" OR Singapore)', "Asia-Pacific"),
)


def _date_chunks(start: datetime, end: datetime, max_chunk_days: int = 31) -> list[tuple[datetime, datetime]]:
    """Split large date ranges into <=31-day chunks (capped at 6 evenly spaced/recent slices if huge)."""
    chunks: list[tuple[datetime, datetime]] = []
    cur = start
    while cur < end:
        nxt = min(end, cur + timedelta(days=max_chunk_days))
        chunks.append((cur, nxt))
        cur = nxt
    if len(chunks) > 6:
        # Keep evenly sampled slices across the full span so long 1-year requests finish quickly.
        step = len(chunks) / 6
        chunks = [chunks[int(i * step)] for i in range(6)]
    return chunks


def _strip_publisher_suffix(title: str, publisher: str) -> str:
    if not publisher:
        return title
    pattern = re.compile(r"\s*[-–|]\s*" + re.escape(publisher) + r"\s*$", re.IGNORECASE)
    return pattern.sub("", title).strip() or title


async def fetch_google_news(
    client: httpx.AsyncClient,
    source: SourceConfig,
    window_start: datetime,
    window_end: datetime,
) -> FetchResult:
    t0 = time.monotonic()
    now_iso = to_iso_utc(datetime.now(timezone.utc))
    chunks = _date_chunks(window_start, window_end, max_chunk_days=31)

    seen_hashes: set[str] = set()
    items: list[dict[str, Any]] = []
    dates: list[datetime] = []
    total_fetched = 0
    errors: list[str] = []
    last_http_status: int | None = None

    for c_start, c_end in chunks:
        after_str = c_start.astimezone(timezone.utc).strftime("%Y-%m-%d")
        before_str = (c_end.astimezone(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")

        for label, q_base, default_region in GNEWS_QUERIES:
            params = {
                "q": f"({q_base}) after:{after_str} before:{before_str}",
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en",
            }
            try:
                resp = await client.get(
                    source.url,
                    params=params,
                    headers={"User-Agent": USER_AGENT},
                    timeout=20.0,
                    follow_redirects=True,
                )
                last_http_status = resp.status_code
                if resp.status_code == 429:
                    errors.append(f"HTTP 429 on '{label}' ({after_str})")
                    await asyncio.sleep(1.5)
                    continue
                if resp.status_code >= 400:
                    errors.append(f"HTTP {resp.status_code} on '{label}' ({after_str})")
                    continue

                parsed = feedparser.parse(resp.content)
                entries = list(parsed.entries or [])
                total_fetched += len(entries)

                for entry in entries[:35]:
                    link = (entry.get("link") or "").strip()
                    raw_title = clean_title(entry.get("title") or "")
                    if not link or not raw_title:
                        continue

                    src_info = entry.get("source") or {}
                    pub_name = clean_title(str(src_info.get("title") or "")) if isinstance(src_info, dict) else ""
                    pub_url = str(src_info.get("href") or "") if isinstance(src_info, dict) else ""
                    title = _strip_publisher_suffix(raw_title, pub_name)

                    if not is_ai_relevant(title, pub_name):
                        continue

                    dt = parse_datetime_utc(getattr(entry, "published_parsed", None) or entry.get("published"))
                    if dt is None or dt < window_start - timedelta(days=1) or dt > window_end + timedelta(days=1):
                        continue

                    ch = compute_content_hash(title, link)
                    if ch in seen_hashes:
                        continue
                    seen_hashes.add(ch)
                    dates.append(dt)

                    pub_domain = extract_domain(pub_url) if pub_url else extract_domain(link)
                    if pub_domain == "unknown":
                        pub_domain = "news.google.com"
                    display_source = pub_name or pub_domain
                    raw_summary = clean_html_text(entry.get("summary") or "", max_len=500)
                    # Google News RSS summary often just repeats the title + publisher; keep clean provenance.
                    if not raw_summary or len(raw_summary) < len(title) + 25 or title[:35].lower() in raw_summary.lower():
                        raw_summary = f"Reported by {display_source} ({dt.date().isoformat()}) and indexed via Google News date search ({label})."

                    items.append(
                        {
                            "source_id": source.id,
                            "source_name": display_source,
                            "source_domain": pub_domain,
                            "canonical_url": canonicalize_url(link),
                            "url": link,
                            "title": title,
                            "raw_summary": raw_summary,
                            "author": "",
                            "published_at": to_iso_utc(dt),
                            "published_source": "google_news_rss",
                            "fetched_at": now_iso,
                            "region": default_region,
                            "language": "en",
                            "section_hint": "Around the World" if default_region in ("Europe", "Asia-Pacific") else None,
                            "content_hash": ch,
                            "extra": {
                                "publisher_url": pub_url,
                                "gnews_batch": label,
                                "gnews_wrapper": True,
                            },
                        }
                    )
            except Exception as exc:
                errors.append(f"{type(exc).__name__} on '{label}': {str(exc)[:90]}")
            await asyncio.sleep(0.35)

    oldest_dt = min(dates) if dates else None
    newest_dt = max(dates) if dates else None

    if not items and errors:
        return FetchResult(
            source_id=source.id,
            status="failed",
            http_status=last_http_status,
            duration_ms=int((time.monotonic() - t0) * 1000),
            error_message="; ".join(errors[:4]),
            gap_note="Google News RSS date-search queries failed.",
        )

    status = "partial" if errors else "ok"
    gap_note = (
        f"Partial errors: {'; '.join(errors[:3])}"
        if errors
        else f"Google News RSS date-search across {len(chunks)} slice(s). Links wrap publisher redirects; use original link when Reader View cannot follow."
    )
    return FetchResult(
        source_id=source.id,
        status=status,
        http_status=last_http_status,
        items=items,
        items_fetched=total_fetched,
        items_in_window=len(items),
        oldest_item_date=to_iso_utc(oldest_dt) if oldest_dt else None,
        newest_item_date=to_iso_utc(newest_dt) if newest_dt else None,
        duration_ms=int((time.monotonic() - t0) * 1000),
        gap_note=gap_note,
    )
