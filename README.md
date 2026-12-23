# The AI Times

A newspaper-style web application that aggregates, deduplicates, clusters, ranks, summarizes, curates, and publishes global AI news digests over the **last 7, 30, or 60 days**.

Every headline, date, region, summary, and hyperlink traces directly to a fetched public source saved in a local SQLite database. Source failures, HTTP 429 rate limits, and rolling-RSS date gaps are reported transparently in both the app and exported editions.

---

## Features

- **Flexible edition windows**: quick presets (`7d`, `30d`, `60d`) plus **Custom** range controls — pick any number of days (`1–730`), any month/year (e.g., **Jan 2026**), or exact `From`/`To` calendar dates
- **In-App Reader View**: click any story headline or **Read here** to read clean extracted article text inside The AI Times (via `trafilatura`, cached locally in SQLite), switch between alternate sources in a story cluster, and read top Hacker News comments inline — with honest notices and direct **"Open original"** attribution links for paywalled/bot-blocked sites
- **Broad free source mix**:
  - Official AI lab & big-tech RSS feeds (OpenAI, Google DeepMind, Google AI, Google Research, Hugging Face, Microsoft Research, NVIDIA, AWS ML)
  - Clearly labeled community RSS mirrors for labs without native RSS (Anthropic, Mistral AI, xAI via `0xSMW/rss-feeds`)
  - Tech & AI journalism RSS feeds (TechCrunch AI, The Verge AI, Ars Technica AI, MIT Technology Review AI, Wired AI, Rest of World, Simon Willison's Weblog)
  - Date-searchable APIs for full historical reach: **Google News RSS (`after:`/`before:`)**, chunked **Hacker News (Algolia)**, chunked **arXiv API**, and **GDELT DOC 2.0** (~last 90 days)
- **Deduplication & story clustering**: URL canonicalization (tracking stripping + arXiv ID normalization), exact hash dedup, and TF-IDF + entity/date-gated cross-source clustering
- **Transparent ranking**: weighted composite score across **source breadth**, **source quality**, **impact** (HN points/comments, official labs, high-impact cues), and **recency**, with expandable score breakdown per story
- **Six newspaper sections**: `Top Stories`, `Models & Products`, `Research`, `Business`, `Policy`, and `Around the World` (with regional filter pills)
- **Grounded 2–3 sentence summaries**: faithful extractive summaries in original wording by default (no API key needed), with optional `.env`-configured LLM rewriting (`gemini`, `openai`, or `anthropic`) that falls back gracefully if unset or unavailable
- **Editorial Desk**: pin, hide/restore, drag-and-drop or Up/Down reorder, move stories between sections, save drafts, switch back issues, and publish editions
- **Exports**: downloadable self-contained **HTML web page** and print-styled **PDF** (via headless Google Chrome / Chromium), both including the Sources & Coverage Report
- **Responsive broadsheet layout**: crisp multi-column newspaper design on desktop and single-column reading experience on mobile

---

## Public Repo Safety

This repository is public:
- **Never commit `.env`**, API keys, `data/*.db`, `exports/`, or personal data.
- `.gitignore` excludes `.env`, `.env.*` (except `.env.example`), local SQLite databases, exported PDFs, `node_modules/`, `frontend/dist/`, and `.venv/`.
- Copy `.env.example` to `.env` for local configuration only.

---

## Quick Start

### 1. Prerequisites
- Python **3.11+** (tested with 3.12)
- Node.js **20+** & npm
- Google Chrome or Chromium (optional, required for server-side `.pdf` export)

### 2. Configure environment (optional)
```bash
cp .env.example .env
```
By default `SUMMARY_PROVIDER=none`, which produces grounded extractive summaries in original wording with **no API key required**. To enable optional AI rewriting, set `SUMMARY_PROVIDER` (`gemini`, `openai`, or `anthropic`) and the matching API key in `.env`.

### 3. Install dependencies & build frontend
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cd frontend
npm install
npm run build
cd ..
```

### 4. Fetch news & build your first 30-day edition (CLI)
```bash
.venv/bin/python -m backend.cli fetch --days 30
.venv/bin/python -m backend.cli build --days 30 --export-dir exports
```

### 5. Run the web app
```bash
.venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` in your browser. (You can also trigger fetches directly from the **Fetch & Build** or **Custom** range controls in the toolbar.)

For frontend hot-reload during development:
```bash
cd frontend && npm run dev
```

---

## CLI Commands

| Command | Description |
| --- | --- |
| `.venv/bin/python -m backend.cli fetch --days 30` | Fetch all configured sources for any number of days into `data/ai_times.db` and print per-source health |
| `.venv/bin/python -m backend.cli fetch --start 2026-01-01 --end 2026-01-31` | Fetch historical coverage for an exact calendar range (e.g., January 2026) |
| `.venv/bin/python -m backend.cli build --start 2026-01-01 --end 2026-01-31 --export-dir exports` | Build a named edition for any exact range and export HTML + PDF |
| `.venv/bin/python -m backend.cli verify --edition-id 1 --sample 20` | Check a random sample of live source URLs for HTTP status and matching page dates |

---

## Running Tests
```bash
.venv/bin/pytest -v
```

---

## Source Coverage Notes

- **Rolling RSS feeds** only expose their most recent posts on first run. Every fetched item is permanently saved to `data/ai_times.db`, so gaps shrink automatically over time.
- **GDELT DOC 2.0** enforces strict rate limiting (roughly 1 request per 5 seconds) and occasionally returns HTTP 429 or throttle notices; The AI Times spaces calls by 5.8s and transparently records partial/rate-limited status in the Source Health panel.
- **arXiv API** enforces 1 request per 3 seconds and returns a targeted sample of recent AI/ML/CL/CV preprints matching the requested date range.
- **Community RSS mirrors** (`0xSMW/rss-feeds`) are used for Anthropic, Mistral AI, and xAI because those labs do not publish native RSS feeds; they are explicitly labeled `mirror_rss` in the Source Health report.
