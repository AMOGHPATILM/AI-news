"""On-demand safe in-app Reader View extractor v2 with SSRF protection & TTL caching."""

from __future__ import annotations

import asyncio
import html
import ipaddress
import json
import logging
import math
import os
import re
import socket
import sqlite3
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura
from bs4 import BeautifulSoup

from backend.config import SOURCE_BY_ID, USER_AGENT
from backend.db import connect, utc_now_iso

logger = logging.getLogger(__name__)

MAX_HTML_BYTES = 3_000_000
MAX_REDIRECT_HOPS = 5
READER_CACHE_VERSION = 2
CACHE_TTL_SECONDS: dict[str, int] = {
    "ok": 14 * 86400,
    "partial": 6 * 3600,
    "blocked": 6 * 3600,
    "error": 1 * 3600,
}

WHITESPACE_RE = re.compile(r"\s+")
SENTENCE_SPLIT_RE = re.compile(
    r"(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bU\.S\.)(?<!\bU\.K\.)(?<!\be\.g\.)(?<!\bi\.e\.)"
    r"(?:(?<=[.!?])|(?<=[.!?][\"'\u201d\u2019]))\s+(?=[\"'(\u201c\u2018A-Z0-9])"
)
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
ALNUM_RE = re.compile(r"[a-z0-9]", re.IGNORECASE)
HN_SYNTHETIC_STUB_RE = re.compile(r"^Discussion on Hacker News \(\d+ points")

BOILERPLATE_SHORT_RE = re.compile(
    r"^(?:accept(?: all)? cookies|manage cookies|cookie policy|privacy policy|"
    r"terms of (?:use|service)|all rights reserved\.?|sign up for our newsletter|"
    r"subscribe now|skip to (?:main )?content|share this article|follow us on)\b",
    re.IGNORECASE,
)

# Shared company display name map for official lab & engineering blogs.
COMPANY_NAME_MAP: dict[str, str] = {
    "openai_news": "OpenAI",
    "anthropic_news_mirror": "Anthropic",
    "google_deepmind": "Google DeepMind",
    "google_ai_blog": "Google AI",
    "google_research": "Google Research",
    "huggingface_blog": "Hugging Face",
    "microsoft_research": "Microsoft",
    "nvidia_blog": "NVIDIA",
    "nvidia_dev_blog": "NVIDIA",
    "aws_ml_blog": "AWS",
    "mistral_news_mirror": "Mistral AI",
    "xai_news_mirror": "xAI",
    "cloudflare_blog": "Cloudflare",
    "github_blog": "GitHub",
    "engineering_meta": "Meta",
    "netflix_techblog": "Netflix",
    "stripe_blog": "Stripe",
    "vercel_blog": "Vercel",
}


def _get_reader_user_agent() -> str:
    env_ua = os.getenv("POLITE_HTTP_USER_AGENT", "").strip()
    if env_ua:
        return env_ua
    return "TheAITimesReader/2.0 (+https://github.com/AMOGHPATILM/AI-news)"


def _clean_text(s: str) -> str:
    if not s:
        return ""
    s = html.unescape(s)
    if "<" in s and ">" in s:
        s = BeautifulSoup(s, "html.parser").get_text(" ", strip=True)
    return WHITESPACE_RE.sub(" ", s).strip()


def _is_pdf_url(url: str) -> bool:
    try:
        return urlparse((url or "").strip()).path.lower().endswith(".pdf")
    except ValueError:
        return False


def _is_bare_url_or_synthetic_stub(text: str) -> bool:
    """Return True if text is blank, a bare/Gift-Article URL, or a synthetic aggregator stub."""
    if not text:
        return True
    cleaned = WHITESPACE_RE.sub(" ", text).strip()
    if not cleaned:
        return True
    low = cleaned.lower()
    if HN_SYNTHETIC_STUB_RE.match(cleaned):
        return True
    if cleaned.startswith("International report indexed by GDELT"):
        return True
    if cleaned.startswith("Reported by ") and "indexed via Google News" in cleaned:
        return True
    if low.startswith(("http://", "https://")) and " " not in cleaned:
        return True
    if re.fullmatch(r"(?:gift article:\s*)?https?://\S+", cleaned, flags=re.IGNORECASE):
        return True
    without_urls = URL_RE.sub("", cleaned).strip(" :-.,;()[]{}")
    if not without_urls:
        return True
    return False


def _is_stub_or_url_summary(text: str) -> bool:
    """Return True if summary text is blank, a bare URL, a synthetic aggregator stub, or too short."""
    if _is_bare_url_or_synthetic_stub(text):
        return True
    cleaned = WHITESPACE_RE.sub(" ", text).strip()
    without_urls = URL_RE.sub("", cleaned).strip(" :-.,;()[]{}")
    if len(ALNUM_RE.findall(without_urls)) < 12:
        return True
    return False


def _split_long_paragraph(text: str, max_chars: int = 550) -> list[str]:
    """Split long multi-sentence paragraphs into readable chunks without losing words."""
    if not text:
        return []
    raw_paras = [WHITESPACE_RE.sub(" ", p).strip() for p in re.split(r"\n{2,}", text)]
    out: list[str] = []
    for para in raw_paras:
        if not para:
            continue
        if len(para) <= max_chars:
            out.append(para)
            continue
        sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(para) if s.strip()]
        if len(sentences) <= 1:
            out.append(para)
            continue
        buf = ""
        for sent in sentences:
            if not buf:
                buf = sent
            elif len(buf) + 1 + len(sent) <= max_chars:
                buf = f"{buf} {sent}"
            else:
                out.append(buf)
                buf = sent
        if buf:
            out.append(buf)
    return out


def _walk_trafilatura_element(el: ET.Element, blocks: list[dict[str, str]]) -> None:
    """Walk XML tree without duplicating text inside nested <quote>/<item>/<p> elements."""
    tag = el.tag.lower().split("}")[-1]
    if tag in ("head", "h1", "h2", "h3", "h4"):
        txt = _clean_text("".join(el.itertext()))
        if txt and len(txt) >= 2:
            blocks.append({"type": "h2", "text": txt})
        return
    if tag == "quote":
        txt = _clean_text("".join(el.itertext()))
        if txt and len(txt) >= 15:
            for chunk in _split_long_paragraph(txt):
                blocks.append({"type": "quote", "text": chunk})
        return
    if tag == "item":
        txt = _clean_text("".join(el.itertext()))
        if txt and len(txt) >= 8:
            blocks.append({"type": "li", "text": txt})
        return
    if tag == "p":
        txt = _clean_text("".join(el.itertext()))
        if txt and len(txt) >= 15:
            for chunk in _split_long_paragraph(txt):
                blocks.append({"type": "p", "text": chunk})
        return
    for child in list(el):
        _walk_trafilatura_element(child, blocks)


def _parse_trafilatura_xml(xml_str: str) -> list[dict[str, str]]:
    """Convert trafilatura XML output into safe, XSS-free structured content blocks."""
    if not xml_str:
        return []
    blocks: list[dict[str, str]] = []
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError:
        for para in xml_str.splitlines():
            p = _clean_text(para)
            if len(p) >= 20:
                for chunk in _split_long_paragraph(p):
                    blocks.append({"type": "p", "text": chunk})
        return blocks

    main = root.find(".//main")
    target = main if main is not None else root
    _walk_trafilatura_element(target, blocks)

    # Deduplicate adjacent identical blocks.
    deduped: list[dict[str, str]] = []
    for b in blocks:
        if deduped and deduped[-1]["text"] == b["text"]:
            continue
        deduped.append(b)
    return deduped


def _extract_bs4_fallback(html_text: str) -> list[dict[str, str]]:
    """Honest BeautifulSoup <article>/<main> fallback when trafilatura yields too little text."""
    if not html_text:
        return []
    soup = BeautifulSoup(html_text, "html.parser")
    for tag in soup.find_all(["script", "style", "noscript", "svg", "nav", "footer", "aside", "form", "button", "iframe"]):
        tag.decompose()

    articles = soup.find_all("article")
    best_article = max(articles, key=lambda el: len(el.get_text(" ", strip=True))) if articles else None
    if best_article is not None and len(best_article.get_text(" ", strip=True)) >= 150:
        container = best_article
    else:
        container = soup.find("main") or best_article or soup.body or soup
        if container in (soup.body, soup):
            for tag in container.find_all("header"):
                tag.decompose()

    blocks: list[dict[str, str]] = []
    seen_texts: set[str] = set()
    skip_tags = {"blockquote", "li", "p"}
    for el in container.find_all(["h1", "h2", "h3", "h4", "p", "blockquote", "li"]):
        # Skip elements nested inside an already handled container block.
        if any(parent.name in skip_tags for parent in el.parents if parent is not container):
            continue
        txt = _clean_text(el.get_text(" ", strip=True))
        if not txt or txt in seen_texts:
            continue
        if len(txt) < 120 and BOILERPLATE_SHORT_RE.search(txt):
            continue
        tag_name = el.name.lower()
        if tag_name in ("h1", "h2", "h3", "h4"):
            if len(txt) >= 3:
                blocks.append({"type": "h2", "text": txt})
                seen_texts.add(txt)
        elif tag_name == "blockquote":
            if len(txt) >= 20:
                for chunk in _split_long_paragraph(txt):
                    blocks.append({"type": "quote", "text": chunk})
                seen_texts.add(txt)
        elif tag_name == "li":
            if len(txt) >= 12:
                blocks.append({"type": "li", "text": txt})
                seen_texts.add(txt)
        else:
            if len(txt) >= 20:
                for chunk in _split_long_paragraph(txt):
                    blocks.append({"type": "p", "text": chunk})
                seen_texts.add(txt)
    return blocks


def _word_stats(blocks: list[dict[str, str]]) -> tuple[int, int]:
    words = sum(len(b["text"].split()) for b in blocks)
    minutes = max(1, math.ceil(words / 220)) if words else 0
    return words, minutes


class _SSRFBlockedError(ValueError):
    """Raised when a URL fails scheme, host, credential, or public-IP SSRF validation."""


class _FetchPolicyError(ValueError):
    """Raised for non-SSRF URL fetch failures such as DNS resolution or redirect limits."""


def _check_ip_is_public(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if not ip_obj.is_global:
        raise _SSRFBlockedError(f"Blocked non-public IP address: {ip_obj}")


def _validate_public_http_url(url: str) -> str:
    """Validate URL uses http/https and resolves strictly to public IP addresses (SSRF guard)."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise _SSRFBlockedError("Empty URL")
    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise _SSRFBlockedError(f"Disallowed URL scheme: {scheme or 'none'}")
    if parsed.username or parsed.password or "@" in parsed.netloc:
        raise _SSRFBlockedError("Embedded URL credentials are not allowed")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise _SSRFBlockedError("Missing URL hostname")
    if host in ("localhost", "ip6-localhost", "ip6-loopback") or host.endswith((".localhost", ".local")):
        raise _SSRFBlockedError(f"Blocked internal hostname: {host}")

    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        _check_ip_is_public(ip_literal)
        return cleaned

    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise _FetchPolicyError(f"DNS resolution failed for {host}: {exc}") from exc

    if not infos:
        raise _FetchPolicyError(f"No IP addresses resolved for {host}")

    for info in infos:
        addr_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(addr_str.split("%", 1)[0])
        except ValueError as exc:
            raise _FetchPolicyError(f"Invalid resolved IP for {host}: {addr_str}") from exc
        _check_ip_is_public(ip_obj)

    return cleaned


async def _fetch_url_safely(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    max_hops: int = MAX_REDIRECT_HOPS,
    max_bytes: int = MAX_HTML_BYTES,
) -> httpx.Response:
    """Fetch an HTTP/HTTPS URL following redirects manually with SSRF checks and streaming byte cap."""
    current_url = url
    for _ in range(max_hops + 1):
        safe_url = await asyncio.to_thread(_validate_public_http_url, current_url)
        async with client.stream("GET", safe_url, headers=headers, follow_redirects=False) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = (resp.headers.get("location") or "").strip()
                if not loc:
                    return httpx.Response(
                        status_code=resp.status_code,
                        headers=dict(resp.headers),
                        content=b"",
                        request=resp.request,
                    )
                next_url = urljoin(str(resp.url), loc)
                logger.debug("Reader following redirect %s -> %s (status %s)", safe_url, next_url, resp.status_code)
                current_url = next_url
                continue

            content_type = resp.headers.get("content-type", "").lower()
            skip_body = (
                resp.status_code >= 400
                or "pdf" in content_type
                or (content_type and "text/" not in content_type and "xml" not in content_type)
            )
            buf = bytearray()
            if not skip_body:
                async for chunk in resp.aiter_bytes():
                    remaining = max_bytes - len(buf)
                    if remaining <= 0:
                        break
                    buf.extend(chunk[:remaining])
                    if len(buf) >= max_bytes:
                        break

            clean_headers = [
                (k, v)
                for k, v in resp.headers.multi_items()
                if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")
            ]
            return httpx.Response(
                status_code=resp.status_code,
                headers=clean_headers,
                content=bytes(buf),
                request=resp.request,
            )
    raise _FetchPolicyError(f"Exceeded maximum redirect limit ({max_hops})")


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
    except Exception as exc:
        logger.warning("Failed to fetch HN comments for item %s: %s", hn_object_id, exc)
        return []


def _parse_iso_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _is_cache_row_valid(cached: sqlite3.Row | dict[str, Any]) -> bool:
    """Validate cache schema version, TTL by status, and absence of legacy bare-URL/stub blocks."""
    keys = set(cached.keys())
    version = int(cached["cache_version"]) if "cache_version" in keys and cached["cache_version"] is not None else 1
    if version < READER_CACHE_VERSION:
        return False

    status = str(cached["status"] or "error")
    ttl = CACHE_TTL_SECONDS.get(status, CACHE_TTL_SECONDS["error"])
    fetched_dt = _parse_iso_utc(cached["fetched_at"])
    if fetched_dt is None:
        return False
    age_seconds = (datetime.now(timezone.utc) - fetched_dt).total_seconds()
    if age_seconds >= ttl:
        return False

    try:
        blocks = json.loads(cached["blocks_json"] or "[]")
    except (TypeError, ValueError):
        return False
    if not isinstance(blocks, list):
        return False
    texts = [str(b.get("text") or "") for b in blocks if isinstance(b, dict)]
    if status == "ok" and len(texts) >= 2:
        if all(_is_bare_url_or_synthetic_stub(t) for t in texts):
            return False
    elif texts:
        if any(_is_bare_url_or_synthetic_stub(t) for t in texts):
            return False
    return True


def _write_reader_cache(
    article_id: int,
    status: str,
    http_status: int | None,
    extracted_title: str | None,
    author: str | None,
    published_at: str | None,
    blocks: list[dict[str, str]],
    comments: list[dict[str, Any]],
    words: int,
    read_minutes: int,
    message: str | None,
    fetched_at: str,
) -> None:
    with connect() as conn:
        cols = {
            r["name"]
            for r in conn.execute("PRAGMA table_info(article_reader_cache)").fetchall()
        }
        if "cache_version" in cols:
            conn.execute(
                """
                INSERT INTO article_reader_cache (
                    article_id, status, http_status, extracted_title, author, published_at,
                    blocks_json, comments_json, word_count, read_minutes, message, fetched_at, cache_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    fetched_at = excluded.fetched_at,
                    cache_version = excluded.cache_version
                """,
                (
                    article_id,
                    status,
                    http_status,
                    extracted_title,
                    author,
                    published_at,
                    json.dumps(blocks, ensure_ascii=False),
                    json.dumps(comments, ensure_ascii=False),
                    words,
                    read_minutes,
                    message,
                    fetched_at,
                    READER_CACHE_VERSION,
                ),
            )
        else:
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
                    published_at,
                    json.dumps(blocks, ensure_ascii=False),
                    json.dumps(comments, ensure_ascii=False),
                    words,
                    read_minutes,
                    message,
                    fetched_at,
                ),
            )


def _extract_html_sync(html_text: str, final_url: str) -> tuple[list[dict[str, str]], str | None, str | None, str | None]:
    """Run CPU-bound trafilatura + BeautifulSoup fallback extraction in a worker thread."""
    xml_out = trafilatura.extract(
        html_text,
        url=final_url,
        output_format="xml",
        include_comments=False,
        include_tables=False,
        favor_recall=True,
        deduplicate=True,
    )
    meta = trafilatura.extract_metadata(html_text, default_url=final_url)
    extracted_title = meta.title or None if meta else None
    author = meta.author or None if meta else None
    pub_date = meta.date or None if meta else None

    blocks = _parse_trafilatura_xml(xml_out or "")
    words, _ = _word_stats(blocks)
    if words < 60:
        bs4_blocks = _extract_bs4_fallback(html_text)
        bs4_words, _ = _word_stats(bs4_blocks)
        if bs4_words > words:
            blocks = bs4_blocks
    return blocks, extracted_title, author, pub_date


def _summary_blocks(raw_summary: str | None) -> list[dict[str, str]]:
    """Return paragraph blocks from raw_summary only if it is real prose (not a stub or bare URL)."""
    raw = (raw_summary or "").strip()
    if _is_stub_or_url_summary(raw):
        return []
    return [{"type": "p", "text": chunk} for chunk in _split_long_paragraph(raw)]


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
    fetched_at: str | None = None,
    cluster_id: int | None = None,
    alternate_sources: list[dict[str, Any]] | None = None,
    switched_from: dict[str, Any] | None = None,
) -> dict[str, Any]:
    words, read_minutes = _word_stats(blocks)
    arxiv_id = article.get("arxiv_id")
    extra_links: dict[str, str] = {}
    if arxiv_id:
        extra_links["arxiv_html"] = f"https://arxiv.org/html/{arxiv_id}"
        extra_links["arxiv_pdf"] = f"https://arxiv.org/pdf/{arxiv_id}"
    if article.get("hn_object_id"):
        extra_links["hn_discussion"] = f"https://news.ycombinator.com/item?id={article['hn_object_id']}"

    src_cfg = SOURCE_BY_ID.get(article["source_id"])
    is_official = bool(src_cfg and src_cfg.category in ("official_lab", "engineering_blog"))
    company = COMPANY_NAME_MAP.get(article["source_id"]) if is_official else None

    return {
        "article_id": article["id"],
        "cluster_id": cluster_id,
        "source_id": article["source_id"],
        "source_name": article["source_name"],
        "source_domain": article["source_domain"],
        "company": company,
        "is_official_blog": is_official,
        "url": article["url"],
        "canonical_url": article.get("canonical_url") or article["url"],
        "title": extracted_title or article["title"],
        "author": author or article.get("author") or None,
        "published_at": published_at or article.get("published_at") or None,
        "region": article.get("region") or "Global",
        "status": status,  # ok | partial | blocked | error
        "http_status": http_status,
        "blocks": blocks,
        "comments": comments,
        "word_count": words,
        "read_minutes": read_minutes,
        "message": message,
        "cached": cached,
        "fetched_at": fetched_at or utc_now_iso(),
        "switched_from": switched_from,
        "extra_links": extra_links,
        "alternate_sources": alternate_sources or [],
    }


async def get_article_reader(
    article_id: int,
    refresh: bool = False,
    cluster_id: int | None = None,
) -> dict[str, Any]:
    resolved_cluster_id = cluster_id
    with connect() as conn:
        row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
        if row is None:
            raise KeyError(f"Article {article_id} not found")
        article = dict(row)

        if resolved_cluster_id is None:
            c_row = conn.execute(
                """
                SELECT cluster_id FROM story_cluster_articles
                WHERE article_id = ?
                ORDER BY is_primary DESC, cluster_id DESC
                LIMIT 1
                """,
                (article_id,),
            ).fetchone()
            if c_row is not None:
                resolved_cluster_id = int(c_row["cluster_id"])

        alt_rows = []
        if resolved_cluster_id is not None:
            alt_rows = conn.execute(
                """
                SELECT a.id AS article_id, a.id AS id, a.source_id, a.source_name,
                       a.source_domain, a.url, a.title, a.published_at,
                       a.hn_object_id, a.arxiv_id, sca.is_primary,
                       rc.status AS reader_status
                FROM story_cluster_articles sca
                JOIN articles a ON a.id = sca.article_id
                LEFT JOIN article_reader_cache rc
                    ON rc.article_id = a.id AND rc.cache_version >= ?
                WHERE sca.cluster_id = ?
                ORDER BY sca.is_primary DESC, a.published_at ASC
                """,
                (READER_CACHE_VERSION, resolved_cluster_id),
            ).fetchall()
        alternate_sources = [
            {**dict(r), "is_primary": bool(r["is_primary"])}
            for r in alt_rows
        ]

        if not refresh:
            cached = conn.execute(
                "SELECT * FROM article_reader_cache WHERE article_id = ?", (article_id,)
            ).fetchone()
            if cached is not None and _is_cache_row_valid(cached):
                logger.debug("Reader cache hit for article %s (status=%s)", article_id, cached["status"])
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
                    fetched_at=cached["fetched_at"],
                    cluster_id=resolved_cluster_id,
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
    has_other_alts = any(a["article_id"] != article_id for a in alternate_sources)

    async with httpx.AsyncClient(follow_redirects=False, timeout=20.0) as client:
        # Always pull HN discussion comments when an HN object ID is attached.
        if hn_id:
            comments = await _fetch_hn_comments(client, str(hn_id), limit=12)

        # Case 1: arXiv preprint — show clean structured abstract & direct HTML/PDF links.
        if arxiv_id or article["source_id"] == "arxiv_api":
            blocks = [{"type": "h2", "text": "Abstract"}]
            abs_blocks = _summary_blocks(article.get("raw_summary"))
            blocks.extend(abs_blocks)
            status = "ok"
            message = "Showing the full arXiv abstract and metadata. Use the HTML or PDF buttons below to open the complete paper."

        # Case 2: Self-post on Hacker News (Ask HN / Show HN text post).
        elif "news.ycombinator.com/item?id=" in url:
            blocks = _summary_blocks(article.get("raw_summary"))
            status = "ok" if (blocks or comments) else "partial"
            message = "Loaded Hacker News post and top community comments directly inside The AI Times."

        # Case 3: Google News RSS redirect wrapper — never emit the synthetic stub as body text.
        elif "news.google.com/rss/articles/" in url.lower():
            blocks = _summary_blocks(article.get("raw_summary"))
            status = "partial"
            alt_hint = " Choose a direct alternate source tab above to read full text in-app, or" if has_other_alts else ""
            message = (
                "This link is a Google News RSS redirect wrapper, which does not expose the publisher's article text directly."
                f"{alt_hint} click 'Open original site' to read it on the publisher's page."
            )

        # Case 4: PDF link (including .pdf?query=...) — cannot render prose cleanly as paragraphs.
        elif _is_pdf_url(url):
            blocks = _summary_blocks(article.get("raw_summary"))
            status = "partial"
            message = "This source links to a PDF document rather than an HTML article. Open the original link below to view the full PDF."

        # Case 5: Normal web article — SSRF-checked fetch + trafilatura + honest BS4 fallback.
        else:
            try:
                resp = await _fetch_url_safely(
                    client,
                    url,
                    headers={
                        "User-Agent": _get_reader_user_agent(),
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    },
                )
                http_status = resp.status_code
                content_type = resp.headers.get("content-type", "").lower()
                if http_status in (401, 402, 403, 405, 429):
                    status = "blocked"
                    blocks = _summary_blocks(article.get("raw_summary"))
                    alt_hint = " Try another source tab above for full coverage, or open the original page." if has_other_alts else " Open the original page directly in your browser."
                    if blocks:
                        message = (
                            f"Publisher returned HTTP {http_status} (paywall or automated-reader protection). "
                            f"We do not bypass paywalls or bot checks — showing the saved excerpt instead.{alt_hint}"
                        )
                    else:
                        message = (
                            f"Publisher returned HTTP {http_status} (paywall or automated-reader protection) "
                            f"and no readable excerpt was supplied by the feed.{alt_hint}"
                        )
                elif http_status >= 400:
                    status = "error"
                    blocks = _summary_blocks(article.get("raw_summary"))
                    message = (
                        f"Could not load article page (HTTP {http_status}). "
                        + ("Showing saved excerpt instead." if blocks else "No readable excerpt was stored for this link.")
                    )
                elif "pdf" in content_type:
                    status = "partial"
                    blocks = _summary_blocks(article.get("raw_summary"))
                    message = "This URL returned a PDF document. Open the original link below to read the full PDF."
                elif "text/html" not in content_type and "xml" not in content_type:
                    status = "partial"
                    blocks = _summary_blocks(article.get("raw_summary"))
                    message = f"Non-HTML response ({content_type or 'unknown'}). Open original link to view."
                else:
                    html_bytes = resp.content[:MAX_HTML_BYTES]
                    html_text = html_bytes.decode(resp.encoding or "utf-8", errors="replace")
                    blocks, extracted_title, author, pub_date = await asyncio.to_thread(
                        _extract_html_sync, html_text, str(resp.url)
                    )
                    words, _ = _word_stats(blocks)
                    if words >= 60:
                        status = "ok"
                        message = None
                    else:
                        status = "partial"
                        sum_blocks = _summary_blocks(article.get("raw_summary"))
                        for sb in reversed(sum_blocks):
                            if not any(b["text"][:40] in sb["text"] for b in blocks):
                                blocks.insert(0, sb)
                        if blocks:
                            message = (
                                "Only a short excerpt could be extracted (the site may use client-side JS or a soft paywall). "
                                "Showing available text below."
                            )
                        else:
                            message = (
                                "The page returned little readable article text (likely client-side JS or a soft paywall) "
                                "and no prose excerpt was stored in the feed."
                            )
            except _SSRFBlockedError as exc:
                status = "blocked"
                blocks = _summary_blocks(article.get("raw_summary"))
                logger.warning("SSRF/URL validation blocked reader fetch for article %s (%s): %s", article_id, url, exc)
                message = f"Refused to fetch URL for safety ({exc})."
            except ValueError as exc:
                status = "error"
                blocks = _summary_blocks(article.get("raw_summary"))
                logger.warning("Reader fetch aborted for article %s (%s): %s", article_id, url, exc)
                message = (
                    f"Could not fetch original page ({exc}). "
                    + ("Showing saved excerpt instead." if blocks else "No readable excerpt was stored for this link.")
                )
            except Exception as exc:
                status = "error"
                blocks = _summary_blocks(article.get("raw_summary"))
                logger.warning("Reader fetch failed for article %s (%s): %s: %s", article_id, url, type(exc).__name__, exc)
                message = (
                    f"Could not fetch original page ({type(exc).__name__}). "
                    + ("Showing saved excerpt instead." if blocks else "No readable excerpt was stored for this link.")
                )

    words, read_minutes = _word_stats(blocks)
    fetched_at = utc_now_iso()
    _write_reader_cache(
        article_id=article_id,
        status=status,
        http_status=http_status,
        extracted_title=extracted_title,
        author=author,
        published_at=pub_date,
        blocks=blocks,
        comments=comments,
        words=words,
        read_minutes=read_minutes,
        message=message,
        fetched_at=fetched_at,
    )
    logger.info("Reader fetched article %s (%s): status=%s http=%s words=%d", article_id, article["source_id"], status, http_status, words)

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
        fetched_at=fetched_at,
        cluster_id=resolved_cluster_id,
        alternate_sources=alternate_sources,
    )
