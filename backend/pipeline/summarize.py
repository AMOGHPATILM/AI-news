"""Grounded 2-3 sentence summarizer (extractive default + optional .env LLM providers)."""

from __future__ import annotations

import re
from typing import Any

import httpx

from backend.config import get_settings

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
WHITESPACE_RE = re.compile(r"\s+")
BARE_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
LEADING_PUNCT_RE = re.compile(r"^[\s,.;:\-–—/|]+")
GIFT_ARTICLE_URL_RE = re.compile(r"^gift article:\s*https?://\S+\s*[.!?]?\s*$", re.IGNORECASE)
IMAGE_CAPTION_RE = re.compile(
    r"(?:logo on a .+ background|abstract 3d digital art|hero image|illustration showing|photo credit)",
    re.IGNORECASE,
)


def _ensure_period(text: str) -> str:
    t = text.strip()
    if not t:
        return ""
    if t[-1] not in ".!?…\"'”’":
        t += "."
    return t


def _is_synthetic_stub(raw: str) -> bool:
    low = raw.lower()
    if raw.startswith(("Discussion on Hacker News", "International report indexed by GDELT")):
        return True
    if raw.startswith("Reported by ") and "indexed via Google News" in raw:
        return True
    if GIFT_ARTICLE_URL_RE.match(raw):
        return True
    if low.startswith(("http://", "https://")) and " " not in raw:
        return True
    return False


def extractive_summary(articles: list[dict[str, Any]], primary: dict[str, Any]) -> str:
    """Build a crisp, factual 2-3 sentence summary in original wording strictly from real snippets."""
    candidates: list[str] = []
    # Prioritize non-stub article summaries from highest-quality sources.
    for a in articles:
        raw = WHITESPACE_RE.sub(" ", (a.get("raw_summary") or "").strip())
        if not raw:
            continue
        if _is_synthetic_stub(raw):
            continue
        raw = LEADING_PUNCT_RE.sub("", WHITESPACE_RE.sub(" ", BARE_URL_RE.sub("", raw))).strip(" .:-")
        if not raw or len(raw) < 25:
            continue
        candidates.append(raw)

    for best in candidates:
        parts = [
            p.strip()
            for p in SENTENCE_SPLIT_RE.split(best)
            if len(p.strip()) >= 32
            and not IMAGE_CAPTION_RE.search(p)
            and not p.strip().lower().startswith(("see also", "related:", "update:", "edit:"))
        ]
        selected: list[str] = []
        total_chars = 0
        for p in parts:
            if len(selected) >= 3 or (len(selected) >= 2 and total_chars > 320):
                break
            selected.append(_ensure_period(p))
            total_chars += len(p)
        if len(selected) >= 2:
            return " ".join(selected)
        if len(selected) == 1:
            # Add factual provenance sentence when feed only gave one short sentence.
            extra_note = _provenance_sentence(articles, primary)
            return f"{selected[0]} {extra_note}".strip()

    # Fallback for metadata-only entries (GDELT/HN/GNews link stubs): stay 100% factual, zero fabrication.
    raw_primary = WHITESPACE_RE.sub(" ", (primary.get("raw_summary") or "").strip())
    if (
        raw_primary
        and not _is_synthetic_stub(raw_primary)
        and not IMAGE_CAPTION_RE.search(raw_primary)
    ):
        cleaned = LEADING_PUNCT_RE.sub("", WHITESPACE_RE.sub(" ", BARE_URL_RE.sub("", raw_primary))).strip(" .:-")
        if cleaned and cleaned.lower() != "gift article":
            return f"{_ensure_period(cleaned)} {_provenance_sentence(articles, primary)}".strip()
    return _provenance_sentence(articles, primary)


def _provenance_sentence(articles: list[dict[str, Any]], primary: dict[str, Any]) -> str:
    sources = []
    seen = set()
    for a in articles:
        name = a.get("source_name") or a.get("source_domain") or ""
        if name and name not in seen:
            seen.add(name)
            sources.append(name)
    date_part = (primary.get("published_at") or "")[:10]
    if len(sources) > 1:
        listed = ", ".join(sources[:3]) + (f", and {len(sources) - 3} more" if len(sources) > 3 else "")
        return f"Covered by {len(sources)} sources ({listed}) starting {date_part}."
    src_name = sources[0] if sources else (primary.get("source_domain") or "the source")
    hn_pts = max(int(a.get("hn_points") or 0) for a in articles)
    if hn_pts > 0:
        return f"Originally published on {src_name} ({date_part}) and drew {hn_pts} points on Hacker News."
    return f"Published by {src_name} on {date_part}."


async def _llm_summarize(
    provider: str,
    api_key: str,
    model: str,
    articles: list[dict[str, Any]],
    primary: dict[str, Any],
) -> str | None:
    """Optional LLM rewrite strictly grounded in retrieved snippets."""
    evidence_lines = []
    for idx, a in enumerate(articles[:5], start=1):
        evidence_lines.append(
            f"[{idx}] {a.get('source_name', a.get('source_domain'))} ({(a.get('published_at') or '')[:10]}): "
            f"{a.get('title', '')}\nSnippet: {(a.get('raw_summary') or '')[:400]}"
        )
    prompt = (
        "You are an editor for The AI Times. Write a factual, neutral 2-3 sentence summary "
        "in original wording based ONLY on the source titles and snippets below. "
        "Do NOT invent any facts, numbers, quotes, dates, or URLs. "
        "Return only the summary paragraph.\n\n"
        + "\n\n".join(evidence_lines)
    )

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            if provider == "gemini":
                mdl = model or "gemini-2.0-flash"
                resp = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent",
                    params={"key": api_key},
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    txt = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    return txt if len(txt) >= 40 else None
            elif provider == "openai":
                mdl = model or "gpt-4o-mini"
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": mdl,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.2,
                        "max_tokens": 180,
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    txt = data["choices"][0]["message"]["content"].strip()
                    return txt if len(txt) >= 40 else None
            elif provider == "anthropic":
                mdl = model or "claude-3-5-haiku-latest"
                resp = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                    },
                    json={
                        "model": mdl,
                        "max_tokens": 200,
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    txt = data["content"][0]["text"].strip()
                    return txt if len(txt) >= 40 else None
    except Exception:
        return None
    return None


async def summarize_cluster(
    articles: list[dict[str, Any]],
    primary: dict[str, Any],
    allow_llm: bool = True,
) -> tuple[str, str]:
    """Return (summary_text, method) where method is 'llm:<provider>' or 'extractive'."""
    settings = get_settings()
    provider = settings.summary_provider
    if allow_llm and provider in ("gemini", "openai", "anthropic"):
        key_map = {
            "gemini": settings.gemini_api_key,
            "openai": settings.openai_api_key,
            "anthropic": settings.anthropic_api_key,
        }
        api_key = key_map.get(provider, "")
        if api_key:
            llm_text = await _llm_summarize(provider, api_key, settings.summary_model, articles, primary)
            if llm_text:
                return llm_text, f"llm:{provider}"
    return extractive_summary(articles, primary), "extractive"
