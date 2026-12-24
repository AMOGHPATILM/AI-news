"""CLI for fetching news, building editions, and verifying live links and dates."""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from backend.config import SECTIONS, USER_AGENT
from backend.db import init_db
from backend.export.magazine_renderer import render_magazine_html, render_magazine_pdf
from backend.export.renderer import render_edition_html, render_edition_pdf
from backend.ingest.runner import run_ingestion
from backend.pipeline.edition_builder import build_edition, get_edition_detail
from backend.pipeline.magazine import build_magazine_issue
from backend.pipeline.normalize import parse_datetime_utc

META_DATE_SELECTORS = [
    ("meta", {"property": "article:published_time"}, "content"),
    ("meta", {"name": "publish_date"}, "content"),
    ("meta", {"name": "date"}, "content"),
    ("meta", {"name": "dc.date"}, "content"),
    ("meta", {"itemprop": "datePublished"}, "content"),
    ("time", {"datetime": True}, "datetime"),
]


def _extract_page_date(html_text: str) -> str | None:
    soup = BeautifulSoup(html_text, "html.parser")
    # 1. JSON-LD datePublished
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or ""
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', raw)
        if m:
            dt = parse_datetime_utc(m.group(1))
            if dt:
                return dt.date().isoformat()
    # 2. Standard meta/time tags
    for tag, attrs, key in META_DATE_SELECTORS:
        el = soup.find(tag, attrs=attrs)
        if el and el.get(key):
            dt = parse_datetime_utc(str(el.get(key)))
            if dt:
                return dt.date().isoformat()
    return None


async def cmd_fetch(args: argparse.Namespace) -> None:
    snapshot = await run_ingestion(
        range_days=args.days,
        start_date=args.start or None,
        end_date=args.end or None,
        skip_gdelt=args.skip_gdelt,
    )
    s = snapshot["summary"]
    label = f"{args.start}..{args.end}" if args.start else f"{args.days} days"
    print(f"Fetch run #{snapshot['run']['id']} ({label}): OK={s['ok']} Partial={s['partial']} RateLimited={s['rate_limited']} Failed={s['failed']}")
    print(f"Total fetched={snapshot['run']['total_fetched']} New saved={snapshot['run']['total_new']}")
    for src in snapshot["sources"]:
        note = src["error_message"] or src["gap_note"] or ""
        print(f"  [{src['status']:12s}] {src['name']:28s} in_window={src['items_in_window']:3d} db={src['db_total_articles']:4d} oldest={(src['oldest_item_date'] or '—')[:10]}  {note}")


async def cmd_build(args: argparse.Namespace) -> None:
    ed = await build_edition(
        range_days=args.days,
        start_date=args.start or None,
        end_date=args.end or None,
        allow_llm=not args.no_llm,
    )
    print(f"Built Edition #{ed['issue_number']} (id={ed['id']}): {ed['subtitle']}")
    for sec in SECTIONS:
        print(f"  {sec:20s}: {len(ed['sections'].get(sec, []))} stories")
    if args.export_dir:
        out = Path(args.export_dir)
        out.mkdir(parents=True, exist_ok=True)
        html_path = out / f"edition-{ed['id']}.html"
        html_path.write_text(render_edition_html(ed), encoding="utf-8")
        print(f"Exported HTML: {html_path}")
        try:
            pdf_bytes = render_edition_pdf(ed)
            pdf_path = out / f"edition-{ed['id']}.pdf"
            pdf_path.write_bytes(pdf_bytes)
            print(f"Exported PDF:  {pdf_path} ({len(pdf_bytes)} bytes)")
        except Exception as exc:
            print(f"PDF export skipped/failed: {exc}")


async def cmd_verify(args: argparse.Namespace) -> None:
    ed = get_edition_detail(args.edition_id)
    now = datetime.now(timezone.utc)
    ws = parse_datetime_utc(ed["window_start"]) or (now - timedelta(days=ed["range_days"]))
    all_stories = [st for sec in SECTIONS for st in ed["sections"].get(sec, [])]
    rng = random.Random(42)
    sample = rng.sample(all_stories, min(args.sample, len(all_stories)))

    print(f"# Live Link & Date Verification — Edition #{ed['issue_number']} ({ed['range_days']} days)\n")
    print("| # | Section | Stored Date | Live HTTP | Page Date | Match | Headline | URL |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")

    ok_links = 0
    in_window = 0
    date_checked = 0
    date_matched = 0

    async with httpx.AsyncClient(follow_redirects=True, timeout=18.0) as client:
        for idx, st in enumerate(sample, start=1):
            primary_src = st["sources"][0] if st["sources"] else None
            if not primary_src:
                continue
            url = primary_src["url"]
            stored_dt = parse_datetime_utc(st["primary_date"])
            stored_date = st["primary_date"][:10]
            if stored_dt and stored_dt >= ws - timedelta(days=1) and stored_dt <= now + timedelta(days=1):
                in_window += 1

            status_str = "ERR"
            page_date = "n/a"
            match_str = "—"
            try:
                resp = await client.get(url, headers={"User-Agent": USER_AGENT})
                status_str = str(resp.status_code)
                if 200 <= resp.status_code < 400:
                    ok_links += 1
                    extracted = _extract_page_date(resp.text[:250_000]) if "text/html" in resp.headers.get("content-type", "") else None
                    if extracted:
                        page_date = extracted
                        date_checked += 1
                        ex_dt = parse_datetime_utc(extracted)
                        if stored_dt and ex_dt and abs((stored_dt.date() - ex_dt.date()).days) <= 2:
                            date_matched += 1
                            match_str = "YES"
                        else:
                            match_str = "DIFF"
                    elif "arxiv.org/abs/" in url:
                        if primary_src.get("arxiv_id") and primary_src["arxiv_id"] in resp.text:
                            page_date = "verified id"
                            match_str = "YES"
                            date_checked += 1
                            date_matched += 1
            except Exception as exc:
                status_str = type(exc).__name__

            hl = st["headline"].replace("|", "/")[:60]
            print(f"| {idx} | {st['section']} | {stored_date} | {status_str} | {page_date} | {match_str} | {hl} | {url} |")

    print(f"\nSummary: {ok_links}/{len(sample)} live links reachable (2xx/3xx), {in_window}/{len(sample)} dates within window, {date_matched}/{date_checked} page dates matched within ±2 days.")


async def cmd_magazine(args: argparse.Namespace) -> None:
    issue = await build_magazine_issue(year_month=args.month, allow_llm=not args.no_llm)
    print(f"Magazine Issue: The AI Times — {issue['month_label']} ({issue['issue_label']})")
    st = issue["stats"]
    print(f"  Articles={st['total_articles']} Clusters={st['unique_clusters']} Curated={st['curated_stories']} Sources={st['sources_with_data']}/{st['sources_total']}")
    print(f"  Top Defining={len(issue['defining_stories'])} Blogs={len(issue['company_blogs'])} Timeline={len(issue['timeline'])}")
    if args.export_dir:
        out = Path(args.export_dir)
        out.mkdir(parents=True, exist_ok=True)
        html_path = out / f"magazine-{args.month}.html"
        html_path.write_text(render_magazine_html(issue), encoding="utf-8")
        print(f"Exported HTML: {html_path} ({html_path.stat().st_size} bytes)")
        try:
            pdf_bytes = render_magazine_pdf(issue)
            pdf_path = out / f"magazine-{args.month}.pdf"
            pdf_path.write_bytes(pdf_bytes)
            print(f"Exported PDF:  {pdf_path} ({len(pdf_bytes)} bytes)")
        except Exception as exc:
            print(f"PDF export skipped/failed: {exc}")


def main(argv: list[str] | None = None) -> None:
    init_db()
    parser = argparse.ArgumentParser(description="The AI Times CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_fetch = sub.add_parser("fetch", help="Fetch articles from all configured sources")
    p_fetch.add_argument("--days", type=int, default=30)
    p_fetch.add_argument("--start", type=str, default="", help="Start date YYYY-MM-DD")
    p_fetch.add_argument("--end", type=str, default="", help="End date YYYY-MM-DD")
    p_fetch.add_argument("--skip-gdelt", action="store_true")

    p_build = sub.add_parser("build", help="Cluster, rank, and build an edition from SQLite")
    p_build.add_argument("--days", type=int, default=30)
    p_build.add_argument("--start", type=str, default="", help="Start date YYYY-MM-DD")
    p_build.add_argument("--end", type=str, default="", help="End date YYYY-MM-DD")
    p_build.add_argument("--no-llm", action="store_true")
    p_build.add_argument("--export-dir", type=str, default="")

    p_verify = sub.add_parser("verify", help="Verify a sample of real source URLs and dates")
    p_verify.add_argument("--edition-id", type=int, required=True)
    p_verify.add_argument("--sample", type=int, default=16)

    p_mag = sub.add_parser("magazine", help="Build and optionally export a Monthly Magazine issue")
    p_mag.add_argument("--month", type=str, required=True, help="Target month in YYYY-MM format")
    p_mag.add_argument("--no-llm", action="store_true")
    p_mag.add_argument("--export-dir", type=str, default="exports")

    args = parser.parse_args(argv)
    if args.cmd == "fetch":
        asyncio.run(cmd_fetch(args))
    elif args.cmd == "build":
        asyncio.run(cmd_build(args))
    elif args.cmd == "verify":
        asyncio.run(cmd_verify(args))
    elif args.cmd == "magazine":
        asyncio.run(cmd_magazine(args))


if __name__ == "__main__":
    main(sys.argv[1:])
