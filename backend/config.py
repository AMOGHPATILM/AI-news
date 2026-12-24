"""Configuration and source registry for The AI Times."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SourceType = Literal["rss", "mirror_rss", "api_hn", "api_arxiv", "api_gdelt", "api_gnews_rss"]
SourceCategory = Literal[
    "official_lab",
    "engineering_blog",
    "tech_news",
    "international",
    "community",
    "research",
]


@dataclass(frozen=True)
class SourceConfig:
    id: str
    name: str
    url: str
    source_type: SourceType
    category: SourceCategory
    quality_tier: float
    default_region: str = "Global"
    section_hint: str | None = None
    supports_date_search: bool = False
    ai_filter: bool = False
    max_items: int = 120
    notes: str = ""
    extra: dict[str, str] = field(default_factory=dict)


# Verified free sources (no API key required).
# Quality tiers: 5.0 = Official AI lab / primary source, 4.0 = Major tech journalism,
# 3.5 = Independent expert / international specialist, 3.0 = Aggregator / preprint / GDELT.
SOURCES: tuple[SourceConfig, ...] = (
    # --- Official AI Lab & Big-Tech Blogs ---
    SourceConfig(
        id="openai_news",
        name="OpenAI News",
        url="https://openai.com/news/rss.xml",
        source_type="rss",
        category="official_lab",
        quality_tier=5.0,
        default_region="North America",
        max_items=1000,
        notes="Official RSS feed; carries historical archive entries filtered by edition window.",
    ),
    SourceConfig(
        id="google_deepmind",
        name="Google DeepMind",
        url="https://deepmind.google/blog/rss.xml",
        source_type="rss",
        category="official_lab",
        quality_tier=5.0,
        default_region="Europe",
        max_items=300,
        notes="Official DeepMind blog RSS (rolling window; accumulated locally).",
    ),
    SourceConfig(
        id="google_ai_blog",
        name="Google AI Blog",
        url="https://blog.google/innovation-and-ai/technology/ai/rss/",
        source_type="rss",
        category="official_lab",
        quality_tier=4.8,
        default_region="North America",
        notes="Official Google Keyword AI feed (rolling window; accumulated locally).",
    ),
    SourceConfig(
        id="google_research",
        name="Google Research",
        url="https://research.google/blog/rss/",
        source_type="rss",
        category="official_lab",
        quality_tier=4.8,
        default_region="North America",
        section_hint="Research",
        max_items=300,
        notes="Official Google Research blog RSS (rolling window; accumulated locally).",
    ),
    SourceConfig(
        id="huggingface_blog",
        name="Hugging Face Blog",
        url="https://huggingface.co/blog/feed.xml",
        source_type="rss",
        category="official_lab",
        quality_tier=4.6,
        default_region="Europe",
        max_items=300,
        notes="Official Hugging Face RSS for open-weight models, releases, and research.",
    ),
    SourceConfig(
        id="microsoft_research",
        name="Microsoft Research",
        url="https://www.microsoft.com/en-us/research/feed/",
        source_type="rss",
        category="official_lab",
        quality_tier=4.6,
        default_region="North America",
        section_hint="Research",
        ai_filter=True,
        notes="Official Microsoft Research RSS filtered to AI/ML posts.",
    ),
    SourceConfig(
        id="nvidia_blog",
        name="NVIDIA Blog",
        url="https://blogs.nvidia.com/feed/",
        source_type="rss",
        category="official_lab",
        quality_tier=4.5,
        default_region="North America",
        ai_filter=True,
        notes="Official NVIDIA Blog RSS filtered to AI/compute announcements.",
    ),
    SourceConfig(
        id="aws_ml_blog",
        name="AWS Machine Learning Blog",
        url="https://aws.amazon.com/blogs/machine-learning/feed/",
        source_type="rss",
        category="official_lab",
        quality_tier=4.2,
        default_region="North America",
        notes="Official AWS ML Blog RSS covering enterprise models and infrastructure.",
    ),
    # --- Community RSS Mirrors for Labs Without Native RSS ---
    SourceConfig(
        id="anthropic_news_mirror",
        name="Anthropic News (Mirror)",
        url="https://raw.githubusercontent.com/0xSMW/rss-feeds/main/feeds/feed_anthropic_news.xml",
        source_type="mirror_rss",
        category="official_lab",
        quality_tier=5.0,
        default_region="North America",
        max_items=300,
        notes="Community-maintained GitHub Actions RSS mirror (Anthropic has no native RSS).",
    ),
    SourceConfig(
        id="mistral_news_mirror",
        name="Mistral AI News (Mirror)",
        url="https://raw.githubusercontent.com/0xSMW/rss-feeds/main/feeds/feed_mistral_news.xml",
        source_type="mirror_rss",
        category="official_lab",
        quality_tier=5.0,
        default_region="Europe",
        max_items=500,
        notes="Community-maintained GitHub Actions RSS mirror (Mistral has no native RSS).",
    ),
    SourceConfig(
        id="xai_news_mirror",
        name="xAI News (Mirror)",
        url="https://raw.githubusercontent.com/0xSMW/rss-feeds/main/feeds/feed_xai_news.xml",
        source_type="mirror_rss",
        category="official_lab",
        quality_tier=4.8,
        default_region="North America",
        max_items=200,
        notes="Community-maintained GitHub Actions RSS mirror (xAI has no native RSS).",
    ),
    # --- Major Tech Company Engineering & Product Blogs ---
    SourceConfig(
        id="cloudflare_blog",
        name="Cloudflare Blog",
        url="https://blog.cloudflare.com/rss/",
        source_type="rss",
        category="engineering_blog",
        quality_tier=4.4,
        default_region="Global",
        max_items=100,
        notes="Official Cloudflare engineering, security, and AI platform blog.",
        extra={"company": "Cloudflare"},
    ),
    SourceConfig(
        id="github_blog",
        name="GitHub Blog",
        url="https://github.blog/feed/",
        source_type="rss",
        category="engineering_blog",
        quality_tier=4.3,
        default_region="Global",
        max_items=100,
        notes="Official GitHub engineering, Copilot, and developer blog.",
        extra={"company": "GitHub"},
    ),
    SourceConfig(
        id="engineering_meta",
        name="Engineering at Meta",
        url="https://engineering.fb.com/feed/",
        source_type="rss",
        category="engineering_blog",
        quality_tier=4.6,
        default_region="North America",
        max_items=100,
        notes="Official Meta engineering blog covering AI infrastructure, systems, and open source.",
        extra={"company": "Meta"},
    ),
    SourceConfig(
        id="nvidia_dev_blog",
        name="NVIDIA Developer Blog",
        url="https://developer.nvidia.com/blog/feed/",
        source_type="rss",
        category="engineering_blog",
        quality_tier=4.5,
        default_region="North America",
        max_items=100,
        notes="Official NVIDIA technical blog for AI developers, CUDA, TensorRT, and inference.",
        extra={"company": "NVIDIA"},
    ),
    SourceConfig(
        id="netflix_techblog",
        name="Netflix TechBlog",
        url="https://netflixtechblog.com/feed",
        source_type="rss",
        category="engineering_blog",
        quality_tier=4.4,
        default_region="North America",
        max_items=100,
        notes="Official Netflix engineering blog covering ML, distributed systems, and reliability.",
        extra={"company": "Netflix"},
    ),
    SourceConfig(
        id="stripe_blog",
        name="Stripe Blog",
        url="https://stripe.com/blog/feed.rss",
        source_type="rss",
        category="engineering_blog",
        quality_tier=4.2,
        default_region="North America",
        max_items=100,
        notes="Official Stripe engineering and product blog.",
        extra={"company": "Stripe"},
    ),
    SourceConfig(
        id="vercel_blog",
        name="Vercel Blog",
        url="https://vercel.com/atom",
        source_type="rss",
        category="engineering_blog",
        quality_tier=4.1,
        default_region="North America",
        max_items=100,
        notes="Official Vercel engineering, AI SDK, and frontend platform blog.",
        extra={"company": "Vercel"},
    ),
    # --- Tech & AI Journalism ---
    SourceConfig(
        id="techcrunch_ai",
        name="TechCrunch AI",
        url="https://techcrunch.com/category/artificial-intelligence/feed/",
        source_type="rss",
        category="tech_news",
        quality_tier=4.1,
        default_region="North America",
        notes="Rolling RSS feed (saved locally to build long-range history).",
    ),
    SourceConfig(
        id="theverge_ai",
        name="The Verge AI",
        url="https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
        source_type="rss",
        category="tech_news",
        quality_tier=4.1,
        default_region="North America",
        notes="Rolling RSS feed (saved locally to build long-range history).",
    ),
    SourceConfig(
        id="arstechnica_ai",
        name="Ars Technica AI",
        url="https://arstechnica.com/ai/feed/",
        source_type="rss",
        category="tech_news",
        quality_tier=4.3,
        default_region="North America",
        notes="Rolling RSS feed (saved locally to build long-range history).",
    ),
    SourceConfig(
        id="mit_tech_review_ai",
        name="MIT Technology Review AI",
        url="https://www.technologyreview.com/topic/artificial-intelligence/feed",
        source_type="rss",
        category="tech_news",
        quality_tier=4.6,
        default_region="North America",
        notes="Rolling RSS feed with in-depth AI journalism and analysis.",
    ),
    SourceConfig(
        id="wired_ai",
        name="Wired AI",
        url="https://www.wired.com/feed/tag/ai/latest/rss",
        source_type="rss",
        category="tech_news",
        quality_tier=4.2,
        default_region="North America",
        notes="Rolling RSS feed covering AI industry, policy, and culture.",
    ),
    SourceConfig(
        id="rest_of_world",
        name="Rest of World",
        url="https://restofworld.org/feed/latest/",
        source_type="rss",
        category="international",
        quality_tier=4.4,
        default_region="Global",
        section_hint="Around the World",
        ai_filter=True,
        notes="International technology reporting outside the US, filtered to AI stories.",
    ),
    SourceConfig(
        id="simon_willison",
        name="Simon Willison's Weblog",
        url="https://simonwillison.net/atom/entries/",
        source_type="rss",
        category="community",
        quality_tier=3.9,
        default_region="Global",
        ai_filter=True,
        notes="Independent practitioner Atom feed filtered to LLM/AI posts.",
    ),
    # --- Date-Searchable Free APIs ---
    SourceConfig(
        id="google_news_rss",
        name="Google News RSS (Date Search)",
        url="https://news.google.com/rss/search",
        source_type="api_gnews_rss",
        category="international",
        quality_tier=3.7,
        default_region="Global",
        supports_date_search=True,
        notes="Free after:/before: date-searchable news index covering global labs, press, and historical months (e.g. Jan 2026).",
    ),
    SourceConfig(
        id="hacker_news",
        name="Hacker News (Algolia)",
        url="https://hn.algolia.com/api/v1/search",
        source_type="api_hn",
        category="community",
        quality_tier=3.5,
        default_region="Global",
        supports_date_search=True,
        notes="Date-searchable API providing full historical coverage (chunked by month) plus community points/comments.",
    ),
    SourceConfig(
        id="arxiv_api",
        name="arXiv AI/ML/CL/CV",
        url="https://export.arxiv.org/api/query",
        source_type="api_arxiv",
        category="research",
        quality_tier=3.6,
        default_region="Global",
        section_hint="Research",
        supports_date_search=True,
        notes="Date-searchable preprint API (1 req / 3s polite rate limit) across cs.AI, cs.LG, cs.CL, cs.CV.",
    ),
    SourceConfig(
        id="gdelt_doc",
        name="GDELT DOC 2.0 (Global)",
        url="https://api.gdeltproject.org/api/v2/doc/doc",
        source_type="api_gdelt",
        category="international",
        quality_tier=3.2,
        default_region="Global",
        section_hint="Around the World",
        supports_date_search=True,
        notes="Date-searchable global news API (~last 90 days only; >=5.5s spacing; prone to occasional HTTP 429).",
    ),
)

SOURCE_BY_ID: dict[str, SourceConfig] = {s.id: s for s in SOURCES}

SECTIONS: tuple[str, ...] = (
    "Top Stories",
    "Models & Products",
    "Research",
    "Business",
    "Policy",
    "Around the World",
)

REGIONS: tuple[str, ...] = (
    "North America",
    "Europe",
    "China",
    "Asia-Pacific",
    "India & South Asia",
    "Middle East & Africa",
    "Latin America",
    "Global",
)

USER_AGENT = (
    "TheAITimes/1.0 (+https://github.com/AMOGHPATILM/AI-news; "
    "polite personal news digest aggregator)"
)


@dataclass
class Settings:
    database_path: Path
    summary_provider: str
    gemini_api_key: str
    openai_api_key: str
    anthropic_api_key: str
    summary_model: str
    host: str
    port: int
    chrome_bin: str


def get_settings() -> Settings:
    raw_db = os.getenv("DATABASE_PATH", "data/ai_times.db")
    db_path = Path(raw_db)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path
    return Settings(
        database_path=db_path,
        summary_provider=os.getenv("SUMMARY_PROVIDER", "none").strip().lower(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
        summary_model=os.getenv("SUMMARY_MODEL", "").strip(),
        host=os.getenv("HOST", "127.0.0.1").strip(),
        port=int(os.getenv("PORT", "8000")),
        chrome_bin=os.getenv("CHROME_BIN", "").strip(),
    )
