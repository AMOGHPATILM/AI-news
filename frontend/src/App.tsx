import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Archive,
  BookOpen,
  Building2,
  Calendar,
  CheckCircle2,
  Download,
  Edit3,
  Eye,
  FileText,
  Globe,
  RefreshCw,
  Send,
} from "lucide-react";
import {
  buildEdition,
  fetchEdition,
  fetchEditions,
  publishEdition,
  reorderSection,
  updateEditionItem,
} from "./api";
import { ArchiveDrawer } from "./components/ArchiveDrawer";
import { CompanyBlogsSection } from "./components/CompanyBlogsSection";
import { MagazineView } from "./components/MagazineView";
import { ReaderDrawer } from "./components/ReaderDrawer";
import { SourceHealthDrawer } from "./components/SourceHealthDrawer";
import { StoryCard } from "./components/StoryCard";
import {
  SECTION_ORDER,
  type CompanyBlogPost,
  type EditionDetail,
  type EditionSummary,
  type SectionName,
  type Story,
} from "./types";

const RANGE_OPTIONS: number[] = [7, 30, 60];

function monthBounds(ym: string): { start: string; end: string } | null {
  const m = /^(\d{4})-(\d{2})$/.exec(ym);
  if (!m) return null;
  const year = Number(m[1]);
  const month = Number(m[2]); // 1..12
  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const mm = String(month).padStart(2, "0");
  return {
    start: `${year}-${mm}-01`,
    end: `${year}-${mm}-${String(lastDay).padStart(2, "0")}`,
  };
}

export function App() {
  const [edition, setEdition] = useState<EditionDetail | null>(null);
  const [editions, setEditions] = useState<EditionSummary[]>([]);
  const [rangeDays, setRangeDays] = useState<number>(30);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [editMode, setEditMode] = useState(false);
  const [healthOpen, setHealthOpen] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [hiddenOpen, setHiddenOpen] = useState(false);
  const [regionFilter, setRegionFilter] = useState<string>("All");
  const [activeTab, setActiveTab] = useState<"digest" | "blogs" | "magazine">("digest");
  const [readerStory, setReaderStory] = useState<Story | null>(null);
  const [readerArticle, setReaderArticle] = useState<CompanyBlogPost | null>(null);
  const [customOpen, setCustomOpen] = useState(false);
  const [customDays, setCustomDays] = useState<string>("120");
  const [customMonth, setCustomMonth] = useState<string>("2026-01");
  const [customStart, setCustomStart] = useState<string>("2026-01-01");
  const [customEnd, setCustomEnd] = useState<string>("2026-01-31");
  const [dragState, setDragState] = useState<{
    section: SectionName;
    fromIndex: number;
    overIndex: number | null;
  } | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 3500);
  }, []);

  const refreshArchive = useCallback(async () => {
    const res = await fetchEditions();
    setEditions(res.editions);
    return res.editions;
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        setLoading(true);
        const list = await refreshArchive();
        if (!active) return;
        if (list.length > 0) {
          const detail = await fetchEdition(list[0].id);
          if (!active) return;
          setEdition(detail);
          setRangeDays(detail.range_days);
        }
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : "Failed to load editions");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [refreshArchive]);

  const handleSelectEdition = async (id: number) => {
    try {
      setError(null);
      setWorking("Loading edition…");
      const detail = await fetchEdition(id);
      setEdition(detail);
      setRangeDays(detail.range_days);
      setRegionFilter("All");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load edition");
    } finally {
      setWorking(null);
    }
  };

  const handleRangeChange = async (days: number) => {
    setRangeDays(days);
    setCustomOpen(false);
    // Reuse latest relative edition matching that day count (skip explicit-month editions when switching presets).
    const existing = editions.find(
      (ed) => ed.range_days === days && !ed.subtitle.includes("Edition ·")
    );
    if (existing) {
      await handleSelectEdition(existing.id);
    } else if (edition) {
      try {
        setError(null);
        setWorking(`Building ${days}-day edition from local archive…`);
        const built = await buildEdition({ range_days: days, refresh_sources: false });
        setEdition(built);
        await refreshArchive();
        showToast(`Created Issue #${built.issue_number} (${days} days)`);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Build failed");
      } finally {
        setWorking(null);
      }
    }
  };

  const handleBuildCustomDates = async (start: string, end: string) => {
    if (!start || !end) {
      setError("Please select both a start date and an end date.");
      return;
    }
    try {
      setError(null);
      setWorking(`Fetching historical AI news for ${start} → ${end} (Google News, HN, arXiv, archives)…`);
      const built = await buildEdition({
        range_days: 30,
        start_date: start,
        end_date: end,
        refresh_sources: true,
      });
      setEdition(built);
      setRangeDays(built.range_days);
      await refreshArchive();
      setRegionFilter("All");
      setCustomOpen(false);
      showToast(`Built Issue #${built.issue_number}: ${built.subtitle}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Custom date fetch failed");
    } finally {
      setWorking(null);
    }
  };

  const handleBuildCustomDays = async () => {
    const parsed = Math.max(1, Math.min(730, Math.round(Number(customDays) || 30)));
    setRangeDays(parsed);
    try {
      setError(null);
      setWorking(`Fetching last ${parsed} days across date-searchable & archive sources…`);
      const built = await buildEdition({
        range_days: parsed,
        refresh_sources: true,
      });
      setEdition(built);
      await refreshArchive();
      setRegionFilter("All");
      setCustomOpen(false);
      showToast(`Built Issue #${built.issue_number} (last ${parsed} days)`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Custom day range fetch failed");
    } finally {
      setWorking(null);
    }
  };

  const handleRefreshAndBuild = async (refreshSources: boolean) => {
    try {
      setError(null);
      setWorking(
        refreshSources
          ? `Fetching live feeds, HN, arXiv & GDELT (${rangeDays}d)…`
          : `Re-ranking ${rangeDays}-day edition from local DB…`
      );
      const built = await buildEdition({
        range_days: rangeDays,
        refresh_sources: refreshSources,
        edition_id: edition?.range_days === rangeDays && edition.status === "draft" ? edition.id : null,
      });
      setEdition(built);
      await refreshArchive();
      setRegionFilter("All");
      showToast(
        refreshSources
          ? `Refreshed Issue #${built.issue_number} with live sources`
          : `Rebuilt Issue #${built.issue_number}`
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Refresh failed");
    } finally {
      setWorking(null);
    }
  };

  const handlePin = async (story: Story) => {
    if (!edition) return;
    try {
      const updated = await updateEditionItem(edition.id, story.cluster_id, {
        pinned: !story.pinned,
      });
      setEdition(updated);
      showToast(!story.pinned ? "Story pinned to top" : "Story unpinned");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to pin story");
    }
  };

  const handleHide = async (story: Story) => {
    if (!edition) return;
    try {
      const updated = await updateEditionItem(edition.id, story.cluster_id, {
        hidden: !story.hidden,
      });
      setEdition(updated);
      showToast(!story.hidden ? "Story hidden from edition" : "Story restored");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update story visibility");
    }
  };

  const handleChangeSection = async (story: Story, section: SectionName) => {
    if (!edition || story.section === section) return;
    try {
      const updated = await updateEditionItem(edition.id, story.cluster_id, { section });
      setEdition(updated);
      showToast(`Moved story to ${section}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to move story");
    }
  };

  const applySectionOrder = async (section: SectionName, list: Story[]) => {
    if (!edition) return;
    try {
      const updated = await reorderSection(
        edition.id,
        section,
        list.map((s) => s.cluster_id)
      );
      setEdition(updated);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save order");
    }
  };

  const handleMove = async (section: SectionName, index: number, direction: -1 | 1) => {
    if (!edition) return;
    const list = [...(edition.sections[section] || [])];
    const target = index + direction;
    if (target < 0 || target >= list.length) return;
    const [item] = list.splice(index, 1);
    list.splice(target, 0, item);
    await applySectionOrder(section, list);
  };

  const handleDrop = async (section: SectionName, toIndex: number) => {
    if (!edition || !dragState || dragState.section !== section) {
      setDragState(null);
      return;
    }
    const fromIndex = dragState.fromIndex;
    setDragState(null);
    if (fromIndex === toIndex) return;
    const list = [...(edition.sections[section] || [])];
    const [moved] = list.splice(fromIndex, 1);
    list.splice(toIndex, 0, moved);
    await applySectionOrder(section, list);
    showToast(`Reordered ${section}`);
  };

  const handlePublish = async () => {
    if (!edition) return;
    try {
      setWorking("Publishing edition…");
      const pub = await publishEdition(edition.id);
      setEdition(pub);
      await refreshArchive();
      setEditMode(false);
      showToast(`Issue #${pub.issue_number} published`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to publish");
    } finally {
      setWorking(null);
    }
  };

  const worldRegions = useMemo(() => {
    const items = edition?.sections["Around the World"] || [];
    const set = new Set<string>();
    items.forEach((s) => set.add(s.region));
    return ["All", ...Array.from(set).sort()];
  }, [edition]);

  const healthSummary = edition?.source_health?.summary;
  const issueCount =
    (healthSummary?.partial || 0) +
    (healthSummary?.rate_limited || 0) +
    (healthSummary?.failed || 0);

  return (
    <div className="min-h-screen bg-paper text-ink">
      <div className="mx-auto max-w-[1200px] px-4 sm:px-6 lg:px-8 pb-16">
        {/* Broadsheet Masthead */}
        <header className="pt-5 sm:pt-7">
          <div className="double-rule-y py-4 sm:py-5 text-center">
            <div className="mb-1.5 font-mono text-[10px] sm:text-[11px] uppercase tracking-[0.18em] text-crimson">
              Independent · Grounded · Verified Primary Sources
            </div>
            <h1 className="font-display text-4xl sm:text-6xl lg:text-[4.25rem] font-black tracking-[-0.025em] leading-[1.02] text-ink">
              The AI Times
            </h1>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-rule pt-2.5 px-1 font-mono text-[10px] sm:text-[11px] uppercase tracking-[0.06em] text-muted">
              <span>
                {edition ? `Issue #${edition.issue_number}` : "First Edition"}
              </span>
              <span className="text-ink-soft font-medium">
                {edition
                  ? edition.subtitle
                  : `Global AI Digest · Last ${rangeDays} Days`}
              </span>
              <span>
                {edition ? (
                  <span
                    className={[
                      "inline-flex items-center gap-1 border px-2 py-0.5 text-[9.5px] font-bold tracking-[0.12em]",
                      edition.status === "published"
                        ? "border-forest text-forest"
                        : "border-crimson text-crimson",
                    ].join(" ")}
                  >
                    {edition.status === "published" ? (
                      <CheckCircle2 className="h-2.5 w-2.5" />
                    ) : null}
                    {edition.status}
                  </span>
                ) : (
                  "Ready"
                )}
              </span>
            </div>
          </div>
        </header>

        {/* Sticky Editorial Toolbar */}
        <div className="sticky top-0 z-30 -mx-4 sm:-mx-6 lg:-mx-8 border-b border-ink bg-paper/95 px-4 sm:px-6 lg:px-8 py-2.5 backdrop-blur-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            {/* Left group: Time range + Refresh */}
            <div className="flex flex-wrap items-center gap-1.5">
              <div
                className="inline-flex border border-ink bg-card"
                role="group"
                aria-label="Time range"
              >
                {RANGE_OPTIONS.map((d) => (
                  <button
                    key={d}
                    type="button"
                    disabled={!!working}
                    onClick={() => handleRangeChange(d)}
                    className={[
                      "px-2.5 py-1.5 font-mono text-[11px] font-medium transition-colors",
                      rangeDays === d && !customOpen
                        ? "bg-ink text-paper"
                        : "text-ink hover:bg-rule/40",
                    ].join(" ")}
                  >
                    {d}d
                  </button>
                ))}
                <button
                  type="button"
                  disabled={!!working}
                  onClick={() => setCustomOpen((v) => !v)}
                  className={[
                    "inline-flex items-center gap-1 border-l border-ink px-2.5 py-1.5 font-mono text-[11px] font-medium transition-colors",
                    customOpen || !RANGE_OPTIONS.includes(rangeDays)
                      ? "bg-ink text-paper"
                      : "text-ink hover:bg-rule/40",
                  ].join(" ")}
                  title="Pick any number of days, month (e.g. Jan 2026), or exact dates"
                >
                  <Calendar className="h-3 w-3" />
                  <span>Custom</span>
                </button>
              </div>

              <button
                type="button"
                disabled={!!working}
                onClick={() => handleRefreshAndBuild(true)}
                className="inline-flex items-center gap-1.5 border border-ink bg-crimson px-3 py-1.5 font-sans text-xs font-semibold text-white hover:bg-crimson/90 disabled:opacity-50"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${working ? "animate-spin" : ""}`} />
                <span className="hidden sm:inline">Fetch &amp; Build</span>
                <span className="sm:hidden">Fetch</span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab((t) => (t === "blogs" ? "digest" : "blogs"))}
                className={[
                  "inline-flex items-center gap-1.5 border px-2.5 py-1.5 font-sans text-xs font-semibold transition-colors",
                  activeTab === "blogs"
                    ? "border-crimson bg-crimson text-white"
                    : "border-rule bg-card text-ink hover:border-crimson hover:text-crimson",
                ].join(" ")}
              >
                <Building2 className="h-3.5 w-3.5" />
                <span>Company Blogs</span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab((t) => (t === "magazine" ? "digest" : "magazine"))}
                className={[
                  "inline-flex items-center gap-1.5 border px-2.5 py-1.5 font-sans text-xs font-semibold transition-colors",
                  activeTab === "magazine"
                    ? "border-ink bg-ink text-paper"
                    : "border-rule bg-card text-ink hover:border-ink",
                ].join(" ")}
              >
                <BookOpen className="h-3.5 w-3.5" />
                <span>Magazine</span>
              </button>

              {edition && activeTab === "digest" && (
                <button
                  type="button"
                  onClick={() => setEditMode((v) => !v)}
                  className={[
                    "inline-flex items-center gap-1.5 border px-2.5 py-1.5 font-sans text-xs font-semibold transition-colors",
                    editMode
                      ? "border-ink bg-ink text-paper"
                      : "border-rule bg-card text-ink hover:border-ink",
                  ].join(" ")}
                >
                  <Edit3 className="h-3.5 w-3.5" />
                  <span>{editMode ? "Done Editing" : "Edit Desk"}</span>
                </button>
              )}
            </div>

            {/* Right group: Health, Archive, Publish, Exports */}
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => setHealthOpen(true)}
                className={[
                  "inline-flex items-center gap-1.5 border px-2.5 py-1.5 font-mono text-[11px] transition-colors",
                  issueCount > 0
                    ? "border-ochre/60 bg-ochre/10 text-ochre hover:border-ochre"
                    : "border-forest/50 bg-forest/5 text-forest hover:border-forest",
                ].join(" ")}
              >
                <Activity className="h-3.5 w-3.5" />
                {healthSummary ? (
                  <span>
                    {healthSummary.ok}/{healthSummary.total} OK
                    {issueCount > 0 ? ` · ${issueCount} gap${issueCount > 1 ? "s" : ""}` : ""}
                  </span>
                ) : (
                  <span>Sources</span>
                )}
              </button>

              <button
                type="button"
                onClick={() => setArchiveOpen(true)}
                className="inline-flex items-center gap-1 border border-rule bg-card px-2.5 py-1.5 font-sans text-xs font-medium text-ink hover:border-ink"
                title="Edition Archive"
              >
                <Archive className="h-3.5 w-3.5" />
                <span className="hidden md:inline">Archive</span>
              </button>

              {edition && edition.status !== "published" && (
                <button
                  type="button"
                  disabled={!!working}
                  onClick={handlePublish}
                  className="inline-flex items-center gap-1 border border-forest bg-forest px-2.5 py-1.5 font-sans text-xs font-semibold text-white hover:bg-forest/90 disabled:opacity-50"
                >
                  <Send className="h-3.5 w-3.5" />
                  <span>Publish</span>
                </button>
              )}

              {edition && (
                <>
                  <a
                    href={`/api/editions/${edition.id}/export/html`}
                    className="inline-flex items-center gap-1 border border-rule bg-card px-2.5 py-1.5 font-sans text-xs font-medium text-ink hover:border-ink"
                    title="Download self-contained HTML web page"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>HTML</span>
                  </a>
                  <a
                    href={`/api/editions/${edition.id}/export/pdf`}
                    className="inline-flex items-center gap-1 border border-rule bg-card px-2.5 py-1.5 font-sans text-xs font-medium text-ink hover:border-ink"
                    title="Download print-ready PDF edition"
                  >
                    <FileText className="h-3.5 w-3.5" />
                    <span>PDF</span>
                  </a>
                </>
              )}
            </div>
          </div>

          {/* Section navigation strip */}
          {edition && (
            <nav
              aria-label="Newspaper sections"
              className="no-scrollbar mt-2 flex items-center gap-4 overflow-x-auto border-t border-rule/80 pt-2 font-sans text-[11px] font-semibold uppercase tracking-[0.09em] text-ink-soft"
            >
              {SECTION_ORDER.map((sec) => {
                const count = edition.sections[sec]?.length || 0;
                return (
                  <a
                    key={sec}
                    href={`#section-${sec.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`}
                    onClick={() => setActiveTab("digest")}
                    className="shrink-0 hover:text-crimson transition-colors"
                  >
                    {sec}{" "}
                    <span className="font-mono text-[10px] font-normal text-muted">
                      ({count})
                    </span>
                  </a>
                );
              })}
              <button
                type="button"
                onClick={() => setActiveTab("blogs")}
                className={[
                  "shrink-0 uppercase tracking-[0.09em] transition-colors hover:text-crimson",
                  activeTab === "blogs" ? "text-crimson underline underline-offset-4" : "",
                ].join(" ")}
              >
                Company Blogs
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("magazine")}
                className={[
                  "shrink-0 uppercase tracking-[0.09em] transition-colors hover:text-crimson",
                  activeTab === "magazine" ? "text-ink underline underline-offset-4" : "",
                ].join(" ")}
              >
                Monthly Magazine
              </button>
            </nav>
          )}
        </div>

        {/* Custom Date Range / Month Picker Bar */}
        {customOpen && (
          <div className="mt-3 border border-ink bg-card p-4 text-xs shadow-sm">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {/* Option A: Custom N days */}
              <div className="space-y-1.5">
                <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-crimson">
                  Custom Days (1–730)
                </label>
                <div className="flex gap-1.5">
                  <input
                    type="number"
                    min={1}
                    max={730}
                    value={customDays}
                    onChange={(e) => setCustomDays(e.target.value)}
                    className="w-24 border border-rule bg-paper px-2 py-1.5 font-mono text-xs text-ink focus:border-ink focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={!!working}
                    onClick={handleBuildCustomDays}
                    className="border border-ink bg-ink px-3 py-1.5 font-sans text-xs font-semibold text-paper hover:bg-ink/90 disabled:opacity-50"
                  >
                    Fetch Last {customDays || "N"}d
                  </button>
                </div>
              </div>

              {/* Option B: Pick any Month / Year */}
              <div className="space-y-1.5">
                <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-crimson">
                  Pick Any Month &amp; Year
                </label>
                <div className="flex gap-1.5">
                  <input
                    type="month"
                    value={customMonth}
                    max={new Date().toISOString().slice(0, 7)}
                    onChange={(e) => {
                      const val = e.target.value;
                      setCustomMonth(val);
                      const bounds = monthBounds(val);
                      if (bounds) {
                        setCustomStart(bounds.start);
                        setCustomEnd(bounds.end);
                      }
                    }}
                    className="border border-rule bg-paper px-2 py-1.5 font-mono text-xs text-ink focus:border-ink focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={!!working}
                    onClick={() => {
                      const bounds = monthBounds(customMonth);
                      if (bounds) handleBuildCustomDates(bounds.start, bounds.end);
                    }}
                    className="border border-ink bg-crimson px-3 py-1.5 font-sans text-xs font-semibold text-white hover:bg-crimson/90 disabled:opacity-50"
                  >
                    Fetch {customMonth}
                  </button>
                </div>
                <div className="flex flex-wrap gap-1 pt-0.5">
                  {[
                    ["01", "Jan"], ["02", "Feb"], ["03", "Mar"], ["04", "Apr"],
                    ["05", "May"], ["06", "Jun"], ["07", "Jul"], ["08", "Aug"],
                    ["09", "Sep"], ["10", "Oct"], ["11", "Nov"], ["12", "Dec"],
                  ].map(([mm, lbl]) => {
                    const ym = `${new Date().getFullYear()}-${mm}`;
                    const active = customMonth === ym;
                    return (
                      <button
                        key={ym}
                        type="button"
                        disabled={!!working}
                        onClick={() => {
                          setCustomMonth(ym);
                          const bounds = monthBounds(ym);
                          if (bounds) {
                            setCustomStart(bounds.start);
                            setCustomEnd(bounds.end);
                            handleBuildCustomDates(bounds.start, bounds.end);
                          }
                        }}
                        className={[
                          "border px-1.5 py-0.5 font-mono text-[10px] transition-colors disabled:opacity-50",
                          active
                            ? "border-crimson bg-crimson text-white"
                            : "border-rule bg-paper text-ink-soft hover:border-ink",
                        ].join(" ")}
                      >
                        {lbl}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Option C: Exact From / To dates */}
              <div className="space-y-1.5">
                <label className="block font-mono text-[10px] font-bold uppercase tracking-wider text-crimson">
                  Exact Date Range
                </label>
                <div className="flex flex-wrap items-center gap-1.5">
                  <input
                    type="date"
                    value={customStart}
                    onChange={(e) => setCustomStart(e.target.value)}
                    className="border border-rule bg-paper px-2 py-1.5 font-mono text-[11px] text-ink focus:border-ink focus:outline-none"
                  />
                  <span className="font-mono text-muted">→</span>
                  <input
                    type="date"
                    value={customEnd}
                    onChange={(e) => setCustomEnd(e.target.value)}
                    className="border border-rule bg-paper px-2 py-1.5 font-mono text-[11px] text-ink focus:border-ink focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={!!working}
                    onClick={() => handleBuildCustomDates(customStart, customEnd)}
                    className="border border-ink bg-ink px-3 py-1.5 font-sans text-xs font-semibold text-paper hover:bg-ink/90 disabled:opacity-50"
                  >
                    Go
                  </button>
                </div>
              </div>
            </div>
            <p className="mt-2.5 border-t border-rule pt-2 font-serif text-[12.5px] text-muted">
              Historical ranges use <strong>Google News RSS date-search</strong>, chunked{" "}
              <strong>Hacker News Algolia</strong>, <strong>arXiv</strong>, and archive-bearing lab
              feeds. Rolling RSS feeds and GDELT DOC 2.0 (~last 90 days) are marked honestly in
              Source Health when outside their range.
            </p>
          </div>
        )}

        {/* Status / Working / Error notices */}
        {working && (
          <div className="mt-4 flex items-center gap-2 border border-ink bg-card px-4 py-2.5 font-mono text-xs text-ink">
            <RefreshCw className="h-3.5 w-3.5 animate-spin text-crimson" />
            <span>{working}</span>
          </div>
        )}
        {error && (
          <div
            role="alert"
            className="mt-4 flex items-center justify-between gap-2 border border-crimson bg-crimson/5 px-4 py-2.5 font-sans text-xs text-crimson"
          >
            <span>{error}</span>
            <button
              type="button"
              onClick={() => setError(null)}
              className="font-mono underline"
            >
              Dismiss
            </button>
          </div>
        )}
        {toast && (
          <div className="fixed bottom-5 right-5 z-50 border border-ink bg-ink px-4 py-2 font-mono text-xs text-paper shadow-lg">
            {toast}
          </div>
        )}

        {/* Source Gaps Banner */}
        {activeTab === "digest" && edition && healthSummary && issueCount > 0 && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border border-ochre/40 bg-ochre/5 px-4 py-2.5 text-xs text-ink-soft">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 text-ochre" />
              <span>
                <strong>Coverage notice:</strong>{" "}
                {healthSummary.failed > 0 && `${healthSummary.failed} failed, `}
                {healthSummary.rate_limited > 0 &&
                  `${healthSummary.rate_limited} rate-limited, `}
                {healthSummary.partial > 0 &&
                  `${healthSummary.partial} partial/rolling RSS gap(s) `}
                in this {edition.range_days}-day window. Local DB archives preserve fetched items.
              </span>
            </div>
            <button
              type="button"
              onClick={() => setHealthOpen(true)}
              className="font-mono text-[11px] font-semibold uppercase tracking-wider text-ochre underline underline-offset-2 hover:text-ink"
            >
              Inspect report
            </button>
          </div>
        )}

        {/* Edit desk helper bar */}
        {activeTab === "digest" && editMode && edition && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border border-dashed border-crimson bg-card px-4 py-2.5 font-sans text-xs text-ink-soft">
            <span>
              <strong className="text-crimson">Edit Desk active:</strong> Pin stories to top,
              hide noise, drag or use ↑/↓ buttons to reorder, or reassign sections. Changes save
              automatically to SQLite.
            </span>
            {edition.hidden_stories.length > 0 && (
              <button
                type="button"
                onClick={() => setHiddenOpen((v) => !v)}
                className="font-mono text-[11px] uppercase tracking-wider text-crimson underline"
              >
                {hiddenOpen ? "Hide" : "Show"} {edition.hidden_stories.length} hidden
              </button>
            )}
          </div>
        )}

        {/* Hidden Stories Tray */}
        {activeTab === "digest" && edition && hiddenOpen && edition.hidden_stories.length > 0 && (
          <section className="mt-4 border border-rule bg-card p-4">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="font-mono text-xs font-bold uppercase tracking-wider text-muted">
                Hidden Stories ({edition.hidden_stories.length})
              </h3>
              <button
                type="button"
                onClick={() => setHiddenOpen(false)}
                className="font-mono text-[10px] uppercase text-muted underline"
              >
                Close
              </button>
            </div>
            <div className="space-y-2">
              {edition.hidden_stories.map((st) => (
                <div
                  key={`hidden-${st.cluster_id}`}
                  className="flex flex-wrap items-center justify-between gap-2 border-b border-rule/60 pb-2 text-sm"
                >
                  <div className="min-w-0 flex-1">
                    <span className="font-mono text-[10px] uppercase text-muted mr-2">
                      {st.section}
                    </span>
                    <span className="font-serif text-ink-soft">{st.headline}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleHide(st)}
                    className="inline-flex items-center gap-1 border border-rule bg-paper px-2 py-1 font-mono text-[10px] uppercase text-ink hover:border-forest hover:text-forest"
                  >
                    <Eye className="h-3 w-3" /> Restore
                  </button>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Main Content */}
        {activeTab === "magazine" ? (
          <MagazineView
            onOpenArticle={(post) => {
              setReaderStory(null);
              setReaderArticle(post);
            }}
          />
        ) : activeTab === "blogs" ? (
          <CompanyBlogsSection
            onOpenPost={(post) => {
              setReaderStory(null);
              setReaderArticle(post);
            }}
          />
        ) : loading ? (
          <div className="py-24 text-center font-serif text-lg text-muted">
            Loading The AI Times…
          </div>
        ) : !edition ? (
          <div className="mx-auto my-16 max-w-xl border-2 border-ink bg-card p-8 text-center">
            <Globe className="mx-auto mb-3 h-8 w-8 text-crimson" />
            <h2 className="font-display text-3xl font-bold text-ink">
              Prepare Your First Edition
            </h2>
            <p className="mt-2 font-serif text-[15.5px] leading-relaxed text-ink-soft">
              Fetch live AI announcements from official labs, tech journalism RSS feeds,
              Hacker News, arXiv, and GDELT into your local SQLite archive. No fake stories —
              every item links to a real public source.
            </p>
            <div className="mt-6 flex flex-wrap justify-center gap-2">
              {RANGE_OPTIONS.map((d) => (
                <button
                  key={`init-${d}`}
                  type="button"
                  onClick={() => setRangeDays(d)}
                  className={[
                    "border px-4 py-1.5 font-mono text-xs uppercase",
                    rangeDays === d
                      ? "border-ink bg-ink text-paper"
                      : "border-rule bg-paper text-ink hover:border-ink",
                  ].join(" ")}
                >
                  Last {d} Days
                </button>
              ))}
            </div>
            <button
              type="button"
              disabled={!!working}
              onClick={() => handleRefreshAndBuild(true)}
              className="mt-5 inline-flex items-center gap-2 border border-ink bg-crimson px-6 py-2.5 font-sans text-sm font-semibold text-white hover:bg-crimson/90 disabled:opacity-50"
            >
              <RefreshCw className={`h-4 w-4 ${working ? "animate-spin" : ""}`} />
              Fetch &amp; Build {rangeDays}-Day Edition
            </button>
          </div>
        ) : (
          <main className="mt-6 space-y-10">
            {SECTION_ORDER.map((sectionName) => {
              let stories = edition.sections[sectionName] || [];
              if (sectionName === "Around the World" && regionFilter !== "All") {
                stories = stories.filter((s) => s.region === regionFilter);
              }
              if (stories.length === 0 && sectionName !== "Around the World") return null;

              const sectionId = `section-${sectionName
                .toLowerCase()
                .replace(/[^a-z0-9]+/g, "-")}`;

              return (
                <section key={sectionName} id={sectionId} className="scroll-mt-28">
                  <div className="broadsheet-rule-top mb-5 flex flex-wrap items-baseline justify-between gap-2 py-2">
                    <div className="flex flex-wrap items-baseline gap-3">
                      <h2 className="font-sans text-sm font-extrabold uppercase tracking-[0.14em] text-crimson">
                        {sectionName}
                      </h2>
                      <span className="font-mono text-[11px] text-muted">
                        {stories.length} {stories.length === 1 ? "story" : "stories"}
                      </span>
                    </div>

                    {sectionName === "Around the World" && worldRegions.length > 2 && (
                      <div className="flex flex-wrap items-center gap-1.5">
                        {worldRegions.map((reg) => (
                          <button
                            key={reg}
                            type="button"
                            onClick={() => setRegionFilter(reg)}
                            className={[
                              "border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider transition-colors",
                              regionFilter === reg
                                ? "border-ink bg-ink text-paper"
                                : "border-rule bg-card text-ink-soft hover:border-ink",
                            ].join(" ")}
                          >
                            {reg}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  {sectionName === "Top Stories" && stories.length >= 2 && !editMode ? (
                    <>
                      <div className="grid grid-cols-1 lg:grid-cols-[1.55fr_1fr] gap-6 lg:gap-8">
                        <div className="lg:border-r lg:border-rule lg:pr-8 border-b lg:border-b-0 border-rule pb-6 lg:pb-0">
                          <StoryCard
                            story={stories[0]}
                            variant="lead"
                            editMode={editMode}
                            index={0}
                            totalInSection={stories.length}
                            onOpenReader={setReaderStory}
                            onPin={handlePin}
                            onHide={handleHide}
                            onMove={(s, d) => handleMove(sectionName, 0, d)}
                            onChangeSection={handleChangeSection}
                          />
                        </div>
                        <div className="flex flex-col divide-y divide-rule">
                          {stories.slice(1, 4).map((st, i) => (
                            <div
                              key={st.cluster_id}
                              className={i === 0 ? "pb-5" : "py-5 last:pb-0"}
                            >
                              <StoryCard
                                story={st}
                                variant="compact"
                                editMode={editMode}
                                index={i + 1}
                                totalInSection={stories.length}
                                onOpenReader={setReaderStory}
                                onPin={handlePin}
                                onHide={handleHide}
                                onMove={(s, d) => handleMove(sectionName, i + 1, d)}
                                onChangeSection={handleChangeSection}
                              />
                            </div>
                          ))}
                        </div>
                      </div>
                      {stories.length > 4 && (
                        <div className="mt-7 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 border-t border-rule pt-6">
                          {stories.slice(4).map((st, i) => (
                            <div
                              key={st.cluster_id}
                              className="border-b md:border-b-0 border-rule pb-5 md:pb-0 lg:border-r lg:last:border-r-0 lg:pr-5 lg:last:pr-0"
                            >
                              <StoryCard
                                story={st}
                                variant="grid"
                                editMode={editMode}
                                index={i + 4}
                                totalInSection={stories.length}
                                onOpenReader={setReaderStory}
                                onPin={handlePin}
                                onHide={handleHide}
                                onMove={(s, d) => handleMove(sectionName, i + 4, d)}
                                onChangeSection={handleChangeSection}
                              />
                            </div>
                          ))}
                        </div>
                      )}
                    </>
                  ) : (
                    <div
                      className={
                        editMode
                          ? "grid grid-cols-1 md:grid-cols-2 gap-4"
                          : "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-7 gap-y-6"
                      }
                    >
                      {stories.map((st, idx) => (
                        <div
                          key={st.cluster_id}
                          className={
                            editMode
                              ? ""
                              : "border-b border-rule pb-5 flex flex-col justify-between"
                          }
                        >
                          <StoryCard
                            story={st}
                            variant="grid"
                            editMode={editMode}
                            index={idx}
                            totalInSection={stories.length}
                            onOpenReader={setReaderStory}
                            onPin={handlePin}
                            onHide={handleHide}
                            onMove={(_s, d) => handleMove(sectionName, idx, d)}
                            onChangeSection={handleChangeSection}
                            onDragStart={(fromIndex) =>
                              setDragState({
                                section: sectionName,
                                fromIndex,
                                overIndex: fromIndex,
                              })
                            }
                            onDragOver={(e, overIndex) => {
                              e.preventDefault();
                              if (
                                dragState &&
                                dragState.section === sectionName &&
                                dragState.overIndex !== overIndex
                              ) {
                                setDragState({ ...dragState, overIndex });
                              }
                            }}
                            onDrop={(toIndex) => handleDrop(sectionName, toIndex)}
                            isDragTarget={
                              dragState?.section === sectionName &&
                              dragState?.overIndex === idx &&
                              dragState?.fromIndex !== idx
                            }
                          />
                        </div>
                      ))}
                    </div>
                  )}

                  {stories.length === 0 && (
                    <p className="py-4 font-serif italic text-muted">
                      No stories match the selected region filter in this edition.
                    </p>
                  )}
                </section>
              );
            })}
          </main>
        )}

        {/* Footer */}
        <footer className="mt-14 border-t-4 border-double border-ink pt-4 text-center font-mono text-[10.5px] uppercase tracking-wider text-muted">
          The AI Times · Built on open, free sources · Every headline, date, and link traces to
          a real retrieved article
        </footer>
      </div>

      <ReaderDrawer
        story={readerStory}
        article={readerArticle}
        onClose={() => {
          setReaderStory(null);
          setReaderArticle(null);
        }}
      />
      <SourceHealthDrawer
        open={healthOpen}
        onClose={() => setHealthOpen(false)}
        health={edition?.source_health || null}
      />
      <ArchiveDrawer
        open={archiveOpen}
        onClose={() => setArchiveOpen(false)}
        editions={editions}
        currentId={edition?.id || null}
        onSelect={handleSelectEdition}
      />
    </div>
  );
}

export default App;
