import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Calendar,
  Download,
  ExternalLink,
  FileText,
  RefreshCw,
} from "lucide-react";
import {
  extractDomain,
  fetchMagazineIssue,
  fetchMagazineMonths,
  safeHttpUrl,
} from "../api";
import type {
  MagazineBlogItem,
  MagazineIssue,
  MagazineMonthOption,
  MagazineStory,
  MagazineTimelineItem,
  ReaderAlternateSource,
  ReaderTarget,
} from "../types";

export interface MagazineMetaInfo {
  yearMonth: string;
  monthLabel: string;
  issueLabel: string;
  isCurrentMonth: boolean;
}

interface MagazineViewProps {
  onOpenReader: (target: ReaderTarget) => void;
  onMonthChange?: (info: MagazineMetaInfo) => void;
}

const CHAPTER_ORDER = [
  ["02", "Models & Products"],
  ["03", "Research"],
  ["04", "Business"],
  ["05", "Policy"],
  ["06", "Around the World"],
] as const;

function isAbortError(err: unknown): boolean {
  return (
    (err instanceof DOMException && err.name === "AbortError") ||
    (err instanceof Error && err.name === "AbortError")
  );
}

function storyAlternates(st: MagazineStory): ReaderAlternateSource[] {
  if (st.alternate_sources?.length) {
    return st.alternate_sources.map((a) => ({
      article_id: a.article_id,
      id: a.article_id,
      source_id: a.source_id || "",
      source_name: a.source_name || extractDomain(a.url),
      source_domain: extractDomain(a.url),
      url: a.url,
      is_primary: a.is_primary,
      reader_status: a.reader_status,
    }));
  }
  return (st.sources || []).map((s, idx) => ({
    article_id: s.article_id,
    id: s.article_id,
    source_id: s.source_id || "",
    source_name: s.label || extractDomain(s.url),
    source_domain: extractDomain(s.url),
    url: s.url,
    published_at: s.published_at,
    is_primary: idx === 0,
  }));
}

function slugId(label: string): string {
  return `mag-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
}

export const MagazineView: React.FC<MagazineViewProps> = ({
  onOpenReader,
  onMonthChange,
}) => {
  const [months, setMonths] = useState<MagazineMonthOption[]>([]);
  const [selectedMonth, setSelectedMonth] = useState<string>("");
  const [customInput, setCustomInput] = useState<string>("");
  const [mag, setMag] = useState<MagazineIssue | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const reqSeqRef = useRef(0);

  const loadIssue = useCallback(
    async (ym: string, refresh = false) => {
      if (!ym) return;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      const seq = ++reqSeqRef.current;

      try {
        setError(null);
        if (refresh) setRefreshing(true);
        else setLoading(true);
        const data = await fetchMagazineIssue(ym, refresh, controller.signal);
        if (seq !== reqSeqRef.current || controller.signal.aborted) return;
        setMag(data);
        setMonths(data.available_months || []);
        onMonthChange?.({
          yearMonth: data.year_month,
          monthLabel: data.month_label,
          issueLabel: data.issue_label,
          isCurrentMonth: data.is_current_month,
        });
      } catch (e) {
        if (seq !== reqSeqRef.current || isAbortError(e)) return;
        setError(e instanceof Error ? e.message : "Failed to load magazine issue");
      } finally {
        if (seq === reqSeqRef.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [onMonthChange]
  );

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    (async () => {
      try {
        const res = await fetchMagazineMonths(controller.signal);
        if (!active || controller.signal.aborted) return;
        setMonths(res.months);
        // Default to the latest completed month if available, else newest month.
        const curYm = new Date().toISOString().slice(0, 7);
        const preferred =
          res.months.find((m) => m.year_month < curYm)?.year_month ||
          res.months[0]?.year_month ||
          curYm;
        setSelectedMonth(preferred);
        setCustomInput(preferred);
        await loadIssue(preferred, false);
      } catch (e) {
        if (active && !isAbortError(e)) {
          setError(e instanceof Error ? e.message : "Could not list available months");
          setLoading(false);
        }
      }
    })();
    return () => {
      active = false;
      controller.abort();
      abortRef.current?.abort();
    };
  }, [loadIssue]);

  const openStory = (st: MagazineStory) => {
    const alts = storyAlternates(st);
    const primarySource = st.sources?.[0];
    onOpenReader({
      clusterId: st.cluster_id ?? null,
      articleId: st.article_id,
      title: st.headline,
      sourceId: primarySource?.source_id || "",
      sourceName: primarySource?.label || extractDomain(st.primary_url),
      sourceDomain: extractDomain(st.primary_url),
      company: null,
      region: st.region || "Global",
      url: st.primary_url,
      publishedAt: st.date,
      summary: st.summary,
      isOfficialBlog: st.is_official_blog === true,
      alternateSources: alts,
    });
  };

  const openBlogItem = (b: MagazineBlogItem) => {
    onOpenReader({
      clusterId: b.cluster_id ?? null,
      articleId: b.article_id,
      title: b.title,
      sourceId: "",
      sourceName: b.source_name || b.company,
      sourceDomain: extractDomain(b.url),
      company: b.company,
      region: "Global",
      url: b.url,
      publishedAt: b.date,
      summary: b.summary,
      isOfficialBlog: true,
      alternateSources: b.alternate_sources?.map((a) => ({
        article_id: a.article_id,
        id: a.article_id,
        source_id: a.source_id || "",
        source_name: a.source_name,
        source_domain: extractDomain(a.url),
        url: a.url,
        is_primary: a.is_primary,
        reader_status: a.reader_status,
      })),
    });
  };

  const openTimelineItem = (t: MagazineTimelineItem) => {
    const domain = extractDomain(t.url);
    onOpenReader({
      clusterId: t.cluster_id ?? null,
      articleId: t.article_id,
      title: t.headline,
      sourceId: "",
      sourceName: domain,
      sourceDomain: domain,
      company: null,
      region: t.region || "Global",
      url: t.url,
      publishedAt: t.date,
      isOfficialBlog: t.is_official_blog === true,
      alternateSources: t.alternate_sources?.map((a) => ({
        article_id: a.article_id,
        id: a.article_id,
        source_id: a.source_id || "",
        source_name: a.source_name,
        source_domain: extractDomain(a.url),
        url: a.url,
        is_primary: a.is_primary,
        reader_status: a.reader_status,
      })),
    });
  };

  const jumpTo = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const tocItems: { id: string; label: string }[] = mag
    ? [
        { id: "mag-cover", label: "Cover" },
        { id: "mag-numbers", label: "By the Numbers" },
        { id: "mag-defining", label: "01 Defining" },
        ...CHAPTER_ORDER.filter(([, ch]) => (mag.chapters[ch] || []).length > 0).map(
          ([num, ch]) => ({
            id: slugId(ch),
            label: `${num} ${ch.split(" ")[0]}`,
          })
        ),
        ...(mag.company_blogs.length > 0 ? [{ id: "mag-blogs", label: "07 Blogs" }] : []),
        { id: "mag-timeline", label: "08 Timeline" },
      ]
    : [];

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
              aria-label="Select magazine month"
            />
            <button
              type="button"
              disabled={loading || refreshing || !customInput}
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
              disabled={loading || refreshing || !selectedMonth}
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
                href={`/api/magazine/${encodeURIComponent(mag.year_month)}/export/html`}
                className="inline-flex items-center gap-1 border border-rule bg-paper px-2.5 py-1 font-sans text-xs font-semibold text-ink hover:border-ink"
              >
                <Download className="h-3.5 w-3.5" /> Magazine HTML
              </a>
              <a
                href={`/api/magazine/${encodeURIComponent(mag.year_month)}/export/pdf`}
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
                    "border px-2.5 py-1 font-mono text-[11px] transition-colors disabled:opacity-50",
                    active
                      ? "border-crimson bg-crimson text-white font-bold"
                      : "border-rule bg-paper text-ink-soft hover:border-ink",
                  ].join(" ")}
                >
                  {m.label.replace(" 20", " '")}{" "}
                  <span className={active ? "opacity-85" : "text-muted"}>
                    ({m.article_count})
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {error && (
        <div role="alert" className="border border-crimson bg-crimson/5 px-4 py-2.5 text-xs text-crimson">
          {error}
        </div>
      )}

      {loading ? (
        <div className="space-y-6 animate-pulse" aria-busy="true">
          <div className="h-72 w-full bg-[#1f1d1a] p-8 flex flex-col justify-between">
            <div className="h-3 w-1/3 bg-white/15" />
            <div className="space-y-3">
              <div className="h-10 w-2/3 bg-white/15" />
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-4">
                <div className="h-12 bg-white/10" />
                <div className="h-12 bg-white/10" />
                <div className="h-12 bg-white/10" />
              </div>
            </div>
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="h-44 bg-[#e7dfd0]" />
            <div className="h-44 bg-[#e7dfd0]" />
          </div>
        </div>
      ) : !mag ? null : (
        <div className="space-y-8">
          {/* Chapter Jump Strip / Table of Contents */}
          <nav
            aria-label="Magazine chapters"
            className="no-scrollbar sticky top-[47px] z-20 flex items-center gap-1.5 overflow-x-auto border border-rule bg-paper/95 px-3 py-2 backdrop-blur-sm shadow-sm"
          >
            <span className="shrink-0 pr-2 font-mono text-[11px] font-bold uppercase tracking-wider text-crimson">
              Contents
            </span>
            {tocItems.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => jumpTo(item.id)}
                className="shrink-0 border border-rule bg-card px-2.5 py-1 font-mono text-[11px] text-ink-soft hover:border-ink hover:text-ink transition-colors"
              >
                {item.label}
              </button>
            ))}
          </nav>

          {/* Editorial Cover Card */}
          <section
            id="mag-cover"
            className="scroll-mt-28 bg-[#141312] text-[#faf7f0] border-b-[6px] border-crimson p-6 sm:p-10 shadow-lg"
          >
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
                  onClick={() => openStory(st)}
                  className="text-left group flex flex-col justify-between border border-white/10 bg-white/[0.03] p-4 hover:border-[#c9a45c]/60 transition-colors"
                >
                  <div>
                    <div className="font-mono text-[11px] uppercase tracking-[0.1em] text-[#c9a45c]">
                      Cover Story 0{idx + 1} · {st.region}
                    </div>
                    <p className="mt-1.5 font-display text-base sm:text-lg leading-snug text-white group-hover:underline">
                      {st.headline}
                    </p>
                  </div>
                  <div className="mt-3 inline-flex items-center gap-1 font-mono text-[11px] uppercase tracking-wider text-[#e2878c] group-hover:text-white">
                    Read story <ArrowRight className="h-3 w-3" />
                  </div>
                </button>
              ))}
            </div>

            <div className="mt-7 grid grid-cols-2 sm:grid-cols-4 gap-4 border-t border-white/20 pt-5 font-mono">
              <div>
                <div className="text-2xl sm:text-3xl font-bold text-white">
                  {mag.stats.total_articles}
                </div>
                <div className="text-[11px] uppercase tracking-wider text-white/70">
                  Articles Analyzed
                </div>
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-bold text-white">
                  {mag.stats.unique_domains}
                </div>
                <div className="text-[11px] uppercase tracking-wider text-white/70">
                  Unique Publications
                </div>
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-bold text-white">
                  {mag.stats.official_lab_posts + mag.stats.engineering_blog_posts}
                </div>
                <div className="text-[11px] uppercase tracking-wider text-white/70">
                  Company Blog Posts
                </div>
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-bold text-white">
                  {mag.stats.sources_with_data}/{mag.stats.sources_total}
                </div>
                <div className="text-[11px] uppercase tracking-wider text-white/70">
                  Active Sources
                </div>
              </div>
            </div>
          </section>

          {/* Month in Numbers: Regional Share + Top Companies */}
          <section
            id="mag-numbers"
            className="scroll-mt-28 grid grid-cols-1 lg:grid-cols-2 gap-6 border border-rule bg-card p-5"
          >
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
          <section id="mag-defining" className="scroll-mt-28">
            <div className="broadsheet-rule-top py-2 mb-5 flex items-baseline justify-between">
              <h3 className="font-display text-2xl font-bold text-ink">
                <span className="mr-2 font-mono text-xs uppercase tracking-widest text-crimson">
                  01
                </span>
                The 5 Stories That Defined {mag.month_label}
              </h3>
            </div>
            <div className="divide-y divide-rule">
              {mag.defining_stories.map((st, idx) => {
                const altCount = Math.max(
                  (st.alternate_sources?.length || st.sources?.length || 1) - 1,
                  0
                );
                return (
                  <article
                    key={st.cluster_key}
                    className="grid grid-cols-[44px_1fr] gap-4 py-5 first:pt-0"
                  >
                    <div className="font-display text-4xl font-black text-crimson leading-none">
                      0{idx + 1}
                    </div>
                    <div>
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11px] uppercase tracking-wider text-muted">
                        <span className="font-bold text-crimson">{st.region}</span>
                        <span>· {st.date}</span>
                        <span>· {st.section}</span>
                        <span>· {st.domain_count} {st.domain_count === 1 ? "source" : "sources"}</span>
                        {st.hn_points ? <span>· {st.hn_points} HN pts</span> : null}
                      </div>
                      <h4 className="mt-1 font-display text-xl sm:text-2xl font-bold leading-snug text-ink">
                        <button
                          type="button"
                          onClick={() => openStory(st)}
                          className="text-left hover:text-crimson hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson"
                        >
                          {st.headline}
                        </button>
                      </h4>
                      <p className="mt-2 font-serif text-[15px] leading-relaxed text-ink-soft">
                        {st.summary}
                      </p>
                      <div className="mt-3 flex flex-wrap items-center gap-3 text-xs">
                        <button
                          type="button"
                          onClick={() => openStory(st)}
                          className="inline-flex items-center gap-1 border border-crimson/40 bg-crimson/5 px-2.5 py-1 font-mono text-[11px] font-semibold uppercase text-crimson hover:bg-crimson hover:text-white transition-colors"
                        >
                          <BookOpen className="h-3 w-3" /> Read here
                          {altCount > 0 ? ` (+${altCount} alt)` : ""}
                        </button>
                        {st.sources.slice(0, 3).map((s) => {
                          const safeUrl = safeHttpUrl(s.url);
                          if (!safeUrl) return null;
                          return (
                            <a
                              key={s.article_id ?? s.url}
                              href={safeUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-0.5 text-muted underline decoration-rule hover:text-ink"
                            >
                              {s.label} <ExternalLink className="h-3 w-3" />
                            </a>
                          );
                        })}
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          </section>

          {/* Chapters 02-06 */}
          {CHAPTER_ORDER.map(([num, ch]) => {
            const list = mag.chapters[ch] || [];
            if (!list.length) return null;
            return (
              <section key={ch} id={slugId(ch)} className="scroll-mt-28">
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
                  {list.map((st) => {
                    const altCount = Math.max(
                      (st.alternate_sources?.length || st.sources?.length || 1) - 1,
                      0
                    );
                    return (
                      <article
                        key={st.cluster_key}
                        className="flex flex-col justify-between border-b border-rule pb-4"
                      >
                        <div>
                          <div className="font-mono text-[11px] uppercase text-muted">
                            <span className="font-bold text-crimson">{st.region}</span> · {st.date}
                            {st.hn_points ? ` · ${st.hn_points} HN` : ""}
                            {altCount > 0 ? ` · +${altCount} src` : ""}
                          </div>
                          <h4 className="mt-1 font-display text-[1.1rem] font-bold leading-snug text-ink">
                            <button
                              type="button"
                              onClick={() => openStory(st)}
                              className="text-left hover:text-crimson hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson"
                            >
                              {st.headline}
                            </button>
                          </h4>
                          <p className="mt-1.5 font-serif text-[14px] leading-relaxed text-ink-soft">
                            {st.summary}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => openStory(st)}
                          className="mt-2.5 self-start inline-flex items-center gap-1 border border-crimson/35 bg-crimson/5 px-2 py-0.5 font-mono text-[11px] font-semibold uppercase text-crimson hover:bg-crimson hover:text-white transition-colors"
                        >
                          <BookOpen className="h-3 w-3" /> Read here
                        </button>
                      </article>
                    );
                  })}
                </div>
              </section>
            );
          })}

          {/* Chapter 07: Company Engineering Blogs */}
          {mag.company_blogs.length > 0 && (
            <section id="mag-blogs" className="scroll-mt-28">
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
                      <div className="font-mono text-[11px] uppercase text-muted">
                        <span className="font-bold text-crimson">{b.company}</span> · {b.date}
                      </div>
                      <h4 className="mt-1 font-display text-[1.08rem] font-bold leading-snug text-ink">
                        <button
                          type="button"
                          onClick={() => openBlogItem(b)}
                          className="text-left hover:text-crimson hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson"
                        >
                          {b.title}
                        </button>
                      </h4>
                      <p className="mt-1.5 font-serif text-[14px] leading-relaxed text-ink-soft line-clamp-3">
                        {b.summary}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => openBlogItem(b)}
                      className="mt-2.5 self-start inline-flex items-center gap-1 border border-crimson/35 bg-crimson/5 px-2 py-0.5 font-mono text-[11px] font-semibold uppercase text-crimson hover:bg-crimson hover:text-white transition-colors"
                    >
                      <BookOpen className="h-3 w-3" /> Read full post
                    </button>
                  </article>
                ))}
              </div>
            </section>
          )}

          {/* Chapter 08: Month Timeline */}
          <section id="mag-timeline" className="scroll-mt-28 border border-rule bg-card p-5">
            <h3 className="font-display text-xl font-bold text-ink mb-4">
              <span className="mr-2 font-mono text-xs uppercase tracking-widest text-crimson">
                08
              </span>
              {mag.month_label} Timeline
            </h3>
            <div className="border-l-2 border-crimson pl-5 space-y-3.5">
              {mag.timeline.map((t) => (
                <div key={`${t.date}-${t.article_id}`}>
                  <div className="font-mono text-[11px] uppercase text-crimson font-bold">
                    {t.date} · {t.section} · {t.region}
                  </div>
                  <button
                    type="button"
                    onClick={() => openTimelineItem(t)}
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
