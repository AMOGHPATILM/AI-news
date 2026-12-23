"""Renders publication-grade standalone HTML and headless-Chrome PDF editions of The AI Times."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from jinja2 import Environment, select_autoescape

from backend.config import SECTIONS, get_settings

EDITION_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{{ edition.title }} — Issue #{{ edition.issue_number }} ({{ edition.range_days }}-Day Digest)</title>
  <style>
    :root {
      --paper: #faf7f0;
      --paper-card: #fffdf8;
      --ink: #171614;
      --ink-soft: #3a3731;
      --muted: #666057;
      --rule: #d5cdbd;
      --rule-strong: #171614;
      --accent: #8b1e24;
      --ok: #1f5f3a;
      --warn: #8a5a00;
      --bad: #8b1e24;
      --serif-display: Georgia, "Times New Roman", "Liberation Serif", serif;
      --serif-body: Georgia, "Noto Serif", "Liberation Serif", serif;
      --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }

    * { box-sizing: border-box; }
    html, body {
      margin: 0;
      padding: 0;
      background: var(--paper);
      color: var(--ink);
      font-family: var(--serif-body);
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }

    .sheet {
      max-width: 1120px;
      margin: 0 auto;
      padding: 28px 24px 64px;
      background: var(--paper);
    }

    a {
      color: var(--ink);
      text-decoration-color: var(--rule);
      text-underline-offset: 2px;
    }
    a:hover { color: var(--accent); text-decoration-color: var(--accent); }

    /* Masthead */
    .masthead {
      text-align: center;
      border-top: 4px double var(--rule-strong);
      border-bottom: 4px double var(--rule-strong);
      padding: 18px 0 14px;
      margin-bottom: 18px;
    }
    .masthead-kicker {
      font-family: var(--mono);
      font-size: 11px;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--accent);
      margin-bottom: 6px;
    }
    .masthead h1 {
      font-family: var(--serif-display);
      font-size: clamp(2.3rem, 6vw, 4.2rem);
      font-weight: 900;
      letter-spacing: -0.02em;
      margin: 0;
      line-height: 1.02;
    }
    .masthead-meta {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-top: 12px;
      padding-top: 10px;
      border-top: 1px solid var(--rule);
      font-family: var(--mono);
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
    }
    .status-pill {
      display: inline-block;
      padding: 2px 8px;
      border: 1px solid var(--accent);
      color: var(--accent);
      font-weight: 700;
      letter-spacing: 0.1em;
      font-size: 10px;
    }
    .status-pill.published {
      border-color: var(--ok);
      color: var(--ok);
    }

    /* TOC */
    .toc {
      display: flex;
      flex-wrap: wrap;
      justify-content: center;
      gap: 8px 20px;
      padding: 10px 0 16px;
      margin-bottom: 24px;
      border-bottom: 1px solid var(--rule-strong);
      font-family: var(--sans);
      font-size: 12px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }
    .toc a { text-decoration: none; color: var(--ink-soft); }
    .toc a:hover { color: var(--accent); }

    /* Sections */
    section.ed-section {
      margin-bottom: 36px;
      padding-top: 4px;
    }
    .section-header {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 12px;
      border-top: 2px solid var(--rule-strong);
      border-bottom: 1px solid var(--rule);
      padding: 8px 0 6px;
      margin-bottom: 18px;
    }
    .section-header h2 {
      font-family: var(--sans);
      font-size: 14px;
      font-weight: 800;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--accent);
      margin: 0;
    }
    .section-count {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--muted);
    }

    /* Top Stories Grid */
    .top-grid {
      display: grid;
      grid-template-columns: 1.55fr 1fr;
      gap: 24px;
    }
    .lead-story {
      border-right: 1px solid var(--rule);
      padding-right: 24px;
    }
    .lead-story h3 {
      font-family: var(--serif-display);
      font-size: clamp(1.7rem, 3vw, 2.3rem);
      line-height: 1.15;
      margin: 6px 0 10px;
      font-weight: 800;
    }
    .lead-story .summary {
      font-size: 16px;
      line-height: 1.6;
      color: var(--ink-soft);
    }
    .secondary-stack {
      display: flex;
      flex-direction: column;
      gap: 18px;
    }
    .secondary-stack .story + .story {
      border-top: 1px solid var(--rule);
      padding-top: 16px;
    }

    /* Multi-column grid for regular sections */
    .story-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 20px 24px;
    }
    .story {
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .story-grid .story {
      border-bottom: 1px solid var(--rule);
      padding-bottom: 16px;
    }
    .story-kicker {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px 10px;
      font-family: var(--mono);
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.07em;
      color: var(--muted);
    }
    .region-tag {
      color: var(--accent);
      font-weight: 700;
    }
    .pinned-tag {
      background: var(--accent);
      color: #fff;
      padding: 1px 5px;
      font-size: 9px;
      font-weight: 700;
    }
    .story h3 {
      font-family: var(--serif-display);
      font-size: 18px;
      line-height: 1.25;
      margin: 6px 0 8px;
      font-weight: 700;
    }
    .story .summary {
      font-size: 14px;
      line-height: 1.52;
      color: var(--ink-soft);
      margin: 0 0 10px;
    }
    .story-sources {
      font-family: var(--sans);
      font-size: 11px;
      color: var(--muted);
      line-height: 1.45;
    }
    .story-sources strong {
      color: var(--ink);
      font-weight: 600;
    }
    .source-link {
      display: inline-block;
      margin-right: 10px;
      color: var(--ink-soft);
      text-decoration: underline;
      text-decoration-color: var(--rule);
      word-break: break-word;
    }
    .metrics {
      font-family: var(--mono);
      font-size: 10px;
      color: var(--muted);
      margin-top: 6px;
    }

    /* Coverage / Source Health Table */
    .health-box {
      margin-top: 40px;
      border-top: 3px double var(--rule-strong);
      padding-top: 16px;
      break-inside: auto;
    }
    .health-box h2 {
      font-family: var(--sans);
      font-size: 13px;
      text-transform: uppercase;
      letter-spacing: 0.12em;
      color: var(--ink);
      margin: 0 0 8px;
    }
    .health-summary {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--muted);
      margin-bottom: 12px;
    }
    table.health-table {
      width: 100%;
      border-collapse: collapse;
      font-family: var(--sans);
      font-size: 11px;
    }
    table.health-table th, table.health-table td {
      text-align: left;
      padding: 6px 8px;
      border-bottom: 1px solid var(--rule);
      vertical-align: top;
    }
    table.health-table th {
      font-family: var(--mono);
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      background: #f2ece0;
    }
    .badge {
      display: inline-block;
      padding: 1px 6px;
      font-family: var(--mono);
      font-size: 9px;
      text-transform: uppercase;
      font-weight: 700;
      border: 1px solid currentColor;
    }
    .badge-ok { color: var(--ok); }
    .badge-partial, .badge-rate_limited { color: var(--warn); }
    .badge-failed { color: var(--bad); }

    footer {
      margin-top: 32px;
      padding-top: 12px;
      border-top: 1px solid var(--rule);
      font-family: var(--mono);
      font-size: 10px;
      color: var(--muted);
      text-align: center;
    }

    @media (max-width: 860px) {
      .sheet { padding: 18px 14px 48px; }
      .top-grid { grid-template-columns: 1fr; }
      .lead-story { border-right: none; padding-right: 0; border-bottom: 1px solid var(--rule); padding-bottom: 18px; }
      .story-grid { grid-template-columns: 1fr; }
    }

    @page {
      size: letter;
      margin: 0.5in 0.48in 0.55in;
    }
    @media print {
      html, body { background: #fff; }
      .sheet { max-width: none; padding: 0; background: #fff; }
      .toc { display: none; }
      .story-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 20px; }
      .top-grid { grid-template-columns: 1.45fr 1fr; gap: 16px; }
      .health-box { page-break-before: always; }
      a { text-decoration: none; color: #111; }
      .source-link { text-decoration: underline; }
    }
  </style>
</head>
<body>
  <div class="sheet">
    <header class="masthead">
      <div class="masthead-kicker">Global Artificial Intelligence Digest · Curated From Verified Primary Sources</div>
      <h1>{{ edition.title }}</h1>
      <div class="masthead-meta">
        <span>Issue #{{ edition.issue_number }}</span>
        <span>{{ edition.subtitle }}</span>
        <span>
          <span class="status-pill {{ edition.status }}">{{ edition.status }}</span>
        </span>
      </div>
    </header>

    <nav class="toc" aria-label="Edition sections">
      {% for sec in section_order %}
        {% if edition.sections.get(sec) %}
          <a href="#sec-{{ loop.index }}">{{ sec }} ({{ edition.sections[sec]|length }})</a>
        {% endif %}
      {% endfor %}
      <a href="#source-health">Sources &amp; Gaps</a>
    </nav>

    {% for sec in section_order %}
      {% set stories = edition.sections.get(sec, []) %}
      {% if stories %}
      <section class="ed-section" id="sec-{{ loop.index }}">
        <div class="section-header">
          <h2>{{ sec }}</h2>
          <span class="section-count">{{ stories|length }} {% if stories|length == 1 %}story{% else %}stories{% endif %}</span>
        </div>

        {% if sec == "Top Stories" and stories|length >= 2 %}
          {% set lead = stories[0] %}
          <div class="top-grid">
            <article class="story lead-story">
              <div class="story-kicker">
                {% if lead.pinned %}<span class="pinned-tag">Pinned</span>{% endif %}
                <span class="region-tag">{{ lead.region }}</span>
                <span>{{ lead.primary_date[:10] }}</span>
                <span>{{ lead.domain_count }} {% if lead.domain_count == 1 %}source{% else %}sources{% endif %}</span>
              </div>
              <h3><a href="{{ lead.sources[0].url if lead.sources else '#' }}" target="_blank" rel="noopener noreferrer">{{ lead.headline }}</a></h3>
              <p class="summary">{{ lead.summary }}</p>
              <div class="story-sources">
                <strong>Sources:</strong>
                {% set ns = namespace(seen=[], hn_shown=false) %}
                {% for src in lead.sources[:6] %}
                  {% set lbl = src.source_domain if (src.source_id == 'hacker_news' and src.source_domain != 'news.ycombinator.com') else src.source_name %}
                  {% if lbl not in ns.seen %}
                    {% set ns.seen = ns.seen + [lbl] %}
                    <a class="source-link" href="{{ src.url }}" target="_blank" rel="noopener noreferrer">{{ lbl }}</a>
                  {% endif %}
                  {% if src.hn_discussion_url and not ns.hn_shown %}
                    {% set ns.hn_shown = true %}
                    <a class="source-link" href="{{ src.hn_discussion_url }}" target="_blank" rel="noopener noreferrer">HN Discussion</a>
                  {% endif %}
                {% endfor %}
              </div>
              <div class="metrics">Score {{ lead.total_score }} · Quality {{ lead.quality_score }} · Impact {{ lead.impact_score }}{% if lead.hn_points %} · {{ lead.hn_points }} HN pts{% endif %}</div>
            </article>

            <div class="secondary-stack">
              {% for st in stories[1:4] %}
              <article class="story">
                <div class="story-kicker">
                  {% if st.pinned %}<span class="pinned-tag">Pinned</span>{% endif %}
                  <span class="region-tag">{{ st.region }}</span>
                  <span>{{ st.primary_date[:10] }}</span>
                  <span>{{ st.domain_count }} {% if st.domain_count == 1 %}source{% else %}sources{% endif %}</span>
                </div>
                <h3><a href="{{ st.sources[0].url if st.sources else '#' }}" target="_blank" rel="noopener noreferrer">{{ st.headline }}</a></h3>
                <p class="summary">{{ st.summary }}</p>
                <div class="story-sources">
                  <strong>Sources:</strong>
                  {% for src in st.sources[:4] %}
                    <a class="source-link" href="{{ src.url }}" target="_blank" rel="noopener noreferrer">{{ src.source_name }}</a>
                  {% endfor %}
                </div>
              </article>
              {% endfor %}
            </div>
          </div>

          {% if stories|length > 4 %}
          <div class="story-grid" style="margin-top: 22px;">
            {% for st in stories[4:] %}
            <article class="story">
              <div class="story-kicker">
                {% if st.pinned %}<span class="pinned-tag">Pinned</span>{% endif %}
                <span class="region-tag">{{ st.region }}</span>
                <span>{{ st.primary_date[:10] }}</span>
                <span>{{ st.domain_count }} {% if st.domain_count == 1 %}source{% else %}sources{% endif %}</span>
              </div>
              <h3><a href="{{ st.sources[0].url if st.sources else '#' }}" target="_blank" rel="noopener noreferrer">{{ st.headline }}</a></h3>
              <p class="summary">{{ st.summary }}</p>
              <div class="story-sources">
                <strong>Sources:</strong>
                {% for src in st.sources[:4] %}
                  <a class="source-link" href="{{ src.url }}" target="_blank" rel="noopener noreferrer">{{ src.source_name }}</a>
                {% endfor %}
              </div>
            </article>
            {% endfor %}
          </div>
          {% endif %}
        {% else %}
          <div class="story-grid">
            {% for st in stories %}
            <article class="story">
              <div class="story-kicker">
                {% if st.pinned %}<span class="pinned-tag">Pinned</span>{% endif %}
                <span class="region-tag">{{ st.region }}</span>
                <span>{{ st.primary_date[:10] }}</span>
                <span>{{ st.domain_count }} {% if st.domain_count == 1 %}source{% else %}sources{% endif %}</span>
              </div>
              <h3><a href="{{ st.sources[0].url if st.sources else '#' }}" target="_blank" rel="noopener noreferrer">{{ st.headline }}</a></h3>
              <p class="summary">{{ st.summary }}</p>
              <div class="story-sources">
                <strong>Sources:</strong>
                {% for src in st.sources[:5] %}
                  <a class="source-link" href="{{ src.url }}" target="_blank" rel="noopener noreferrer">{{ src.source_name }}</a>
                {% endfor %}
              </div>
              <div class="metrics">Score {{ st.total_score }}{% if st.hn_points %} · {{ st.hn_points }} HN pts{% endif %}</div>
            </article>
            {% endfor %}
          </div>
        {% endif %}
      </section>
      {% endif %}
    {% endfor %}

    <section class="health-box" id="source-health">
      <h2>Sources &amp; Coverage Report</h2>
      {% set hs = edition.source_health.summary if edition.source_health and edition.source_health.summary else {} %}
      <div class="health-summary">
        Total sources: {{ hs.get('total', 0) }} · OK: {{ hs.get('ok', 0) }} · Partial / Gap: {{ hs.get('partial', 0) }} · Rate Limited: {{ hs.get('rate_limited', 0) }} · Failed: {{ hs.get('failed', 0) }}
        {% if edition.source_health and edition.source_health.run %}
          · Fetched {{ edition.source_health.run.finished_at or edition.source_health.run.started_at }}
        {% endif %}
      </div>
      <table class="health-table">
        <thead>
          <tr>
            <th>Source</th>
            <th>Status</th>
            <th>In Window</th>
            <th>Oldest Reached</th>
            <th>Notes / Gaps / Errors</th>
          </tr>
        </thead>
        <tbody>
          {% for src in (edition.source_health.sources if edition.source_health else []) %}
          <tr>
            <td><strong>{{ src.name }}</strong><br /><span style="color:#666057;">{{ src.source_type }}</span></td>
            <td><span class="badge badge-{{ src.status }}">{{ src.status }}</span>{% if src.http_status %} <span style="color:#666057;">HTTP {{ src.http_status }}</span>{% endif %}</td>
            <td>{{ src.items_in_window }} (DB: {{ src.db_total_articles }})</td>
            <td>{{ (src.oldest_item_date or '—')[:10] }}</td>
            <td>{{ src.error_message or src.gap_note or 'Full coverage for fetched items.' }}</td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </section>

    <footer>
      The AI Times · Issue #{{ edition.issue_number }} · {{ edition.subtitle }} · Every headline, date, and hyperlink traces directly to a fetched public source.
    </footer>
  </div>
</body>
</html>
"""

_jinja_env = Environment(autoescape=select_autoescape(["html", "xml"]))
_template = _jinja_env.from_string(EDITION_HTML_TEMPLATE)


def render_edition_html(edition: dict[str, Any]) -> str:
    return _template.render(edition=edition, section_order=SECTIONS)


def find_chrome_binary() -> str | None:
    configured = get_settings().chrome_bin
    if configured and Path(configured).exists():
        return configured
    for candidate in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def render_edition_pdf(edition: dict[str, Any]) -> bytes:
    """Render standalone HTML via headless Chrome into a real PDF byte string."""
    chrome = find_chrome_binary()
    if not chrome:
        raise RuntimeError(
            "Chrome/Chromium binary not found for PDF export. Set CHROME_BIN in .env or install google-chrome."
        )

    html_content = render_edition_html(edition)
    with tempfile.TemporaryDirectory(prefix="ai_times_pdf_") as tmpdir:
        tmp_path = Path(tmpdir)
        html_file = tmp_path / "edition.html"
        pdf_file = tmp_path / "edition.pdf"
        html_file.write_text(html_content, encoding="utf-8")

        cmd = [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_file}",
            html_file.as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not pdf_file.exists():
            # Fallback for older Chrome versions that use --headless instead of --headless=new.
            cmd[1] = "--headless"
            proc2 = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if proc2.returncode != 0 or not pdf_file.exists():
                raise RuntimeError(
                    f"PDF export failed: {proc2.stderr[:300] or proc.stderr[:300]}"
                )
        return pdf_file.read_bytes()
