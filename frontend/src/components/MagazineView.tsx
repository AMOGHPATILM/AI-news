import React, { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  Calendar,
  Download,
  ExternalLink,
  FileText,
  RefreshCw,
} from "lucide-react";
import { fetchMagazineIssue, fetchMagazineMonths } from "../api";
import type {
  CompanyBlogPost,
  MagazineIssue,
  MagazineMonthOption,
} from "../types";

interface MagazineViewProps {
  onOpenArticle: (article: CompanyBlogPost) => void;
}

const CHAPTER_ORDER = [
  ["02", "Models & Products"],
  ["03", "Research"],
  ["04", "Business"],
  ["05", "Policy"],
  ["06", "Around the World"],
] as const;

export const MagazineView: React.FC<MagazineViewProps> = ({ onOpenArticle }) => {
  const [months, setMonths] = useState<MagazineMonthOption[]>([]);
  const [selectedMonth, setSelectedMonth] = useState<string>("2026-11");
  const [customInput, setCustomInput] = useState<string>("2026-11");
  const [mag, setMag] = useState<MagazineIssue | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadIssue = useCallback(async (ym: string, refresh = false) => {
    try {
      setError(null);
      if (refresh) setRefreshing(true);
      else setLoading(true);
      const data = await fetchMagazineIssue(ym, refresh);
      setMag(data);
      setMonths(data.available_months || []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load magazine issue");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await fetchMagazineMonths();
        if (!active) return;
        setMonths(res.months);
        // Default to the latest COMPLETED month (e.g. Nov 2026 when in Dec 2026).
        const curYm = new Date().toISOString().slice(0, 7);
        const preferred =
          res.months.find((m) => m.year_month < curYm)?.year_month ||
          res.months[0]?.year_month ||
          curYm;
        setSelectedMonth(preferred);
        setCustomInput(preferred);
        await loadIssue(preferred, false);
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : "Could not list months");
      }
    })();
    return () => {
      active = false;
    };
  }, [loadIssue]);

  const openReaderItem = (item: {
    article_id: number;
    headline?: string;
    title?: string;
    summary?: string;
    date?: string;
    region?: string;
    company?: string;
    source_name?: string;
    url?: string;
    primary_url?: string;
    hn_points?: number;
  }) => {
    const url = item.primary_url || item.url || "#";
    let domain = "source";
    try {
      domain = new URL(url).hostname.replace(/^www\./, "");
    } catch {
      // ignore invalid URL
    }
    onOpenArticle({
      id: item.article_id,
      source_id: "magazine",
      source_name: item.source_name || item.company || domain,
      source_domain: domain,
      company: item.company || item.region || "Global",
      url,
      title: item.headline || item.title || "",
      raw_summary: item.summary || "",
      author: "",
      published_at: item.date || "",
      region: item.region || "Global",
      hn_points: item.hn_points || 0,
      reader_status: null,
    });
  };

  return (
    <div className="mt-6 space-y-6">
      {/* Issue selector bar */}
      <div className="border border-ink bg-card p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Calendar className="h-4 w-4 text-crimson" />
            <span className="font-mono text-xs font-bold uppercase tracking-wider text-ink">
              Monthly Magazine Shelf
            </span>
            <input
              type="month"
              value={customInput}
              max={new Date().toISOString().slice(0, 7)}
              onChange={(e) => setCustomInput(e.target.value)}
              className="border border-rule bg-paper px-2 py-1 font-mono text-xs text-ink"
            />
            <button
              type="button"
              disabled={loading || refreshing}
              onClick={() => {
                setSelectedMonth(customInput);
                loadIssue(customInput, false);
              }}
              className="border border-ink bg-crimson px-3 py-1 font-sans text-xs font-semibold text-white hover:bg-crimson/90 disabled:opacity-50"
            >
              Open Issue
            </button>
            <button
              type="button"
              disabled={loading || refreshing}
              onClick={() => loadIssue(selectedMonth, true)}
              className="inline-flex items-center gap-1 border border-rule bg-paper px-2.5 py-1 font-sans text-xs font-medium text-ink hover:border-ink disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${refreshing ? "animate-spin" : ""}`} />
              Refresh Month
            </button>
          </div>

          {mag && (
            <div className="flex flex-wrap items-center gap-1.5">
              <a
                href={`/api/magazine/${mag.year_month}/export/html`}
                className="inline-flex items-center gap-1 border border-rule bg-paper px-2.5 py-1 font-sans text-xs font-semibold text-ink hover:border-ink"
              >
                <Download className="h-3.5 w-3.5" /> Magazine HTML
              </a>
              <a
                href={`/api/magazine/${mag.year_month}/export/pdf`}
                className="inline-flex items-center gap-1 border border-ink bg-ink px-2.5 py-1 font-sans text-xs font-semibold text-paper hover:bg-ink/90"
              >
                <FileText className="h-3.5 w-3.5" /> Magazine PDF
              </a>
            </div>
          )}
        </div>

        {months.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {months.map((m) => {
              const active = m.year_month === selectedMonth;
              return (
                <button
                  key={m.year_month}
                  type="button"
                  disabled={loading || refreshing}
                  onClick={() => {
                    setSelectedMonth(m.year_month);
                    setCustomInput(m.year_month);
                    loadIssue(m.year_month, false);
                  }}
                  className={[
                    "border px-2.5 py-1 font-mono text-[10.5px] transition-colors disabled:opacity-50",
                    active
                      ? "border-crimson bg-crimson text-white font-bold"
                      : "border-rule bg-paper text-ink-soft hover:border-ink",
                  ].join(" ")}
                >
                  {m.label.replace(" 20", " '")} <span className="opacity-70">({m.article_count})</span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {error && (
        <div className="border border-crimson bg-crimson/5 px-4 py-2.5 text-xs text-crimson">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-20 text-center font-serif text-lg text-muted">
          Typesetting monthly magazine issue…
        </div>
      ) : !mag ? null : (
        <div className="space-y-8">
          {/* Editorial Cover Card */}
          <section className="bg-[#141312] text-[#faf7f0] border-b-[6px] border-crimson p-6 sm:p-10 shadow-lg">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/20 pb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-[#c9a45c]">
              <span>{mag.issue_label}</span>
              <span>Monthly AI Review</span>
              <span>
                {mag.window_start} → {mag.window_end}
              </span>
            </div>

            <div className="mt-6">
              <div className="font-mono text-[11px] uppercase tracking-[0.2em] text-[#e2878c]">
                The AI Times · Special Monthly Edition
              </div>
              <h2 className="mt-2 font-display text-4xl sm:text-6xl font-black tracking-tight leading-[1.0]">
                {mag.month_label}
              </h2>
              {mag.is_current_month && (
                <p className="mt-2 font-mono text-xs text-[#e2878c]">
                  In-progress issue — month is not complete yet; refresh after month-end for final print PDF.
                </p>
              )}
            </div>

            <div className="mt-7 grid grid-cols-1 md:grid-cols-3 gap-5 border-t border-white/20 pt-5">
              {mag.defining_stories.slice(0, 3).map((st, idx) => (
                <button
                  key={st.cluster_key}
                  type="button"
                  onClick={() => openReaderItem(st)}
                  className="text-left group"
                >
                  <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-[#c9a45c]">
                    Cover Story 0{idx + 1} · {st.region}
                  </div>
                  <p className="mt-1 font-display text-base sm:text-lg leading-snug text-white group-hover:underline">
                    {st.headline}
                  </p>
                </button>
              ))}
            </div>

            <div className="mt-7 grid grid-cols-2 sm:grid-cols-4 gap-4 border-t border-white/20 pt-5 font-mono">
              <div>
                <div className="text-2xl sm:text-3xl font-bold text-white">
                  {mag.stats.total_articles}
                </div>
                <div className="text-[10px] uppercase tracking-wider text-white/65">
                  Articles Analyzed
                </div>
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-bold text-white">
                  {mag.stats.unique_domains}
                </div>
                <div className="text-[10px] uppercase tracking-wider text-white/65">
                  Unique Publications
                </div>
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-bold text-white">
                  {mag.stats.official_lab_posts + mag.stats.engineering_blog_posts}
                </div>
                <div className="text-[10px] uppercase tracking-wider text-white/65">
                  Company Blog Posts
                </div>
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-bold text-white">
                  {mag.stats.sources_with_data}/{mag.stats.sources_total}
                </div>
                <div className="text-[10px] uppercase tracking-wider text-white/65">
                  Active Sources
                </div>
              </div>
            </div>
          </section>

          {/* Month in Numbers: Regional Share + Top Companies */}
          <section className="grid grid-cols-1 lg:grid-cols-2 gap-6 border border-rule bg-card p-5">
            <div>
              <h3 className="font-mono text-xs font-bold uppercase tracking-[0.12em] text-crimson mb-3">
                Regional Share of Coverage
              </h3>
              <div className="space-y-2.5">
                {mag.region_breakdown.slice(0, 7).map((rb) => (
                  <div key={rb.region} className="text-xs">
                    <div className="flex justify-between mb-1 font-sans">
                      <span className="font-medium text-ink">{rb.region}</span>
                      <span className="font-mono text-muted">
                        {rb.count} ({rb.pct}%)
                      </span>
                    </div>
                    <div className="h-2 bg-rule/60">
                      <div className="h-full bg-crimson" style={{ width: `${rb.pct}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h3 className="font-mono text-xs font-bold uppercase tracking-[0.12em] text-crimson mb-3">
                Most-Mentioned Labs &amp; Companies
              </h3>
              <div className="flex flex-wrap gap-2">
                {mag.top_companies.map((tc) => (
                  <span
                    key={tc.company}
                    className="border border-rule bg-paper px-3 py-1.5 font-mono text-xs text-ink"
                  >
                    <strong>{tc.company}</strong> · {tc.mentions}
                  </span>
                ))}
              </div>
              <p className="mt-4 font-serif text-sm text-ink-soft leading-relaxed">
                All numbers, headlines, and highlights in this {mag.month_label} issue are computed
                directly from verified public sources saved in your database. Export the full
                multi-page <strong>Magazine PDF</strong> above for a print-ready cover-to-back-page
                edition.
              </p>
            </div>
          </section>

          {/* Chapter 01: The 5 Defining Stories */}
          <section>
            <div className="broadsheet-rule-top py-2 mb-5 flex items-baseline justify-between">
              <h3 className="font-display text-2xl font-bold text-ink">
                <span className="mr-2 font-mono text-xs uppercase tracking-widest text-crimson">
                  01
                </span>
                The 5 Stories That Defined {mag.month_label}
              </h3>
            </div>
            <div className="divide-y divide-rule">
              {mag.defining_stories.map((st, idx) => (
                <article
                  key={st.cluster_key}
                  className="grid grid-cols-[44px_1fr] gap-4 py-5 first:pt-0"
                >
                  <div className="font-display text-4xl font-black text-crimson leading-none">
                    0{idx + 1}
                  </div>
                  <div>
                    <div className="font-mono text-[10px] uppercase tracking-wider text-muted">
                      <span className="font-bold text-crimson">{st.region}</span> · {st.date} ·{" "}
                      {st.section} · {st.domain_count} source(s)
                      {st.hn_points ? ` · ${st.hn_points} HN pts` : ""}
                    </div>
                    <h4 className="mt-1 font-display text-xl sm:text-2xl font-bold leading-snug text-ink">
                      <button
                        type="button"
                        onClick={() => openReaderItem(st)}
                        className="text-left hover:text-crimson hover:underline"
                      >
                        {st.headline}
                      </button>
                    </h4>
                    <p className="mt-2 font-serif text-[15px] leading-relaxed text-ink-soft">
                      {st.summary}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
                      <button
                        type="button"
                        onClick={() => openReaderItem(st)}
                        className="inline-flex items-center gap-1 font-mono text-[10.5px] font-semibold uppercase text-crimson hover:underline"
                      >
                        <BookOpen className="h-3 w-3" /> Read here
                      </button>
                      {st.sources.slice(0, 3).map((s) => (
                        <a
                          key={s.url}
                          href={s.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-0.5 text-muted underline decoration-rule hover:text-ink"
                        >
                          {s.label} <ExternalLink className="h-2.5 w-2.5" />
                        </a>
                      ))}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          </section>

          {/* Chapters 02-06 */}
          {CHAPTER_ORDER.map(([num, ch]) => {
            const list = mag.chapters[ch] || [];
            if (!list.length) return null;
            return (
              <section key={ch}>
                <div className="broadsheet-rule-top py-2 mb-4 flex items-baseline justify-between">
                  <h3 className="font-display text-xl font-bold text-ink">
                    <span className="mr-2 font-mono text-xs uppercase tracking-widest text-crimson">
                      {num}
                    </span>
                    {ch}
                  </h3>
                  <span className="font-mono text-[11px] text-muted">{list.length} pieces</span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-7 gap-y-5">
                  {list.map((st) => (
                    <article
                      key={st.cluster_key}
                      className="flex flex-col justify-between border-b border-rule pb-4"
                    >
                      <div>
                        <div className="font-mono text-[10px] uppercase text-muted">
                          <span className="font-bold text-crimson">{st.region}</span> · {st.date}
                          {st.hn_points ? ` · ${st.hn_points} HN` : ""}
                        </div>
                        <h4 className="mt-1 font-display text-[1.1rem] font-bold leading-snug text-ink">
                          <button
                            type="button"
                            onClick={() => openReaderItem(st)}
                            className="text-left hover:text-crimson hover:underline"
                          >
                            {st.headline}
                          </button>
                        </h4>
                        <p className="mt-1.5 font-serif text-[13.5px] leading-relaxed text-ink-soft">
                          {st.summary}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => openReaderItem(st)}
                        className="mt-2 self-start inline-flex items-center gap-1 font-mono text-[10px] font-semibold uppercase text-crimson hover:underline"
                      >
                        <BookOpen className="h-3 w-3" /> Read here
                      </button>
                    </article>
                  ))}
                </div>
              </section>
            );
          })}

          {/* Chapter 07: Company Engineering Blogs */}
          {mag.company_blogs.length > 0 && (
            <section>
              <div className="broadsheet-rule-top py-2 mb-4 flex items-baseline justify-between">
                <h3 className="font-display text-xl font-bold text-ink">
                  <span className="mr-2 font-mono text-xs uppercase tracking-widest text-crimson">
                    07
                  </span>
                  Inside Company Engineering Blogs
                </h3>
                <span className="font-mono text-[11px] text-muted">
                  {mag.company_blogs.length} official posts
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-7 gap-y-5">
                {mag.company_blogs.map((b) => (
                  <article
                    key={b.article_id}
                    className="flex flex-col justify-between border-b border-rule pb-4"
                  >
                    <div>
                      <div className="font-mono text-[10px] uppercase text-muted">
                        <span className="font-bold text-crimson">{b.company}</span> · {b.date}
                      </div>
                      <h4 className="mt-1 font-display text-[1.08rem] font-bold leading-snug text-ink">
                        <button
                          type="button"
                          onClick={() => openReaderItem(b)}
                          className="text-left hover:text-crimson hover:underline"
                        >
                          {b.title}
                        </button>
                      </h4>
                      <p className="mt-1.5 font-serif text-[13.5px] leading-relaxed text-ink-soft line-clamp-3">
                        {b.summary}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => openReaderItem(b)}
                      className="mt-2 self-start inline-flex items-center gap-1 font-mono text-[10px] font-semibold uppercase text-crimson hover:underline"
                    >
                      <BookOpen className="h-3 w-3" /> Read full post
                    </button>
                  </article>
                ))}
              </div>
            </section>
          )}

          {/* Chapter 08: Month Timeline */}
          <section className="border border-rule bg-card p-5">
            <h3 className="font-display text-xl font-bold text-ink mb-4">
              <span className="mr-2 font-mono text-xs uppercase tracking-widest text-crimson">
                08
              </span>
              {mag.month_label} Timeline
            </h3>
            <div className="border-l-2 border-crimson pl-5 space-y-3.5">
              {mag.timeline.map((t) => (
                <div key={`${t.date}-${t.article_id}`}>
                  <div className="font-mono text-[10px] uppercase text-crimson font-bold">
                    {t.date} · {t.section} · {t.region}
                  </div>
                  <button
                    type="button"
                    onClick={() => openReaderItem(t)}
                    className="text-left font-display text-base font-bold text-ink hover:text-crimson hover:underline"
                  >
                    {t.headline}
                  </button>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  );
};
