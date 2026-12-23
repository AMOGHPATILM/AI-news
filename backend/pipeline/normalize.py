"""URL canonicalization, HTML/text cleanup, date parsing, and AI relevance filtering."""

from __future__ import annotations

import hashlib
import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup
from dateutil import parser as dateutil_parser

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "ref",
    "ref_src",
    "source",
    "src",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ocid",
    "cmpid",
    "ns_mchannel",
    "ns_source",
    "ns_campaign",
    "s",
    "rss",
}

ARXIV_ID_RE = re.compile(
    r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?",
    re.IGNORECASE,
)

AI_RELEVANCE_RE = re.compile(
    r"\b("
    r"ai|a\.i\.|artificial intelligence|machine learning|deep learning|neural net(?:work)?s?|"
    r"llm|llms|large language model|foundation model|transformer|diffusion|"
    r"gpt-?\d*|chatgpt|openai|anthropic|claude|gemini|deepmind|gemma|veo|"
    r"llama|mistral|deepseek|qwen|grok|xai|cohere|perplexity|hugging ?face|"
    r"nvidia|blackwell|rubin|cuda|tpu|asic|ai chip|data center|inference|reasoning model|"
    r"ai agent|agentic|rag|fine-?tun(?:e|ing)|multimodal|vision-language|robotics|humanoid|"
    r"ai safety|alignment|ai act|ai regulation|copyright lawsuit|model weights|open-weight|"
    r"benchmark|evals|reinforcement learning|rlhf|sora|midjourney|runway|elevenlabs|"
    r"copilot|cursor|codex|devin|notebooklm|bedrock|vertex ai|foundry|mcp"
    r")\b",
    re.IGNORECASE,
)

WHITESPACE_RE = re.compile(r"\s+")
BOILERPLATE_TAIL_RE = re.compile(
    r"(?:\s*(?:Read more|Continue reading|The post .*? appeared first on .*?\.?|\[…\]|\.\.\.\s*$))+$",
    re.IGNORECASE,
)


def extract_arxiv_id(url: str) -> str | None:
    if not url:
        return None
    m = ARXIV_ID_RE.search(url)
    return m.group(1) if m else None


def canonicalize_url(raw_url: str) -> str:
    """Normalize URLs so identical articles across RSS, HN, and GDELT deduplicate cleanly."""
    if not raw_url:
        return ""
    url = raw_url.strip()
    arxiv_id = extract_arxiv_id(url)
    if arxiv_id:
        return f"https://arxiv.org/abs/{arxiv_id}"

    parsed = urlparse(url)
    scheme = "https" if parsed.scheme in ("http", "https", "") else parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    if netloc.startswith("amp."):
        netloc = netloc[4:]
    if netloc.endswith(":80") or netloc.endswith(":443"):
        netloc = netloc.rsplit(":", 1)[0]

    path = re.sub(r"/+", "/", parsed.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    if path.endswith("/amp"):
        path = path[:-4] or "/"

    kept_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
    ]
    kept_params.sort()
    query = urlencode(kept_params, doseq=True)
    return urlunparse((scheme, netloc, path, "", query, ""))


def extract_domain(url: str) -> str:
    if not url:
        return "unknown"
    netloc = urlparse(url).netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc or "unknown"


def clean_html_text(raw: str, max_len: int = 1600) -> str:
    """Strip HTML tags/entities and boilerplate tails, preserving original wording."""
    if not raw:
        return ""
    text = html.unescape(raw)
    if "<" in text and ">" in text:
        soup = BeautifulSoup(text, "html.parser")
        for tag in soup(["script", "style", "noscript", "figure", "figcaption"]):
            tag.decompose()
        text = soup.get_text(" ", strip=True)
    text = WHITESPACE_RE.sub(" ", text).strip()
    text = BOILERPLATE_TAIL_RE.sub("", text).strip()
    if len(text) > max_len:
        cutoff = text.rfind(" ", 0, max_len)
        text = (text[:cutoff] if cutoff > 100 else text[:max_len]).rstrip(" ,;:") + "…"
    return text


def clean_title(raw: str) -> str:
    if not raw:
        return ""
    title = html.unescape(raw)
    if "<" in title and ">" in title:
        title = BeautifulSoup(title, "html.parser").get_text(" ", strip=True)
    title = WHITESPACE_RE.sub(" ", title).strip()
    return title


def normalize_title_for_hash(title: str) -> str:
    t = title.lower()
    t = re.sub(r"[^a-z0-9\s]+", " ", t)
    return WHITESPACE_RE.sub(" ", t).strip()


def compute_content_hash(title: str, url: str) -> str:
    basis = normalize_title_for_hash(title) or canonicalize_url(url)
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:32]


def is_ai_relevant(title: str, summary: str = "") -> bool:
    combined = f"{title} {summary[:400]}"
    return bool(AI_RELEVANCE_RE.search(combined))


def parse_datetime_utc(value: object) -> datetime | None:
    """Parse RFC822, ISO8601, GDELT compact timestamps, or time.struct_time into UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if hasattr(value, "tm_year"):
        try:
            return datetime(
                value.tm_year,
                value.tm_mon,
                value.tm_mday,
                value.tm_hour,
                value.tm_min,
                value.tm_sec,
                tzinfo=timezone.utc,
            )
        except Exception:
            return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except Exception:
            return None
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        # GDELT seendate format: 20261221T143000Z or 20261221143000
        if re.fullmatch(r"\d{8}T\d{6}Z?", s):
            try:
                return datetime.strptime(s.rstrip("Z"), "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        if re.fullmatch(r"\d{14}", s):
            try:
                return datetime.strptime(s, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        try:
            dt = parsedate_to_datetime(s)
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            pass
        try:
            dt = dateutil_parser.parse(s)
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return None
    return None


def to_iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()
