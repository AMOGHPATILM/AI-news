"""Hacker News (Algolia API) ingestion adapter with exact date-range filtering."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from backend.config import SourceConfig, USER_AGENT
from backend.ingest.rss import FetchResult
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

# High-signal AI queries executed against HN Algolia for full 7/30/60-day coverage.
HN_QUERIES: tuple[str, ...] = (
    "OpenAI OR ChatGPT",
    "Anthropic OR Claude",
    "Gemini OR DeepMind",
    "LLM OR \"language model\"",
    "Mistral OR DeepSeek OR Llama OR Qwen",
    "NVIDIA AI OR \"AI chips\"",
    "\"AI regulation\" OR \"AI Act\" OR \"AI policy\" OR \"AI safety\"",
    "\"AI agent\" OR \"AI coding\" OR \"artificial intelligence\"",
)


async def fetch_hackernews(
    client: httpx.AsyncClient,
    source: SourceConfig,
    window_start: datetime,
    window_end: datetime,
) -> FetchResult:
    t0 = time.monotonic()
    start_ts = int(window_start.timestamp())
    end_ts = int(window_end.timestamp())
    now_iso = to_iso_utc(datetime.now(timezone.utc))

    seen_ids: set[str] = set()
    items: list[dict[str, Any]] = []
    dates: list[datetime] = []
    total_raw_hits = 0
    errors: list[str] = []
    last_http_status: int | None = None

    for query in HN_QUERIES:
        params = {
            "query": query,
            "tags": "story",
            "numericFilters": f"created_at_i>={start_ts},created_at_i<={end_ts},points>=25",
            "hitsPerPage": 45,
        }
        try:
            resp = await client.get(
                "https://hn.algolia.com/api/v1/search",
                params=params,
                headers={"User-Agent": USER_AGENT},
                timeout=20.0,
            )
            last_http_status = resp.status_code
            if resp.status_code == 429:
                errors.append(f"429 rate limit on query '{query}'")
                await asyncio.sleep(1.5)
                continue
            if resp.status_code >= 400:
                errors.append(f"HTTP {resp.status_code} on query '{query}'")
                continue

            data = resp.json()
            hits = data.get("hits") or []
            total_raw_hits += len(hits)

            for hit in hits:
                object_id = str(hit.get("objectID") or "").strip()
                if not object_id or object_id in seen_ids:
                    continue
                seen_ids.add(object_id)

                title = clean_title(hit.get("title") or "")
                if not title:
                    continue
                # Skip Ask HN / Show HN noise unless high impact and clearly AI.
                ext_url = (hit.get("url") or "").strip()
                hn_link = f"https://news.ycombinator.com/item?id={object_id}"
                target_url = ext_url if ext_url.startswith(("http://", "https://")) else hn_link
                story_text = clean_html_text(hit.get("story_text") or "", max_len=1000)
                if not is_ai_relevant(title, f"{story_text} {target_url}"):
                    continue

                dt = parse_datetime_utc(hit.get("created_at_i") or hit.get("created_at"))
                if dt is None or dt < window_start or dt > window_end:
                    continue
                dates.append(dt)

                points = int(hit.get("points") or 0)
                comments = int(hit.get("num_comments") or 0)
                canonical = canonicalize_url(target_url)
                domain = extract_domain(canonical)
                arxiv_id = extract_arxiv_id(canonical)

                if story_text:
                    summary = story_text
                else:
                    summary = (
                        f"Discussion on Hacker News ({points} points, {comments} comments) "
                        f"linking to {domain}."
                    )

                items.append(
                    {
                        "source_id": source.id,
                        "source_name": "Hacker News",
                        "source_domain": domain,
                        "canonical_url": canonical,
                        "url": target_url,
                        "title": title,
                        "raw_summary": summary,
                        "author": str(hit.get("author") or ""),
                        "published_at": to_iso_utc(dt),
                        "published_source": "hn_algolia",
                        "fetched_at": now_iso,
                        "region": "Global",
                        "language": "en",
                        "section_hint": "Research" if arxiv_id else None,
                        "content_hash": compute_content_hash(title, canonical),
                        "hn_points": points,
                        "hn_comments": comments,
                        "hn_object_id": object_id,
                        "arxiv_id": arxiv_id,
                        "extra": {
                            "hn_discussion_url": hn_link,
                            "hn_query": query,
                        },
                    }
                )
        except Exception as exc:
            errors.append(f"{type(exc).__name__} on '{query}': {str(exc)[:100]}")
        await asyncio.sleep(0.25)

    oldest_dt = min(dates) if dates else None
    newest_dt = max(dates) if dates else None

    if not items and errors:
        return FetchResult(
            source_id=source.id,
            status="failed",
            http_status=last_http_status,
            duration_ms=int((time.monotonic() - t0) * 1000),
            error_message="; ".join(errors[:4]),
            gap_note="HN Algolia queries failed.",
        )

    status = "partial" if errors else "ok"
    gap_note = f"Partial errors: {'; '.join(errors[:3])}" if errors else None

    return FetchResult(
        source_id=source.id,
        status=status,
        http_status=last_http_status,
        items=items,
        items_fetched=total_raw_hits,
        items_in_window=len(items),
        oldest_item_date=to_iso_utc(oldest_dt) if oldest_dt else None,
        newest_item_date=to_iso_utc(newest_dt) if newest_dt else None,
        duration_ms=int((time.monotonic() - t0) * 1000),
        gap_note=gap_note,
    )
