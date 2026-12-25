"""RSS / Atom ingestion adapter with strict date parsing and gap reporting."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import feedparser
import httpx

from backend.config import SourceConfig, USER_AGENT
from backend.pipeline.normalize import (
    canonicalize_url,
    clean_html_text,
    clean_title,
    compute_content_hash,
    extract_arxiv_id,
    extract_domain,
    is_ai_relevant,
    parse_datetime_utc,
    to_iso_utc,
)


@dataclass
class FetchResult:
    source_id: str
    status: str  # ok | partial | rate_limited | failed | skipped
    http_status: int | None = None
    items: list[dict[str, Any]] = field(default_factory=list)
    items_fetched: int = 0
    items_in_window: int = 0
    oldest_item_date: str | None = None
    newest_item_date: str | None = None
    duration_ms: int = 0
    gap_note: str | None = None
    error_message: str | None = None


def _entry_date(entry: Any) -> datetime | None:
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        val = getattr(entry, attr, None)
        if val is not None:
            dt = parse_datetime_utc(val)
            if dt:
                return dt
    for key in ("published", "updated", "created", "dc_date"):
        val = entry.get(key)
        if val:
            dt = parse_datetime_utc(val)
            if dt:
                return dt
    return None


def _entry_summary(entry: Any) -> str:
    raw_summary = entry.get("summary") or entry.get("description") or ""
    cleaned_summary = clean_html_text(str(raw_summary), max_len=1600) if raw_summary else ""
    cleaned_content = ""
    content_list = entry.get("content") or []
    if content_list and isinstance(content_list, list):
        first = content_list[0]
        raw_content = first.get("value", "") if isinstance(first, dict) else ""
        if raw_content:
            cleaned_content = clean_html_text(str(raw_content), max_len=1600)
    return cleaned_content if len(cleaned_content) > len(cleaned_summary) else cleaned_summary


def _entry_author(entry: Any) -> str:
    author = entry.get("author") or ""
    if not author and entry.get("authors"):
        names = [a.get("name", "") for a in entry.get("authors", []) if isinstance(a, dict)]
        author = ", ".join(n for n in names if n)
    return clean_title(str(author))[:160]


async def fetch_rss(
    client: httpx.AsyncClient,
    source: SourceConfig,
    window_start: datetime,
    window_end: datetime,
) -> FetchResult:
    t0 = time.monotonic()
    try:
        resp = await client.get(
            source.url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
            },
            timeout=25.0,
            follow_redirects=True,
        )
        http_status = resp.status_code
        if http_status == 429:
            return FetchResult(
                source_id=source.id,
                status="rate_limited",
                http_status=429,
                duration_ms=int((time.monotonic() - t0) * 1000),
                error_message="HTTP 429 rate limited by remote host.",
                gap_note="Rate limited during this run; existing DB articles retained.",
            )
        if http_status >= 400:
            return FetchResult(
                source_id=source.id,
                status="failed",
                http_status=http_status,
                duration_ms=int((time.monotonic() - t0) * 1000),
                error_message=f"HTTP {http_status} from {source.url}",
                gap_note="Source failed to respond cleanly.",
            )

        parsed = feedparser.parse(resp.content)
        entries = list(parsed.entries or [])
        if not entries and parsed.bozo:
            return FetchResult(
                source_id=source.id,
                status="failed",
                http_status=http_status,
                duration_ms=int((time.monotonic() - t0) * 1000),
                error_message=f"Feed parse error: {str(parsed.bozo_exception)[:240]}",
                gap_note="Unparseable XML/HTML response.",
            )

        fetched_dates: list[datetime] = []
        items: list[dict[str, Any]] = []
        skipped_no_date = 0
        now_iso = to_iso_utc(datetime.now(timezone.utc))

        for entry in entries[: max(source.max_items * 2, 200)]:
            link = (entry.get("link") or "").strip()
            title = clean_title(entry.get("title") or "")
            if not link or not title or not link.startswith(("http://", "https://")):
                continue
            dt = _entry_date(entry)
            if dt is None:
                skipped_no_date += 1
                continue
            # Guard against implausible future dates (allow +1 day for TZ quirks).
            if dt > window_end + timedelta(days=1):
                continue
            fetched_dates.append(dt)
            if dt < window_start:
                continue

            summary = _entry_summary(entry)
            if source.ai_filter and not is_ai_relevant(title, summary):
                continue

            canonical = canonicalize_url(link)
            items.append(
                {
                    "source_id": source.id,
                    "source_name": source.name.replace(" (Mirror)", ""),
                    "source_domain": extract_domain(canonical),
                    "canonical_url": canonical,
                    "url": link,
                    "title": title,
                    "raw_summary": summary,
                    "author": _entry_author(entry),
                    "published_at": to_iso_utc(dt),
                    "published_source": "rss",
                    "fetched_at": now_iso,
                    "region": source.default_region,
                    "language": "en",
                    "section_hint": source.section_hint,
                    "content_hash": compute_content_hash(title, canonical),
                    "arxiv_id": extract_arxiv_id(canonical),
                    "extra": {
                        "feed_type": source.source_type,
                        "tags": [
                            str(t.get("term", ""))
                            for t in (entry.get("tags") or [])[:6]
                            if isinstance(t, dict) and t.get("term")
                        ],
                    },
                }
            )
            if len(items) >= source.max_items:
                break

        oldest_dt = min(fetched_dates) if fetched_dates else None
        newest_dt = max(fetched_dates) if fetched_dates else None

        gap_notes: list[str] = []
        status = "ok"
        if oldest_dt is None:
            status = "partial"
            gap_notes.append("No dated entries returned by feed.")
        elif oldest_dt > window_start + timedelta(days=2) and not source.supports_date_search:
            status = "partial"
            gap_notes.append(
                f"Rolling RSS only reaches back to {oldest_dt.date().isoformat()} "
                f"(window starts {window_start.date().isoformat()})."
            )
        if skipped_no_date:
            gap_notes.append(f"Skipped {skipped_no_date} undated item(s) to avoid inventing dates.")
        if source.source_type == "mirror_rss":
            gap_notes.append("Community RSS mirror (lab has no native RSS).")

        return FetchResult(
            source_id=source.id,
            status=status,
            http_status=http_status,
            items=items,
            items_fetched=len(entries),
            items_in_window=len(items),
            oldest_item_date=to_iso_utc(oldest_dt) if oldest_dt else None,
            newest_item_date=to_iso_utc(newest_dt) if newest_dt else None,
            duration_ms=int((time.monotonic() - t0) * 1000),
            gap_note=" ".join(gap_notes) if gap_notes else None,
        )
    except Exception as exc:
        return FetchResult(
            source_id=source.id,
            status="failed",
            duration_ms=int((time.monotonic() - t0) * 1000),
            error_message=f"{type(exc).__name__}: {str(exc)[:240]}",
            gap_note="Fetch exception; existing DB articles retained.",
        )
