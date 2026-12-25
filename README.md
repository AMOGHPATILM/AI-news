# The AI Times

A newspaper-style web application and **Monthly Magazine** publisher that aggregates, deduplicates, clusters, ranks, summarizes, curates, and exports global AI news across **29 free public sources**.

Every headline, date, region, summary, and hyperlink traces directly to a fetched public source saved in SQLite. Source failures, HTTP 429 rate limits, paywalls/bot blocks, and rolling-RSS date gaps are reported transparently in the app and in every exported edition.

---

## Features

- **Flexible edition windows**: quick presets (`7d`, `30d`, `60d`) plus **Custom** range controls — pick any number of days (`1–730`), any month/year (with 1-click **Jan–Dec** chips), or exact `From`/`To` calendar dates
- **Monthly Magazine Mode (`Magazine` tab)**: automatically compiles any month (`YYYY-MM`) into a cover-to-back-page editorial issue with cover stats, Top 5 defining stories, chapters (`Models & Products`, `Research`, `Business`, `Policy`, `Around the World`), Company Engineering Blogs spotlight, chronological milestone timeline, regional share breakdown, and standalone **Magazine HTML / PDF** exports
- **Company Blogs (`Company Blogs` tab)**: dedicated feed covering **18 official AI lab & engineering blog feeds across 17 companies** (OpenAI, Anthropic, Google DeepMind, Google AI, Google Research, Hugging Face, Microsoft Research, NVIDIA corporate + NVIDIA Developer, AWS ML, Mistral AI, xAI, Cloudflare, GitHub, Meta Engineering, Netflix TechBlog, Stripe, Vercel) with company filter pills, pagination count, and full Reader View
- **In-App Reader View (v2)**: click any story, magazine highlight, or blog post to read clean extracted article text inside The AI Times (via `trafilatura` + SQLite cache with TTL/versioning), automatically falling back to readable cluster alternates when a source is wrapped (e.g. Google News RSS) or blocked — with transparent status badges, a `switched_from` notice banner, font size / reading width / Paper-Sepia-Night comfort controls, reading progress bar, and inline Hacker News comments & discussion links
- **29 free data sources (zero API keys required)**:
  - Official AI lab & big-tech RSS feeds (OpenAI, Google DeepMind, Google AI, Google Research, Hugging Face, Microsoft Research, NVIDIA, AWS ML)
  - Clearly labeled community RSS mirrors for labs without native RSS (Anthropic, Mistral AI, xAI via `0xSMW/rss-feeds`)
  - 7 major company engineering blogs (Cloudflare, GitHub, Meta Engineering, NVIDIA Developer, Netflix TechBlog, Stripe, Vercel)
  - Tech & AI journalism RSS feeds (TechCrunch AI, The Verge AI, Ars Technica AI, MIT Technology Review AI, Wired AI, Rest of World, Simon Willison's Weblog)
  - Date-searchable APIs for full historical reach: **Google News RSS (`after:`/`before:`)**, chunked **Hacker News (Algolia)**, chunked **arXiv API**, and **GDELT DOC 2.0** (~last 90 days)
- **Deduplication, clustering & transparent ranking**: URL canonicalization, exact hash dedup, TF-IDF + entity/date-gated cross-source clustering, and weighted scoring across **source breadth**, **source quality**, **impact**, and **recency**
- **Editorial Desk**: pin, hide/restore, drag-and-drop or ↑/↓ reorder, reassign sections, save drafts, switch back issues, and publish editions
- **Print-ready Exports**: standalone **HTML** and headless Chrome/Chromium **PDF** exports for both daily broadsheet editions and **Monthly Magazine** issues, complete with the Sources & Coverage Report
- **Responsive layout**: crisp multi-column broadsheet & magazine layout on desktop and single-column reading experience on mobile

---

## Do I Need Any API Keys?

**No.** All **29 core news, research, and engineering blog sources are free and require zero API keys or logins.**

Optional upgrade (only if you want AI-rewritten editorial prose instead of extractive original-wording summaries):
- Set `SUMMARY_PROVIDER=gemini` and `GEMINI_API_KEY=...` in your local `.env` (Google AI Studio offers a free Gemini API tier). `openai` and `anthropic` are also supported.
- If unset or rate-limited, The AI Times automatically falls back to grounded extractive summaries.

---

## Public Repo Safety

This repository is public:
- **Never commit `.env`**, API keys, `data/*.db`, `exports/`, or personal data.
- `.gitignore` excludes `.env`, `.env.*` (except `.env.example`), local SQLite databases, exported PDFs, `node_modules/`, `frontend/dist/`, and `.venv/`.
- Copy `.env.example` to `.env` for local configuration only.

---

## Quick Start (Local)

### 1. Prerequisites
- Python **3.11+** (tested with 3.12)
- Node.js **20+** & npm
- Google Chrome or Chromium (optional, required for server-side `.pdf` export)

### 2. Configure environment (optional)
```bash
cp .env.example .env
```

### 3. Install dependencies & build frontend
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cd frontend
npm ci
npm run build
cd ..
```

### 4. Fetch news & build your first edition + magazine
```bash
.venv/bin/python -m backend.cli fetch --days 30
.venv/bin/python -m backend.cli build --days 30 --export-dir exports
.venv/bin/python -m backend.cli magazine --month 2026-11 --export-dir exports
```

### 5. Run the web app
```bash
.venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` in your browser.

For frontend hot-reload during development:
```bash
cd frontend && npm run dev
```

---

## Docker Deployment (Recommended)

A multi-stage `Dockerfile` builds the React frontend, installs the FastAPI backend, and bundles **Chromium + fonts** so PDF export works out of the box.

```bash
docker compose up --build -d
```

- Web app: `http://localhost:8080`
- Liveness check: `GET /api/health`
- Readiness check: `GET /api/ready`
- Persistent data is mounted to `./data` and exported files to `./exports`.

---

## Cloud Deployment & Scaling Notes

The container image is ready for **Google Cloud Run**, Railway, Fly.io, Render, or any Docker host (listens on `$PORT`, defaults to `8080`, includes non-root user and `/api/ready` probe).

Example Cloud Run deploy (after selecting your GCP project):
```bash
gcloud run deploy the-ai-times \
  --source . \
  --region us-east1 \
  --memory 2Gi \
  --cpu 2 \
  --concurrency 40 \
  --min-instances 0 \
  --max-instances 5 \
  --allow-unauthenticated
```

**Important scaling note about SQLite:**
- On a **single instance**, SQLite with WAL mode handles concurrent reads smoothly alongside scheduled/manual fetches (`WEB_CONCURRENCY=1` is the default to avoid multi-process write lock contention).
- On **multi-instance autoscaling** (Cloud Run scaling above `1` instance), local container disk is ephemeral per instance. For full horizontal multi-instance persistence of fetched archives, reader cache, and saved editions, back the database with persistent network storage (e.g., Cloud SQL / PostgreSQL or a mounted GCS volume) and run ingestion on a single scheduled job rather than on every web replica.
- Headless Chromium PDF generation uses ~300–500 MB RAM temporarily, so allocate at least **1–2 GiB RAM** for containers serving PDF exports.

---

## CLI Commands

| Command | Description |
| --- | --- |
| `.venv/bin/python -m backend.cli fetch --days 30` | Fetch all 29 configured sources into `data/ai_times.db` and print per-source health |
| `.venv/bin/python -m backend.cli fetch --start 2026-01-01 --end 2026-01-31` | Fetch historical coverage for an exact calendar range |
| `.venv/bin/python -m backend.cli build --start 2026-01-01 --end 2026-01-31 --export-dir exports` | Build a named broadsheet edition and export HTML + PDF |
| `.venv/bin/python -m backend.cli magazine --month 2026-11 --export-dir exports` | Build a Monthly Magazine issue and export cover-to-back-page HTML + PDF |
| `.venv/bin/python -m backend.cli verify --edition-id 1 --sample 20` | Check a random sample of live source URLs for HTTP status and matching page dates |

---

## Running Tests
```bash
.venv/bin/pytest -v
```

---

## Source Coverage Notes

- **Rolling RSS feeds** only expose their most recent posts on first run. Every fetched item is permanently saved to `data/ai_times.db`, so gaps shrink automatically over time.
- **GDELT DOC 2.0** enforces strict rate limiting (roughly 1 request per 5 seconds) and occasionally returns HTTP 429; The AI Times spaces calls by 5.8s and transparently records partial/rate-limited status in the Source Health panel.
- **arXiv API** enforces 1 request per 3 seconds and returns a targeted sample of recent AI/ML/CL/CV preprints matching the requested date range.
- **Community RSS mirrors** (`0xSMW/rss-feeds`) are used for Anthropic, Mistral AI, and xAI because those labs do not publish native RSS feeds; they are explicitly labeled `mirror_rss` in the Source Health report.
