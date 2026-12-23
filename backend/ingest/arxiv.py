"""arXiv API ingestion adapter with submittedDate filtering and polite 3.2s spacing."""

from __future__ import annotations

import asyncio
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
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
    parse_datetime_utc,
    to_iso_utc,
)

ATOM_NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

# Two targeted queries keep payload crisp and capture high-impact AI/ML/CL papers across the window.
ARXIV_QUERIES: tuple[tuple[str, str], ...] = (
    (
        "Core AI/LLM/Reasoning",
        "(cat:cs.AI OR cat:cs.CL OR cat:cs.LG) AND (ti:LLM OR ti:reasoning OR ti:agent OR ti:multimodal OR ti:model OR ti:transformer OR ti:benchmark OR ti:safety OR ti:alignment)",
    ),
    (
        "Frontier & Open Models",
        "(cat:cs.AI OR cat:cs.LG OR cat:cs.CV) AND (all:diffusion OR all:\"foundation model\" OR all:\"reinforcement learning\" OR all:\"vision-language\" OR all:\"world model\" OR all:\"open-weight\")",
    ),
)


def _format_arxiv_date(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M")


def _arxiv_slices(start: datetime, end: datetime, slice_days: int = 45) -> list[tuple[datetime, datetime]]:
    slices: list[tuple[datetime, datetime]] = []
    cur = start
    while cur < end:
        nxt = min(end, cur + timedelta(days=slice_days))
        slices.append((cur, nxt))
        cur = nxt
    if len(slices) > 3:
        step = len(slices) / 3
        slices = [slices[int(i * step)] for i in range(3)]
    return slices


async def fetch_arxiv(
    client: httpx.AsyncClient,
    source: SourceConfig,
    window_start: datetime,
    window_end: datetime,
) -> FetchResult:
    t0 = time.monotonic()
    now_iso = to_iso_utc(datetime.now(timezone.utc))
    slices = _arxiv_slices(window_start, window_end)

    seen_arxiv: set[str] = set()
    items: list[dict[str, Any]] = []
    dates: list[datetime] = []
    total_fetched = 0
    errors: list[str] = []
    last_http_status: int | None = None
    req_count = 0

    for s_start, s_end in slices:
        date_clause = f"submittedDate:[{_format_arxiv_date(s_start)} TO {_format_arxiv_date(s_end)}]"
        for label, topic_query in ARXIV_QUERIES:
            if req_count > 0:
                # Official arXiv Terms: at most 1 request every 3 seconds.
                await asyncio.sleep(3.2)
            req_count += 1

            full_query = f"({topic_query}) AND {date_clause}"
            params = {
                "search_query": full_query,
                "start": 0,
                "max_results": 40 if len(slices) == 1 else 25,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            }
            try:
                resp = await client.get(
                    source.url,
                    params=params,
                    headers={"User-Agent": USER_AGENT},
                    timeout=30.0,
                    follow_redirects=True,
                )
                last_http_status = resp.status_code
                if resp.status_code == 429:
                    errors.append(f"HTTP 429 rate limit on arXiv batch '{label}'")
                    continue
                if resp.status_code >= 400:
                    errors.append(f"HTTP {resp.status_code} on arXiv batch '{label}'")
                    continue

                root = ET.fromstring(resp.content)
                entries = root.findall("atom:entry", ATOM_NS)
                total_fetched += len(entries)

                for entry in entries:
                    id_url = (entry.findtext("atom:id", default="", namespaces=ATOM_NS) or "").strip()
                    title = clean_title(entry.findtext("atom:title", default="", namespaces=ATOM_NS) or "")
                    summary = clean_html_text(
                        entry.findtext("atom:summary", default="", namespaces=ATOM_NS) or "",
                        max_len=1400,
                    )
                    pub_str = (entry.findtext("atom:published", default="", namespaces=ATOM_NS) or "").strip()
                    dt = parse_datetime_utc(pub_str)
                    if not id_url or not title or dt is None:
                        continue
                    if dt < window_start or dt > window_end:
                        continue

                    arxiv_id = extract_arxiv_id(id_url)
                    canonical = f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else canonicalize_url(id_url)
                    dedup_key = arxiv_id or canonical
                    if dedup_key in seen_arxiv:
                        continue
                    seen_arxiv.add(dedup_key)
                    dates.append(dt)

                    authors = [
                        clean_title(a.findtext("atom:name", default="", namespaces=ATOM_NS) or "")
                        for a in entry.findall("atom:author", ATOM_NS)
                    ]
                    authors = [a for a in authors if a]
                    author_str = ", ".join(authors[:5]) + (" et al." if len(authors) > 5 else "")
                    categories = [
                        c.attrib.get("term", "")
                        for c in entry.findall("atom:category", ATOM_NS)
                        if c.attrib.get("term")
                    ]

                    items.append(
                        {
                            "source_id": source.id,
                            "source_name": "arXiv",
                            "source_domain": "arxiv.org",
                            "canonical_url": canonical,
                            "url": canonical,
                            "title": title,
                            "raw_summary": summary,
                            "author": author_str,
                            "published_at": to_iso_utc(dt),
                            "published_source": "arxiv_api",
                            "fetched_at": now_iso,
                            "region": "Global",
                            "language": "en",
                            "section_hint": "Research",
                            "content_hash": compute_content_hash(title, canonical),
                            "arxiv_id": arxiv_id,
                            "extra": {
                                "categories": categories[:6],
                                "batch": label,
                                "author_count": len(authors),
                            },
                        }
                    )
            except Exception as exc:
                errors.append(f"{type(exc).__name__} on '{label}': {str(exc)[:120]}")

    oldest_dt = min(dates) if dates else None
    newest_dt = max(dates) if dates else None

    if not items and errors:
        return FetchResult(
            source_id=source.id,
            status="failed",
            http_status=last_http_status,
            duration_ms=int((time.monotonic() - t0) * 1000),
            error_message="; ".join(errors[:4]),
            gap_note="arXiv API returned errors; existing DB papers retained.",
        )

    status = "partial" if errors else "ok"
    gap_note = (
        f"Sampled top 40 recent matching papers per batch across window. {'; '.join(errors)}"
        if errors
        else "Curated sample of cs.AI/cs.LG/cs.CL/cs.CV papers submitted within the window (not exhaustive arXiv dump)."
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
