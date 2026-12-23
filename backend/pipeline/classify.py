"""Section and geographic region classification for clustered AI stories."""

from __future__ import annotations

import re
from typing import Any

POLICY_RE = re.compile(
    r"\b("
    r"regulation|regulate|regulatory|lawsuit|sues|sued|settlement|settles|copyright|"
    r"eu ai act|ai act|senate|congress|parliament|bill|legislation|executive order|"
    r"antitrust|competition regulator|export control|ban|banned|crackdown|tariff|"
    r"ftc|doj|fcc|ofcom|cma|safety institute|governance|compliance|privacy|gdpr|"
    r"whistleblower|bioweapon|weapons|subpoena|court|judge|attorney general|"
    r"scandal|investigation|audit|licensing"
    r")\b",
    re.IGNORECASE,
)

BUSINESS_RE = re.compile(
    r"\b("
    r"funding|raises|raised|series [a-f]|valuation|billion|million|ipo|acquisition|"
    r"acquires|acquired|merger|revenue|earnings|quarterly|profit|layoffs|hiring|"
    r"partnership|deal|contract|enterprise|investment|invests|investors|venture|"
    r"market share|chip|chips|gpu|gpus|data center|datacenter|semiconductor|"
    r"supply chain|cloud|stock|shares|antitrust|salary|pricing|subscription"
    r")\b",
    re.IGNORECASE,
)

RESEARCH_RE = re.compile(
    r"\b("
    r"arxiv|paper|preprint|study|researchers|benchmark|dataset|ablation|"
    r"interpretability|mechanistic|alignment|theorem|proof|millennium prize|"
    r"mathematical|biology|protein|alphafold|genomics|scientific|peer-reviewed|"
    r"neural architecture|reinforcement learning|scaling law|evaluation|evals|"
    r"hallucination|reasoning trace|sparse autoencoder|distillation"
    r")\b",
    re.IGNORECASE,
)

MODELS_PRODUCTS_RE = re.compile(
    r"\b("
    r"introduces|introducing|launches|launching|releases|releasing|unveils|debuts|"
    r"rolls out|updates|new model|open-weight|open source model|weights|"
    r"chatgpt|claude|gemini|opus|sonnet|haiku|gpt-?\d|llama|mistral|deepseek|"
    r"qwen|grok|copilot|codex|devin|sora|veo|imagen|whisper|agent|agents|"
    r"api|sdk|app|ios|android|iphone|ipad|browser|search|assistant|plugin|"
    r"feature|tool|workspace|voice mode|video model|coding agent|inference"
    r")\b",
    re.IGNORECASE,
)

REGION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "India & South Asia",
        re.compile(r"\b(india|indian|bengaluru|bangalore|mumbai|new delhi|delhi|hyderabad|pakistan|bangladesh|sri lanka)\b", re.IGNORECASE),
    ),
    (
        "China",
        re.compile(r"\b(china|chinese|beijing|shanghai|shenzhen|huawei|alibaba|tencent|baidu|bytedance|deepseek|qwen|zhipu|moonshot)\b", re.IGNORECASE),
    ),
    (
        "Europe",
        re.compile(r"\b(eu|europe|european|uk|britain|british|london|france|french|paris|germany|german|berlin|brussels|italy|spain|netherlands|sweden|switzerland|ireland|mistral|asml)\b", re.IGNORECASE),
    ),
    (
        "Asia-Pacific",
        re.compile(r"\b(japan|japanese|tokyo|south korea|korean|seoul|taiwan|taiwanese|tsmc|singapore|australia|australian|vietnam|indonesia|thailand|philippines|malaysia)\b", re.IGNORECASE),
    ),
    (
        "Middle East & Africa",
        re.compile(r"\b(uae|dubai|abu dhabi|gulf|saudi|riyadh|qatar|israel|israeli|egypt|africa|african|kenya|nigeria|south africa|morocco|ethiopia|ghana)\b", re.IGNORECASE),
    ),
    (
        "Latin America",
        re.compile(r"\b(brazil|brazilian|mexico|mexican|argentina|chile|colombia|latin america|latam|peru)\b", re.IGNORECASE),
    ),
    (
        "North America",
        re.compile(r"\b(u\.s\.|usa|united states|american|congress|senate|white house|pentagon|silicon valley|san francisco|california|canada|canadian|toronto|montreal)\b", re.IGNORECASE),
    ),
)

NON_US_REGIONS = {
    "Europe",
    "China",
    "Asia-Pacific",
    "India & South Asia",
    "Middle East & Africa",
    "Latin America",
}


def classify_region(articles: list[dict[str, Any]], primary: dict[str, Any]) -> str:
    """Infer geographic region from headline/snippet cues, GDELT country, and feed origin."""
    combined_title = " ".join(a.get("title") or "" for a in articles[:4])
    primary_text = f"{primary.get('title', '')} {(primary.get('raw_summary') or '')[:300]}"

    # Strong headline signal takes precedence over feed default (e.g., TechCrunch reporting on India).
    for region_name, pat in REGION_PATTERNS:
        if pat.search(combined_title):
            return region_name

    # Next trust explicit non-Global region metadata from GDELT or regional feeds.
    region_votes: dict[str, int] = {}
    for a in articles:
        r = a.get("region") or "Global"
        if r in NON_US_REGIONS:
            region_votes[r] = region_votes.get(r, 0) + 2
        elif r == "North America":
            region_votes[r] = region_votes.get(r, 0) + 1
    if region_votes:
        top_r, _ = max(region_votes.items(), key=lambda kv: kv[1])
        # Avoid labelling global US-based lab releases as North America unless text matches.
        if top_r in NON_US_REGIONS:
            return top_r

    for region_name, pat in REGION_PATTERNS:
        if pat.search(primary_text):
            return region_name

    return primary.get("region") or "Global"


def classify_section(
    articles: list[dict[str, Any]],
    primary: dict[str, Any],
    region: str,
) -> str:
    """Assign each story cluster to one primary newspaper section."""
    title = primary.get("title") or ""
    snippet = (primary.get("raw_summary") or "")[:500]
    text = f"{title} {title} {snippet}"

    # Pure arXiv preprints always belong in Research.
    if primary.get("source_id") == "arxiv_api" or (
        primary.get("arxiv_id") and len(articles) == 1
    ):
        return "Research"

    # Dedicated international sources/stories route to Around the World unless clearly core Policy/Business.
    is_gdelt_intl = primary.get("published_source") == "gdelt_doc_2"
    is_row = primary.get("source_id") == "rest_of_world"

    scores = {
        "Policy": len(POLICY_RE.findall(text)) * 1.4,
        "Business": len(BUSINESS_RE.findall(text)) * 1.15,
        "Research": len(RESEARCH_RE.findall(text)) * 1.25,
        "Models & Products": len(MODELS_PRODUCTS_RE.findall(text)) * 1.2,
    }

    if primary.get("section_hint") == "Research":
        scores["Research"] += 2.0
    if any(a.get("arxiv_id") for a in articles):
        scores["Research"] += 1.8

    if (is_gdelt_intl or is_row) and region in NON_US_REGIONS:
        return "Around the World"

    best_sec, best_score = max(scores.items(), key=lambda kv: kv[1])
    if region in NON_US_REGIONS and best_score < 2.4:
        return "Around the World"
    if best_score >= 1.2:
        return best_sec

    # Default based on source category.
    if primary.get("source_id") in ("google_research", "microsoft_research"):
        return "Research"
    if region in NON_US_REGIONS:
        return "Around the World"
    return "Models & Products"
