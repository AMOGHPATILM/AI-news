"""GDELT DOC 2.0 ingestion adapter for international AI news with strict polite spacing."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from backend.config import SourceConfig, USER_AGENT
from backend.ingest.rss import FetchResult
from backend.pipeline.normalize import (
    canonicalize_url,
    clean_title,
    compute_content_hash,
    extract_domain,
    is_ai_relevant,
    parse_datetime_utc,
    to_iso_utc,
)

# Regional English-language GDELT queries covering non-US AI developments + global policy.
GDELT_REGIONAL_QUERIES: tuple[tuple[str, str, str], ...] = (
    (
        "Europe",
        '("artificial intelligence" OR "AI Act" OR "Mistral") (Europe OR EU OR UK OR France OR Germany) sourcelang:english',
        "Europe",
    ),
    (
        "China & East Asia",
        '("artificial intelligence" OR "DeepSeek" OR "Qwen" OR "AI model") (China OR Japan OR "South Korea" OR Taiwan) sourcelang:english',
        "Asia-Pacific",
    ),
    (
        "India & South Asia",
        '("artificial intelligence" OR "generative AI") (India OR Bengaluru OR "New Delhi") sourcelang:english',
        "India & South Asia",
    ),
    (
        "Middle East, Africa & LatAm",
        '("artificial intelligence" OR "AI policy" OR "AI data center") (UAE OR "Saudi Arabia" OR Africa OR Kenya OR Nigeria OR Brazil OR Mexico) sourcelang:english',
        "Global",
    ),
)

COUNTRY_TO_REGION: dict[str, str] = {
    "United States": "North America",
    "Canada": "North America",
    "United Kingdom": "Europe",
    "France": "Europe",
    "Germany": "Europe",
    "Italy": "Europe",
    "Spain": "Europe",
    "Netherlands": "Europe",
    "Ireland": "Europe",
    "Sweden": "Europe",
    "Switzerland": "Europe",
    "Belgium": "Europe",
    "Poland": "Europe",
    "China": "China",
    "Hong Kong": "China",
    "Japan": "Asia-Pacific",
    "South Korea": "Asia-Pacific",
    "Taiwan": "Asia-Pacific",
    "Singapore": "Asia-Pacific",
    "Australia": "Asia-Pacific",
    "India": "India & South Asia",
    "Pakistan": "India & South Asia",
    "Bangladesh": "India & South Asia",
    "United Arab Emirates": "Middle East & Africa",
    "Saudi Arabia": "Middle East & Africa",
    "Israel": "Middle East & Africa",
    "Qatar": "Middle East & Africa",
    "South Africa": "Middle East & Africa",
    "Kenya": "Middle East & Africa",
    "Nigeria": "Middle East & Africa",
    "Egypt": "Middle East & Africa",
    "Brazil": "Latin America",
    "Mexico": "Latin America",
    "Argentina": "Latin America",
    "Chile": "Latin America",
    "Colombia": "Latin America",
}

# Skip obvious spammy/aggregating syndicated domains.
LOW_SIGNAL_DOMAINS = {
    "biztoc.com",
    "news.google.com",
    "msn.com",
    "yahoo.com",
    "finanznachrichten.de",
    "marketscreener.com",
    "prnewswire.com",
    "globenewswire.com",
    "businesswire.com",
}


def _fmt_gdelt_dt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")


async def fetch_gdelt(
    client: httpx.AsyncClient,
    source: SourceConfig,
    window_start: datetime,
    window_end: datetime,
) -> FetchResult:
    t0 = time.monotonic()
    now_utc = datetime.now(timezone.utc)
    now_iso = to_iso_utc(now_utc)
    gdelt_cutoff = now_utc - timedelta(days=89)
    if window_end < gdelt_cutoff:
        return FetchResult(
            source_id=source.id,
            status="skipped",
            duration_ms=0,
            gap_note=(
                f"GDELT DOC 2.0 API only searches roughly the last 90 days "
                f"(after {gdelt_cutoff.date().isoformat()}); historical coverage relies on "
                f"Google News RSS, HN Algolia, arXiv, and archive feeds."
            ),
        )
    clamped_note = ""
    if window_start < gdelt_cutoff:
        window_start = gdelt_cutoff
        clamped_note = f" (clamped to {gdelt_cutoff.date().isoformat()} due to GDELT ~90-day API limit)"

    seen_urls: set[str] = set()
    items: list[dict[str, Any]] = []
    dates: list[datetime] = []
    total_fetched = 0
    errors: list[str] = []
    rate_limited_hits = 0
    last_http_status: int | None = None

    for idx, (label, query, default_region) in enumerate(GDELT_REGIONAL_QUERIES):
        if idx > 0:
            # GDELT DOC 2.0 requests >= 5 seconds between calls.
            await asyncio.sleep(5.8)

        params = {
            "query": query,
            "mode": "ArtList",
            "format": "json",
            "sort": "DateDesc",
            "maxrecords": 45,
            "startdatetime": _fmt_gdelt_dt(window_start),
            "enddatetime": _fmt_gdelt_dt(window_end),
        }

        resp = None
        for attempt in range(2):
            try:
                resp = await client.get(
                    source.url,
                    params=params,
                    headers={"User-Agent": USER_AGENT},
                    timeout=25.0,
                )
                last_http_status = resp.status_code
                if resp.status_code == 429:
                    rate_limited_hits += 1
                    if attempt == 0:
                        await asyncio.sleep(7.0)
                        continue
                    errors.append(f"HTTP 429 rate limited on '{label}'")
                    resp = None
                    break
                break
            except Exception as exc:
                if attempt == 0:
                    await asyncio.sleep(3.0)
                    continue
                errors.append(f"{type(exc).__name__} on '{label}': {str(exc)[:100]}")
                resp = None

        if resp is None:
            continue
        if resp.status_code >= 400:
            errors.append(f"HTTP {resp.status_code} on '{label}'")
            continue

        body_text = resp.text.strip()
        if not body_text.startswith("{"):
            # GDELT occasionally returns plain-text rate limit / notice messages with HTTP 200.
            if "limit" in body_text.lower() or "please" in body_text.lower():
                rate_limited_hits += 1
                errors.append(f"GDELT throttle notice on '{label}': {body_text[:120]}")
            else:
                errors.append(f"Non-JSON response on '{label}': {body_text[:120]}")
            continue

        try:
            payload = resp.json()
        except Exception as exc:
            errors.append(f"JSON decode error on '{label}': {str(exc)[:80]}")
            continue

        articles = payload.get("articles") or []
        total_fetched += len(articles)

        for art in articles:
            url = (art.get("url") or "").strip()
            title = clean_title(art.get("title") or "")
            if not url or not title or not url.startswith(("http://", "https://")):
                continue

            canonical = canonicalize_url(url)
            if canonical in seen_urls:
                continue
            domain = extract_domain(art.get("domain") or canonical)
            if domain == "unknown":
                domain = extract_domain(canonical)
            if any(domain == d or domain.endswith("." + d) for d in LOW_SIGNAL_DOMAINS):
                continue
            if not is_ai_relevant(title):
                continue

            dt = parse_datetime_utc(art.get("seendate"))
            if dt is None or dt < window_start or dt > window_end:
                continue

            seen_urls.add(canonical)
            dates.append(dt)

            src_country = (art.get("sourcecountry") or "").strip()
            region = COUNTRY_TO_REGION.get(src_country, default_region)
            if label == "China & East Asia" and ("china" in title.lower() or "deepseek" in title.lower() or "qwen" in title.lower()):
                region = "China"

            # GDELT ArtList returns metadata only (no article body), so keep summary factual & honest.
            origin_desc = f"{domain} ({src_country})" if src_country else domain
            summary = f"International report indexed by GDELT from {origin_desc} under {label} coverage."

            items.append(
                {
                    "source_id": source.id,
                    "source_name": domain,
                    "source_domain": domain,
                    "canonical_url": canonical,
                    "url": url,
                    "title": title,
                    "raw_summary": summary,
                    "author": "",
                    "published_at": to_iso_utc(dt),
                    "published_source": "gdelt_doc_2",
                    "fetched_at": now_iso,
                    "region": region,
                    "language": "en",
                    "section_hint": "Around the World",
                    "content_hash": compute_content_hash(title, canonical),
                    "extra": {
                        "sourcecountry": src_country,
                        "gdelt_region_query": label,
                        "socialimage": art.get("socialimage") or "",
                        "metadata_only": True,
                    },
                }
            )

    oldest_dt = min(dates) if dates else None
    newest_dt = max(dates) if dates else None

    if not items and rate_limited_hits > 0:
        return FetchResult(
            source_id=source.id,
            status="rate_limited",
            http_status=429,
            duration_ms=int((time.monotonic() - t0) * 1000),
            error_message="; ".join(errors[:4]),
            gap_note="GDELT DOC 2.0 rate-limited all regional calls; retry later or rely on Rest of World + accumulated DB.",
        )
    if not items and errors:
        return FetchResult(
            source_id=source.id,
            status="failed",
            http_status=last_http_status,
            duration_ms=int((time.monotonic() - t0) * 1000),
            error_message="; ".join(errors[:4]),
            gap_note="GDELT DOC 2.0 failed; existing DB articles retained.",
        )

    if errors:
        status = "rate_limited" if rate_limited_hits and not items else "partial"
        gap_note = f"GDELT partial coverage ({len(GDELT_REGIONAL_QUERIES) - len(errors)}/{len(GDELT_REGIONAL_QUERIES)} regions succeeded){clamped_note}: {'; '.join(errors[:3])}"
    else:
        status = "partial" if clamped_note else "ok"
        gap_note = f"GDELT provides headline/URL/date metadata only{clamped_note}."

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
