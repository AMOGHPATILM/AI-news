"""Publication-grade Monthly Magazine HTML and headless-Chrome PDF renderer."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from jinja2 import Environment, select_autoescape

from backend.export.renderer import find_chrome_binary

MAGAZINE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>The AI Times Magazine — {{ mag.month_label }} ({{ mag.issue_label }})</title>
  <style>
    :root {
      --paper: #faf7f0;
      --card: #fffdf8;
      --ink: #161513;
      --ink-soft: #3a3731;
      --muted: #666057;
      --rule: #d5cdbd;
      --accent: #8b1e24;
      --gold: #c9a45c;
      --ok: #1f5f3a;
      --serif-display: Georgia, "Times New Roman", "Liberation Serif", serif;
      --serif-body: Georgia, "Noto Serif", "Liberation Serif", serif;
      --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }

    * { box-sizing: border-box; }
    html, body {
      margin: 0; padding: 0;
      background: var(--paper); color: var(--ink);
      font-family: var(--serif-body); line-height: 1.5;
    }
    a { color: inherit; text-decoration-color: var(--rule); text-underline-offset: 2px; }
    a:hover { color: var(--accent); text-decoration-color: var(--accent); }

    /* Cover Page */
    .cover {
      min-height: 92vh;
      background: #141312;
      color: #faf7f0;
      padding: 48px 52px 44px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      border-bottom: 8px solid var(--accent);
      page-break-after: always;
      break-after: page;
    }
    .cover-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1px solid rgba(250,247,240,.22);
      padding-bottom: 14px;
      font-family: var(--mono);
      font-size: 11px;
      letter-spacing: 0.16em;
      text-transform: uppercase;
      color: var(--gold);
    }
    .cover-masthead {
      margin: 28px 0 18px;
    }
    .cover-kicker {
      font-family: var(--mono);
      font-size: 12px;
      letter-spacing: 0.22em;
      text-transform: uppercase;
      color: #e2878c;
      margin-bottom: 10px;
    }
    .cover-title {
      font-family: var(--serif-display);
      font-size: clamp(3rem, 7vw, 5.2rem);
      font-weight: 900;
      line-height: 0.96;
      letter-spacing: -0.025em;
      margin: 0;
    }
    .cover-month {
      font-family: var(--serif-display);
      font-size: clamp(1.9rem, 4vw, 3rem);
      font-weight: 400;
      font-style: italic;
      color: var(--gold);
      margin-top: 10px;
    }
    .cover-teasers {
      margin-top: 30px;
      border-top: 1px solid rgba(250,247,240,.22);
      padding-top: 20px;
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 20px;
    }
    .teaser-label {
      font-family: var(--mono);
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.12em;
      color: var(--gold);
      margin-bottom: 6px;
    }
    .teaser-headline {
      font-family: var(--serif-display);
      font-size: 16px;
      line-height: 1.3;
      color: #fffdf8;
      margin: 0;
    }
    .cover-stats {
      margin-top: 34px;
      padding-top: 18px;
      border-top: 1px solid rgba(250,247,240,.22);
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 16px;
      font-family: var(--mono);
    }
    .stat-num {
      font-size: 28px;
      font-weight: 700;
      color: #fffdf8;
      line-height: 1.1;
    }
    .stat-lbl {
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.1em;
      color: rgba(250,247,240,.65);
      margin-top: 4px;
    }

    /* Inner pages */
    .page-wrap {
      max-width: 1060px;
      margin: 0 auto;
      padding: 36px 32px 56px;
    }
    .page-break {
      page-break-before: always;
      break-before: page;
    }
    .chapter-head {
      border-top: 3px solid var(--ink);
      border-bottom: 1px solid var(--rule);
      padding: 10px 0 8px;
      margin: 0 0 22px;
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
    }
    .chapter-num {
      font-family: var(--mono);
      font-size: 10.5px;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--accent);
      font-weight: 700;
    }
    .chapter-head h2 {
      font-family: var(--serif-display);
      font-size: 28px;
      margin: 2px 0 0;
      font-weight: 800;
      line-height: 1.15;
    }

    /* TOC & Stats Page */
    .toc-grid {
      display: grid;
      grid-template-columns: 1.15fr 1fr;
      gap: 32px;
    }
    .toc-list {
      list-style: none;
      padding: 0;
      margin: 0;
    }
    .toc-list li {
      border-bottom: 1px solid var(--rule);
      padding: 10px 0;
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      font-family: var(--sans);
      font-size: 13px;
    }
    .toc-list strong { color: var(--ink); font-weight: 700; }
    .toc-list span { font-family: var(--mono); font-size: 11px; color: var(--muted); }
    .bar-row {
      margin-bottom: 9px;
      font-family: var(--sans);
      font-size: 12px;
    }
    .bar-meta { display: flex; justify-content: space-between; margin-bottom: 3px; }
    .bar-track { height: 7px; background: #e8e1d3; }
    .bar-fill { height: 100%; background: var(--accent); }
    .chip-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
    .chip {
      border: 1px solid var(--rule);
      background: var(--card);
      padding: 3px 8px;
      font-family: var(--mono);
      font-size: 10.5px;
    }

    /* Stories */
    .defining-card {
      border-bottom: 1px solid var(--rule);
      padding-bottom: 18px;
      margin-bottom: 18px;
      display: grid;
      grid-template-columns: 52px 1fr;
      gap: 16px;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .defining-num {
      font-family: var(--serif-display);
      font-size: 40px;
      font-weight: 900;
      color: var(--accent);
      line-height: 1;
    }
    .story-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 20px 26px;
    }
    .story-card {
      border-bottom: 1px solid var(--rule);
      padding-bottom: 14px;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .kicker {
      font-family: var(--mono);
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--muted);
    }
    .kicker b { color: var(--accent); }
    .story-card h3, .defining-card h3 {
      font-family: var(--serif-display);
      font-size: 19px;
      line-height: 1.24;
      margin: 5px 0 7px;
      font-weight: 700;
    }
    .defining-card h3 { font-size: 23px; }
    .summary {
      font-size: 14px;
      color: var(--ink-soft);
      margin: 0 0 8px;
      line-height: 1.55;
    }
    .src-links {
      font-family: var(--sans);
      font-size: 11px;
      color: var(--muted);
    }
    .src-links a { text-decoration: underline; margin-right: 10px; color: var(--ink-soft); }

    /* Timeline */
    .timeline {
      border-left: 2px solid var(--accent);
      padding-left: 20px;
      margin-left: 8px;
    }
    .tl-item {
      position: relative;
      margin-bottom: 14px;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .tl-date {
      font-family: var(--mono);
      font-size: 10.5px;
      color: var(--accent);
      font-weight: 700;
      text-transform: uppercase;
    }
    .tl-title {
      font-family: var(--serif-display);
      font-size: 16px;
      font-weight: 700;
      margin: 2px 0;
    }

    /* Coverage table */
    table.cov {
      width: 100%;
      border-collapse: collapse;
      font-family: var(--sans);
      font-size: 11px;
    }
    table.cov th, table.cov td {
      text-align: left;
      padding: 6px 8px;
      border-bottom: 1px solid var(--rule);
    }
    table.cov th {
      font-family: var(--mono);
      font-size: 9.5px;
      text-transform: uppercase;
      background: #efe8da;
      color: var(--muted);
    }
    .tag-ok { color: var(--ok); font-weight: 700; font-family: var(--mono); font-size: 10px; }
    .tag-gap { color: var(--muted); font-family: var(--mono); font-size: 10px; }

    footer.colophon {
      margin-top: 28px;
      padding-top: 12px;
      border-top: 2px solid var(--ink);
      font-family: var(--mono);
      font-size: 10px;
      color: var(--muted);
      text-align: center;
      text-transform: uppercase;
    }

    @media (max-width: 780px) {
      .cover { padding: 30px 22px; min-height: auto; }
      .cover-teasers, .cover-stats, .toc-grid, .story-grid { grid-template-columns: 1fr; }
      .page-wrap { padding: 24px 16px; }
    }

    @page {
      size: letter;
      margin: 0.45in;
    }
    @media print {
      .cover { min-height: 9.8in; margin: -0.45in -0.45in 0; padding: 0.65in; }
      .page-wrap { max-width: none; padding: 0; }
      body { background: #fff; }
      a { text-decoration: none; }
      .src-links a { text-decoration: underline; }
    }
  </style>
</head>
<body>
  <!-- COVER PAGE -->
  <section class="cover">
    <div class="cover-top">
      <span>{{ mag.issue_label }}</span>
      <span>Monthly AI Review</span>
      <span>{{ mag.window_start }} – {{ mag.window_end }}</span>
    </div>

    <div class="cover-masthead">
      <div class="cover-kicker">The AI Times · Special Monthly Edition</div>
      <h1 class="cover-title">The AI Times<br/>Magazine</h1>
      <div class="cover-month">{{ mag.month_label }}</div>
      {% if mag.is_current_month %}
        <p style="font-family:var(--mono);font-size:11px;color:#e2878c;margin-top:12px;">
          IN-PROGRESS ISSUE — Month is not yet complete; refresh after month-end for final edition.
        </p>
      {% endif %}
    </div>

    <div>
      <div class="cover-teasers">
        {% for st in mag.defining_stories[:3] %}
          <div>
            <div class="teaser-label">Cover Story 0{{ loop.index }} · {{ st.region }}</div>
            <p class="teaser-headline">{{ st.headline }}</p>
          </div>
        {% endfor %}
      </div>

      <div class="cover-stats">
        <div>
          <div class="stat-num">{{ mag.stats.total_articles }}</div>
          <div class="stat-lbl">Articles Analyzed</div>
        </div>
        <div>
          <div class="stat-num">{{ mag.stats.unique_domains }}</div>
          <div class="stat-lbl">Unique Publications</div>
        </div>
        <div>
          <div class="stat-num">{{ mag.stats.official_lab_posts + mag.stats.engineering_blog_posts }}</div>
          <div class="stat-lbl">Company Blog Posts</div>
        </div>
        <div>
          <div class="stat-num">{{ mag.stats.curated_stories }}</div>
          <div class="stat-lbl">Featured Pieces</div>
        </div>
      </div>
    </div>
  </section>

  <!-- TOC & DATA BRIEF -->
  <div class="page-wrap">
    <div class="chapter-head">
      <div>
        <div class="chapter-num">Contents &amp; Brief</div>
        <h2>{{ mag.month_label }} at a Glance</h2>
      </div>
      <span class="kicker">{{ mag.issue_label }}</span>
    </div>

    <div class="toc-grid">
      <div>
        <ul class="toc-list">
          <li><strong><a href="#ch-defining">01 · The 5 Stories That Defined {{ mag.month_label }}</a></strong><span>{{ mag.defining_stories|length }} stories</span></li>
          <li><strong><a href="#ch-models">02 · Models &amp; Products</a></strong><span>{{ mag.chapters['Models & Products']|length }} stories</span></li>
          <li><strong><a href="#ch-research">03 · Breakthrough Research</a></strong><span>{{ mag.chapters['Research']|length }} stories</span></li>
          <li><strong><a href="#ch-business">04 · Business &amp; Chips</a></strong><span>{{ mag.chapters['Business']|length }} stories</span></li>
          <li><strong><a href="#ch-policy">05 · Policy &amp; Safety</a></strong><span>{{ mag.chapters['Policy']|length }} stories</span></li>
          <li><strong><a href="#ch-world">06 · Around the World</a></strong><span>{{ mag.chapters['Around the World']|length }} stories</span></li>
          <li><strong><a href="#ch-blogs">07 · Inside Company Engineering Blogs</a></strong><span>{{ mag.company_blogs|length }} posts</span></li>
          <li><strong><a href="#ch-timeline">08 · {{ mag.month_label }} Timeline</a></strong><span>{{ mag.timeline|length }} milestones</span></li>
          <li><strong><a href="#ch-coverage">09 · Sources &amp; Coverage Report</a></strong><span>{{ mag.stats.sources_with_data }}/{{ mag.stats.sources_total }} active</span></li>
        </ul>
      </div>

      <div>
        <div class="chapter-num" style="margin-bottom:10px;">Regional Share of Coverage</div>
        {% for rb in mag.region_breakdown[:7] %}
          <div class="bar-row">
            <div class="bar-meta"><span>{{ rb.region }}</span><span style="font-family:var(--mono);color:var(--muted);">{{ rb.count }} ({{ rb.pct }}%)</span></div>
            <div class="bar-track"><div class="bar-fill" style="width:{{ rb.pct }}%"></div></div>
          </div>
        {% endfor %}

        {% if mag.top_companies %}
          <div class="chapter-num" style="margin-top:20px;">Most-Mentioned Labs &amp; Companies</div>
          <div class="chip-row">
            {% for tc in mag.top_companies %}
              <span class="chip">{{ tc.company }} · {{ tc.mentions }}</span>
            {% endfor %}
          </div>
        {% endif %}
      </div>
    </div>
  </div>

  <!-- CHAPTER 1: DEFINING 5 -->
  <div class="page-wrap page-break" id="ch-defining">
    <div class="chapter-head">
      <div>
        <div class="chapter-num">Chapter 01</div>
        <h2>The 5 Stories That Defined {{ mag.month_label }}</h2>
      </div>
      <span class="kicker">Ranked by breadth, quality &amp; impact</span>
    </div>

    {% for st in mag.defining_stories %}
      <article class="defining-card">
        <div class="defining-num">0{{ loop.index }}</div>
        <div>
          <div class="kicker"><b>{{ st.region }}</b> · {{ st.date }} · {{ st.section }} · {{ st.domain_count }} source(s){% if st.hn_points %} · {{ st.hn_points }} HN pts{% endif %}</div>
          <h3><a href="{{ st.primary_url }}" target="_blank" rel="noopener noreferrer">{{ st.headline }}</a></h3>
          <p class="summary">{{ st.summary }}</p>
          <div class="src-links">
            {% for s in st.sources %}
              <a href="{{ s.url }}" target="_blank" rel="noopener noreferrer">{{ s.label }} ↗</a>
            {% endfor %}
          </div>
        </div>
      </article>
    {% endfor %}
  </div>

  <!-- CHAPTERS 2-6 -->
  {% set ch_meta = [
    ("02", "ch-models", "Models & Products"),
    ("03", "ch-research", "Research"),
    ("04", "ch-business", "Business"),
    ("05", "ch-policy", "Policy"),
    ("06", "ch-world", "Around the World")
  ] %}
  {% for num, cid, sec_name in ch_meta %}
    {% set items = mag.chapters.get(sec_name, []) %}
    {% if items %}
      <div class="page-wrap page-break" id="{{ cid }}">
        <div class="chapter-head">
          <div>
            <div class="chapter-num">Chapter {{ num }}</div>
            <h2>{{ sec_name }}</h2>
          </div>
          <span class="kicker">{{ items|length }} curated pieces</span>
        </div>
        <div class="story-grid">
          {% for st in items %}
            <article class="story-card">
              <div class="kicker"><b>{{ st.region }}</b> · {{ st.date }}{% if st.hn_points %} · {{ st.hn_points }} HN pts{% endif %}</div>
              <h3><a href="{{ st.primary_url }}" target="_blank" rel="noopener noreferrer">{{ st.headline }}</a></h3>
              <p class="summary">{{ st.summary }}</p>
              <div class="src-links">
                {% for s in st.sources[:3] %}
                  <a href="{{ s.url }}" target="_blank" rel="noopener noreferrer">{{ s.label }} ↗</a>
                {% endfor %}
              </div>
            </article>
          {% endfor %}
        </div>
      </div>
    {% endif %}
  {% endfor %}

  <!-- CHAPTER 7: COMPANY ENGINEERING BLOGS -->
  {% if mag.company_blogs %}
  <div class="page-wrap page-break" id="ch-blogs">
    <div class="chapter-head">
      <div>
        <div class="chapter-num">Chapter 07</div>
        <h2>Inside Company Engineering Blogs</h2>
      </div>
      <span class="kicker">Direct from official labs &amp; engineering teams</span>
    </div>
    <div class="story-grid">
      {% for b in mag.company_blogs %}
        <article class="story-card">
          <div class="kicker"><b>{{ b.company }}</b> · {{ b.date }}{% if b.hn_points %} · {{ b.hn_points }} HN pts{% endif %}</div>
          <h3><a href="{{ b.url }}" target="_blank" rel="noopener noreferrer">{{ b.title }}</a></h3>
          <p class="summary">{{ b.summary }}</p>
          <div class="src-links"><a href="{{ b.url }}" target="_blank" rel="noopener noreferrer">{{ b.source_name }} ↗</a></div>
        </article>
      {% endfor %}
    </div>
  </div>
  {% endif %}

  <!-- CHAPTER 8: TIMELINE -->
  <div class="page-wrap page-break" id="ch-timeline">
    <div class="chapter-head">
      <div>
        <div class="chapter-num">Chapter 08</div>
        <h2>{{ mag.month_label }} Timeline</h2>
      </div>
      <span class="kicker">Key milestones in chronological order</span>
    </div>
    <div class="timeline">
      {% for t in mag.timeline %}
        <div class="tl-item">
          <div class="tl-date">{{ t.date }} · {{ t.section }} · {{ t.region }}</div>
          <div class="tl-title"><a href="{{ t.url }}" target="_blank" rel="noopener noreferrer">{{ t.headline }}</a></div>
        </div>
      {% endfor %}
    </div>
  </div>

  <!-- BACK PAGE: COVERAGE REPORT -->
  <div class="page-wrap page-break" id="ch-coverage">
    <div class="chapter-head">
      <div>
        <div class="chapter-num">Back Page · Transparency</div>
        <h2>Sources &amp; Coverage Report</h2>
      </div>
      <span class="kicker">{{ mag.stats.sources_with_data }}/{{ mag.stats.sources_total }} sources contributed</span>
    </div>
    <p class="summary">Every headline, date, statistic, and hyperlink in this magazine derives directly from retrieved public sources stored in The AI Times database. Rolling RSS feeds and GDELT DOC 2.0 (~90-day API window) are marked honestly when they did not reach this month.</p>
    <table class="cov">
      <thead>
        <tr><th>Source</th><th>Category</th><th>Status</th><th>Articles in Month</th><th>Notes</th></tr>
      </thead>
      <tbody>
        {% for src in mag.source_coverage %}
          <tr>
            <td><strong>{{ src.name }}</strong></td>
            <td>{{ src.category }}</td>
            <td><span class="{{ 'tag-ok' if src.status == 'covered' else 'tag-gap' }}">{{ src.status|upper }}</span></td>
            <td style="font-family:var(--mono);">{{ src.count }}</td>
            <td>{{ src.note }}</td>
          </tr>
        {% endfor %}
      </tbody>
    </table>

    <footer class="colophon">
      The AI Times Magazine · {{ mag.issue_label }} · {{ mag.month_label }} · Generated {{ mag.generated_at }}
    </footer>
  </div>
</body>
</html>
"""

_env = Environment(autoescape=select_autoescape(["html", "xml"]))
_mag_tmpl = _env.from_string(MAGAZINE_TEMPLATE)


def render_magazine_html(magazine: dict[str, Any]) -> str:
    return _mag_tmpl.render(mag=magazine)


def render_magazine_pdf(magazine: dict[str, Any]) -> bytes:
    chrome = find_chrome_binary()
    if not chrome:
        raise RuntimeError(
            "Chrome/Chromium binary not found for PDF export. Set CHROME_BIN in .env or install chromium."
        )
    html_content = render_magazine_html(magazine)
    with tempfile.TemporaryDirectory(prefix="ai_times_mag_") as tmpdir:
        tmp = Path(tmpdir)
        html_file = tmp / "magazine.html"
        pdf_file = tmp / "magazine.pdf"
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
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if proc.returncode != 0 or not pdf_file.exists():
            cmd[1] = "--headless"
            proc2 = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            if proc2.returncode != 0 or not pdf_file.exists():
                raise RuntimeError(
                    f"Magazine PDF export failed: {proc2.stderr[:300] or proc.stderr[:300]}"
                )
        return pdf_file.read_bytes()
