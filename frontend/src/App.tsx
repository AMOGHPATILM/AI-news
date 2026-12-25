import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
  Newspaper,
  RefreshCw,
  Search,
  Send,
  X,
} from "lucide-react";
import {
  buildEdition,
  fetchEdition,
  fetchEditions,
  isArxivUrl,
  isGoogleNewsWrapper,
  publishEdition,
  reorderSection,
  updateEditionItem,
} from "./api";
import { ArchiveDrawer } from "./components/ArchiveDrawer";
import { CompanyBlogsSection } from "./components/CompanyBlogsSection";
import { MagazineView, type MagazineMetaInfo } from "./components/MagazineView";
import { ReaderDrawer } from "./components/ReaderDrawer";
import { SourceHealthDrawer } from "./components/SourceHealthDrawer";
import { StoryCard } from "./components/StoryCard";
import {
  SECTION_ORDER,
  type EditionDetail,
  type EditionSummary,
  type ReaderTarget,
  type SectionName,
  type Story,
} from "./types";

const RANGE_OPTIONS: number[] = [7, 30, 60];

type ActiveTab = "digest" | "blogs" | "magazine";
type StoryQuickFilter = "all" | "multi" | "direct" | "hn_arxiv";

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

function daysBetweenInclusive(start: string, end: string): number {
  const s = Date.parse(`${start}T00:00:00Z`);
  const e = Date.parse(`${end}T00:00:00Z`);
  if (!Number.isFinite(s) || !Number.isFinite(e) || e < s) return 30;
  return Math.max(1, Math.round((e - s) / 86_400_000) + 1);
}

function pickDefaultEdition(list: EditionSummary[]): EditionSummary | undefined {
  if (list.length === 0) return undefined;
  const isRelative = (ed: EditionSummary) => !ed.subtitle.includes("Edition ·");
  return (
    list.find((ed) => ed.range_days === 30 && isRelative(ed)) ||
    list.find((ed) => ed.range_days === 7 && isRelative(ed)) ||
    list.find((ed) => isRelative(ed)) ||
    list[0]
  );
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
  const [pendingClusters, setPendingClusters] = useState<Record<number, boolean>>({});
  const [healthOpen, setHealthOpen] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [hiddenOpen, setHiddenOpen] = useState(false);
  const [regionFilter, setRegionFilter] = useState<string>("All");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [quickFilter, setQuickFilter] = useState<StoryQuickFilter>("all");
  const [activeTab, setActiveTab] = useState<ActiveTab>("digest");
  const [magMeta, setMagMeta] = useState<MagazineMetaInfo | null>(null);
  const [readerStory, setReaderStory] = useState<Story | null>(null);
  const [readerTarget, setReaderTarget] = useState<ReaderTarget | null>(null);
  const [customOpen, setCustomOpen] = useState(false);
  const [customDays, setCustomDays] = useState<string>("120");
  const [customMonth, setCustomMonth] = useState<string>(() => {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    return `${y}-${m}`;
  });
  const [customStart, setCustomStart] = useState<string>(() => {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    return `${y}-${m}-01`;
  });
  const [customEnd, setCustomEnd] = useState<string>(() => {
    const now = new Date();
    const y = now.getFullYear();
    const m = now.getMonth() + 1;
    const lastDay = new Date(y, m, 0).getDate();
    return `${y}-${String(m).padStart(2, "0")}-${String(lastDay).padStart(2, "0")}`;
  });
  const [customRefreshLive, setCustomRefreshLive] = useState(false);
  const [dragState, setDragState] = useState<{
    section: SectionName;
    fromIndex: number;
    overIndex: number | null;
  } | null>(null);

  const toastTimerRef = useRef<number | null>(null);
  const pendingScrollSectionRef = useRef<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => {
      setToast((cur) => (cur === msg ? null : cur));
      toastTimerRef.current = null;
    }, 3500);
  }, []);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    };
  }, []);

  // Scroll to section cleanly after switching back to Front Page tab
  useEffect(() => {
    if (activeTab === "digest" && pendingScrollSectionRef.current) {
      const targetId = pendingScrollSectionRef.current;
      pendingScrollSectionRef.current = null;
      const raf = window.requestAnimationFrame(() => {
        document.getElementById(targetId)?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
      return () => window.cancelAnimationFrame(raf);
    }
  }, [activeTab, edition]);

  const switchTab = useCallback((tab: ActiveTab) => {
    setActiveTab(tab);
    setCustomOpen(false);
    if (!pendingScrollSectionRef.current) {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }, []);

  const openDigestReader = useCallback((story: Story) => {
    setReaderTarget(null);
    setReaderStory(story);
  }, []);

  const openTargetReader = useCallback((target: ReaderTarget) => {
    setReaderStory(null);
    setReaderTarget(target);
  }, []);

  const handleCloseReader = useCallback(() => {
    setReaderStory(null);
    setReaderTarget(null);
  }, []);

  const handleCloseHealth = useCallback(() => {
    setHealthOpen(false);
  }, []);

  const handleCloseArchive = useCallback(() => {
    setArchiveOpen(false);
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
        const preferred = pickDefaultEdition(list);
        if (preferred) {
          const detail = await fetchEdition(preferred.id);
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
      setSearchQuery("");
      setQuickFilter("all");
      setActiveTab("digest");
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
        setRegionFilter("All");
        setSearchQuery("");
        setQuickFilter("all");
        showToast(`Created Issue #${built.issue_number} (${days} days)`);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Build failed");
      } finally {
        setWorking(null);
      }
    }
  };

  const handleBuildCustomDates = async (start: string, end: string, forceRefresh?: boolean) => {
    if (!start || !end) {
      setError("Please select both a start date and an end date.");
      return;
    }
    const shouldRefresh = forceRefresh ?? customRefreshLive;
    const spanDays = daysBetweenInclusive(start, end);

    // If not explicitly refreshing live sources and a matching edition already exists, load it instantaneously.
    if (!shouldRefresh) {
      const existing = editions.find(
        (ed) =>
          ed.window_start.slice(0, 10) === start &&
          ed.window_end.slice(0, 10) === end
      );
      if (existing) {
        await handleSelectEdition(existing.id);
        setCustomOpen(false);
        showToast(`Opened cached Issue #${existing.issue_number} (${start} → ${end})`);
        return;
      }
    }

    try {
      setError(null);
      setWorking(
        shouldRefresh
          ? `Refreshing live sources for ${start} → ${end} (${spanDays}d)…`
          : `Building ${start} → ${end} (${spanDays}d) from local archive…`
      );
      const built = await buildEdition({
        range_days: spanDays,
        start_date: start,
        end_date: end,
        refresh_sources: shouldRefresh,
      });
      setEdition(built);
      setRangeDays(built.range_days);
      await refreshArchive();
      setRegionFilter("All");
      setSearchQuery("");
      setQuickFilter("all");
      setCustomOpen(false);
      showToast(`Built Issue #${built.issue_number}: ${built.subtitle}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Custom date build failed");
    } finally {
      setWorking(null);
    }
  };

  const handleBuildCustomDays = async () => {
    const parsed = Math.max(1, Math.min(730, Math.round(Number(customDays) || 30)));
    setRangeDays(parsed);
    try {
      setError(null);
      setWorking(
        customRefreshLive
          ? `Fetching last ${parsed} days across date-searchable & archive sources…`
          : `Building last ${parsed} days from local archive…`
      );
      const built = await buildEdition({
        range_days: parsed,
        refresh_sources: customRefreshLive,
      });
      setEdition(built);
      await refreshArchive();
      setRegionFilter("All");
      setSearchQuery("");
      setQuickFilter("all");
      setCustomOpen(false);
      showToast(`Built Issue #${built.issue_number} (last ${parsed} days)`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Custom day range build failed");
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
        edition_id:
          edition?.range_days === rangeDays && edition.status === "draft" ? edition.id : null,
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

  const setClusterPending = (clusterId: number, active: boolean) => {
    setPendingClusters((prev) => {
      if (active) return { ...prev, [clusterId]: true };
      const next = { ...prev };
      delete next[clusterId];
      return next;
    });
  };

  const handlePin = async (story: Story) => {
    if (!edition) return;
    setClusterPending(story.cluster_id, true);
    try {
      const updated = await updateEditionItem(edition.id, story.cluster_id, {
        pinned: !story.pinned,
      });
      setEdition(updated);
      showToast(!story.pinned ? "Story pinned to top" : "Story unpinned");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to pin story");
    } finally {
      setClusterPending(story.cluster_id, false);
    }
  };

  const handleHide = async (story: Story) => {
    if (!edition) return;
    setClusterPending(story.cluster_id, true);
    try {
      const updated = await updateEditionItem(edition.id, story.cluster_id, {
        hidden: !story.hidden,
      });
      setEdition(updated);
      showToast(!story.hidden ? "Story hidden from edition" : "Story restored");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update story visibility");
    } finally {
      setClusterPending(story.cluster_id, false);
    }
  };

  const handleChangeSection = async (story: Story, section: SectionName) => {
    if (!edition || story.section === section) return;
    setClusterPending(story.cluster_id, true);
    try {
      const updated = await updateEditionItem(edition.id, story.cluster_id, { section });
      setEdition(updated);
      showToast(`Moved story to ${section}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to move story");
    } finally {
      setClusterPending(story.cluster_id, false);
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

  const handleSectionJump = (sec: SectionName) => {
    const id = `section-${sec.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
    if (activeTab !== "digest") {
      pendingScrollSectionRef.current = id;
      setActiveTab("digest");
    } else {
      document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  const worldRegions = useMemo(() => {
    const items = edition?.sections["Around the World"] || [];
    const set = new Set<string>();
    items.forEach((s) => set.add(s.region));
    return ["All", ...Array.from(set).sort()];
  }, [edition]);

  const normalizedQuery = searchQuery.trim().toLowerCase();

  const matchesStoryFilter = useCallback(
    (s: Story): boolean => {
      if (quickFilter === "multi" && s.domain_count < 2) return false;
      if (quickFilter === "direct") {
        const hasDirect = s.sources.some((src) => !isGoogleNewsWrapper(src.url));
        if (!hasDirect) return false;
      }
      if (quickFilter === "hn_arxiv") {
        const hasHnOrArxiv =
          s.hn_points > 0 ||
          s.sources.some(
            (src) => src.source_id === "hacker_news" || isArxivUrl(src.url)
          );
        if (!hasHnOrArxiv) return false;
      }
      if (!normalizedQuery) return true;
      return (
        s.headline.toLowerCase().includes(normalizedQuery) ||
        s.summary.toLowerCase().includes(normalizedQuery) ||
        s.region.toLowerCase().includes(normalizedQuery) ||
        s.sources.some((src) => src.source_name.toLowerCase().includes(normalizedQuery))
      );
    },
    [normalizedQuery, quickFilter]
  );

  const filterCounts = useMemo(() => {
    if (!edition) return { total: 0, matched: 0 };
    let total = 0;
    let matched = 0;
    for (const sec of SECTION_ORDER) {
      let list = edition.sections[sec] || [];
      total += list.length;
      if (sec === "Around the World" && regionFilter !== "All") {
        list = list.filter((s) => s.region === regionFilter);
      }
      matched += list.filter(matchesStoryFilter).length;
    }
    return { total, matched };
  }, [edition, matchesStoryFilter, regionFilter]);

  const hasActiveFrontFilter = Boolean(normalizedQuery) || quickFilter !== "all" || regionFilter !== "All";

  const healthSummary = edition?.source_health?.summary;
  const issueCount =
    (healthSummary?.partial || 0) +
    (healthSummary?.rate_limited || 0) +
    (healthSummary?.failed || 0);

  // Tab-aware masthead metadata
  const mastheadLeft =
    activeTab === "blogs"
      ? "Company Desk"
      : activeTab === "magazine"
      ? magMeta?.issueLabel || "Special Issue"
      : edition
      ? `Issue #${edition.issue_number}`
      : "First Edition";

  const mastheadCenter =
    activeTab === "blogs"
      ? "18 Official & Engineering Blog Feeds"
      : activeTab === "magazine"
      ? magMeta
        ? `Monthly Magazine · ${magMeta.monthLabel}`
        : "Monthly AI Review Magazine"
      : edition
      ? edition.subtitle
      : `Global AI Digest · Last ${rangeDays} Days`;

  const mastheadRight = (() => {
    if (activeTab === "blogs") {
      return (
        <span className="inline-flex items-center gap-1 border border-forest px-2 py-0.5 text-[11px] font-bold tracking-[0.1em] text-forest">
          17 Companies
        </span>
      );
    }
    if (activeTab === "magazine") {
      return (
        <span
          className={[
            "inline-flex items-center gap-1 border px-2 py-0.5 text-[11px] font-bold tracking-[0.1em]",
            magMeta?.isCurrentMonth
              ? "border-ochre text-ochre"
              : "border-ink text-ink",
          ].join(" ")}
        >
          {magMeta?.isCurrentMonth ? "In Progress" : "Monthly Issue"}
        </span>
      );
    }
    if (edition) {
      return (
        <span
          className={[
            "inline-flex items-center gap-1 border px-2 py-0.5 text-[11px] font-bold tracking-[0.1em]",
            edition.status === "published"
              ? "border-forest text-forest"
              : "border-crimson text-crimson",
          ].join(" ")}
        >
          {edition.status === "published" ? <CheckCircle2 className="h-3 w-3" /> : null}
          {edition.status}
        </span>
      );
    }
    return <span>Ready</span>;
  })();

  const navTabs: { id: ActiveTab; label: string; icon: React.ReactNode }[] = [
    { id: "digest", label: "Front Page", icon: <Newspaper className="h-3.5 w-3.5" /> },
    { id: "blogs", label: "Company Blogs", icon: <Building2 className="h-3.5 w-3.5" /> },
    { id: "magazine", label: "Monthly Magazine", icon: <BookOpen className="h-3.5 w-3.5" /> },
  ];

  return (
    <div className="min-h-screen bg-paper text-ink">
      <div className="mx-auto max-w-[1200px] px-4 sm:px-6 lg:px-8 pb-16">
        {/* Broadsheet Masthead */}
        <header className="pt-5 sm:pt-7">
          <div className="double-rule-y py-4 sm:py-5 text-center">
            <div className="mb-1.5 font-mono text-[11px] uppercase tracking-[0.18em] text-crimson">
              Independent · Grounded · Verified Primary Sources
            </div>
            <h1 className="font-display text-4xl sm:text-6xl lg:text-[4.25rem] font-black tracking-[-0.025em] leading-[1.02] text-ink">
              The AI Times
            </h1>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-rule pt-2.5 px-1 font-mono text-[11px] uppercase tracking-[0.06em] text-muted">
              <span>{mastheadLeft}</span>
              <span className="text-ink-soft font-medium">{mastheadCenter}</span>
              <span>{mastheadRight}</span>
            </div>
          </div>
        </header>

        {/* Sticky Editorial Toolbar (tab-aware) */}
        <div className="sticky top-0 z-30 -mx-4 sm:-mx-6 lg:-mx-8 border-b border-ink bg-paper/95 px-4 sm:px-6 lg:px-8 py-2 backdrop-blur-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            {/* Explicit 3-Tab Primary Navigation */}
            <nav
              aria-label="Primary views"
              className="inline-flex border border-ink bg-card"
              role="tablist"
            >
              {navTabs.map((tab, i) => {
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => switchTab(tab.id)}
                    className={[
                      "inline-flex items-center gap-1.5 px-3 py-1.5 font-sans text-xs font-semibold transition-colors",
                      i > 0 ? "border-l border-ink" : "",
                      active
                        ? tab.id === "blogs"
                          ? "bg-crimson text-white"
                          : "bg-ink text-paper"
                        : "text-ink-soft hover:bg-rule/40 hover:text-ink",
                    ].join(" ")}
                  >
                    {tab.icon}
                    <span className="hidden sm:inline">{tab.label}</span>
                    <span className="sm:hidden">
                      {tab.id === "digest"
                        ? "Front Page"
                        : tab.id === "blogs"
                        ? "Blogs"
                        : "Magazine"}
                    </span>
                  </button>
                );
              })}
            </nav>

            {/* Right-side actions (Digest-only controls hidden on Blogs / Magazine) */}
            {activeTab === "digest" ? (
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
                    title="Pick any number of days, month (e.g. Nov 2026), or exact dates"
                  >
                    <Calendar className="h-3 w-3" />
                    <span className="hidden sm:inline">Custom</span>
                  </button>
                </div>

                <button
                  type="button"
                  disabled={!!working}
                  onClick={() => handleRefreshAndBuild(true)}
                  className="inline-flex items-center gap-1.5 border border-ink bg-crimson px-3 py-1.5 font-sans text-xs font-semibold text-white hover:bg-crimson/90 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${working ? "animate-spin" : ""}`} />
                  <span className="hidden md:inline">Fetch &amp; Build</span>
                  <span className="md:hidden">Fetch</span>
                </button>

                {edition && (
                  <button
                    type="button"
                    onClick={() => setEditMode((v) => !v)}
                    aria-label={editMode ? "Done editing" : "Edit Desk"}
                    title={editMode ? "Done editing" : "Edit Desk"}
                    className={[
                      "inline-flex items-center gap-1 border px-2.5 py-1.5 font-sans text-xs font-semibold transition-colors",
                      editMode
                        ? "border-ink bg-ink text-paper"
                        : "border-rule bg-card text-ink hover:border-ink",
                    ].join(" ")}
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                    <span className="hidden lg:inline">
                      {editMode ? "Done Editing" : "Edit Desk"}
                    </span>
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => setHealthOpen(true)}
                  className={[
                    "inline-flex items-center gap-1 border px-2.5 py-1.5 font-mono text-[11px] transition-colors",
                    issueCount > 0
                      ? "border-ochre/60 bg-ochre/10 text-ochre hover:border-ochre"
                      : "border-forest/50 bg-forest/5 text-forest hover:border-forest",
                  ].join(" ")}
                  title="Inspect source health and coverage gaps"
                >
                  <Activity className="h-3.5 w-3.5" />
                  {healthSummary ? (
                    <span className="hidden md:inline">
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
                  <span className="hidden lg:inline">Archive</span>
                </button>

                {edition && edition.status !== "published" && (
                  <button
                    type="button"
                    disabled={!!working}
                    onClick={handlePublish}
                    aria-label="Publish edition"
                    title="Publish edition"
                    className="inline-flex items-center gap-1 border border-forest bg-forest px-2.5 py-1.5 font-sans text-xs font-semibold text-white hover:bg-forest/90 disabled:opacity-50"
                  >
                    <Send className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">Publish</span>
                  </button>
                )}

                {edition && (
                  <>
                    <a
                      href={`/api/editions/${edition.id}/export/html`}
                      className="inline-flex items-center gap-1 border border-rule bg-card px-2 py-1.5 font-sans text-xs font-medium text-ink hover:border-ink"
                      title="Download self-contained Digest HTML"
                    >
                      <Download className="h-3.5 w-3.5" />
                      <span className="hidden xl:inline">HTML</span>
                    </a>
                    <a
                      href={`/api/editions/${edition.id}/export/pdf`}
                      className="inline-flex items-center gap-1 border border-rule bg-card px-2 py-1.5 font-sans text-xs font-medium text-ink hover:border-ink"
                      title="Download print-ready Digest PDF"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      <span className="hidden xl:inline">PDF</span>
                    </a>
                  </>
                )}
              </div>
            ) : (
              <div className="hidden sm:flex items-center gap-2 font-mono text-[11px] uppercase tracking-wider text-muted">
                {activeTab === "blogs" ? (
                  <span>Official labs &amp; engineering feeds</span>
                ) : (
                  <span>
                    {magMeta ? `${magMeta.monthLabel} · ${magMeta.issueLabel}` : "Monthly archive"}
                  </span>
                )}
              </div>
            )}
          </div>

          {/* Section navigation strip (only shown on Front Page for clean, compact sticky bar elsewhere) */}
          {activeTab === "digest" && edition && (
            <nav
              aria-label="Newspaper sections"
              className="no-scrollbar mt-2 flex items-center gap-4 overflow-x-auto border-t border-rule/80 pt-2 font-sans text-[11px] font-semibold uppercase tracking-[0.09em] text-ink-soft"
            >
              {SECTION_ORDER.map((sec) => {
                const count = edition.sections[sec]?.length || 0;
                return (
                  <button
                    key={sec}
                    type="button"
                    onClick={() => handleSectionJump(sec)}
                    className="shrink-0 uppercase tracking-[0.09em] hover:text-crimson transition-colors"
                  >
                    {sec}{" "}
                    <span className="font-mono text-[11px] font-normal text-muted">
                      ({count})
                    </span>
                  </button>
                );
              })}
            </nav>
          )}
        </div>

        {/* Custom Date Range / Month Picker Bar (Digest tab only) */}
        {activeTab === "digest" && customOpen && (
          <div className="mt-3 border border-ink bg-card p-4 text-xs shadow-sm space-y-3">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {/* Option A: Custom N days */}
              <div className="space-y-1.5">
                <label className="block font-mono text-[11px] font-bold uppercase tracking-wider text-crimson">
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
                    Build Last {customDays || "N"}d
                  </button>
                </div>
              </div>

              {/* Option B: Pick any Month / Year */}
              <div className="space-y-1.5">
                <label className="block font-mono text-[11px] font-bold uppercase tracking-wider text-crimson">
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
                    Open {customMonth}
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
                          "border px-1.5 py-0.5 font-mono text-[11px] transition-colors disabled:opacity-50",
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
                <label className="block font-mono text-[11px] font-bold uppercase tracking-wider text-crimson">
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

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-2.5">
              <p className="font-serif text-[13px] text-muted">
                Months already saved in SQLite open immediately when live refresh is off.
              </p>
              <label className="inline-flex cursor-pointer items-center gap-2 font-mono text-[11px] text-ink-soft">
                <input
                  type="checkbox"
                  checked={customRefreshLive}
                  onChange={(e) => setCustomRefreshLive(e.target.checked)}
                  className="h-3.5 w-3.5 accent-[#8b1e24]"
                />
                <span>Refresh live sources (slower)</span>
              </label>
            </div>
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
          <div
            role="status"
            aria-live="polite"
            className="fixed bottom-5 right-5 z-50 border border-ink bg-ink px-4 py-2 font-mono text-xs text-paper shadow-lg"
          >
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
                in this {edition.range_days}-day window ({edition.window_start.slice(0, 10)} →{" "}
                {edition.window_end.slice(0, 10)}).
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
                className="font-mono text-[11px] uppercase text-muted underline"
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
                    <span className="font-mono text-[11px] uppercase text-muted mr-2">
                      {st.section}
                    </span>
                    <span className="font-serif text-ink-soft">{st.headline}</span>
                  </div>
                  <button
                    type="button"
                    disabled={Boolean(pendingClusters[st.cluster_id])}
                    onClick={() => handleHide(st)}
                    className="inline-flex items-center gap-1 border border-rule bg-paper px-2 py-1 font-mono text-[11px] uppercase text-ink hover:border-forest hover:text-forest disabled:opacity-40"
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
            onOpenReader={openTargetReader}
            onMonthChange={setMagMeta}
          />
        ) : activeTab === "blogs" ? (
          <CompanyBlogsSection onOpenReader={openTargetReader} />
        ) : loading ? (
          <div className="mt-6 space-y-8 animate-pulse" aria-busy="true">
            <div className="h-10 border border-rule bg-card" />
            <div className="grid grid-cols-1 lg:grid-cols-[1.55fr_1fr] gap-8">
              <div className="space-y-3 border-b lg:border-b-0 lg:border-r border-rule pb-6 lg:pr-8">
                <div className="h-3 w-1/3 bg-[#e7dfd0]" />
                <div className="h-9 w-11/12 bg-[#e7dfd0]" />
                <div className="h-9 w-3/4 bg-[#e7dfd0]" />
                <div className="pt-2 space-y-2">
                  <div className="h-4 w-full bg-[#ede6d8]" />
                  <div className="h-4 w-5/6 bg-[#ede6d8]" />
                </div>
              </div>
              <div className="space-y-6">
                {Array.from({ length: 3 }).map((_, i) => (
                  <div key={i} className="space-y-2 border-b border-rule pb-4 last:border-b-0">
                    <div className="h-3 w-1/2 bg-[#e7dfd0]" />
                    <div className="h-5 w-full bg-[#e7dfd0]" />
                    <div className="h-4 w-5/6 bg-[#ede6d8]" />
                  </div>
                ))}
              </div>
            </div>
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
          <main className="mt-5 space-y-10">
            {/* Front Page Search & Quick Filter Bar */}
            <div className="flex flex-wrap items-center justify-between gap-2.5 border border-rule bg-card px-3.5 py-2.5">
              <div className="relative w-full sm:w-72">
                <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted" />
                <input
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter this edition (model, lab, topic)…"
                  className="w-full border border-rule bg-paper py-1.5 pl-8 pr-3 font-sans text-xs text-ink placeholder:text-muted focus:border-ink focus:outline-none"
                />
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {(
                  [
                    ["all", "All"],
                    ["multi", "Multi-source"],
                    ["direct", "Direct links"],
                    ["hn_arxiv", "HN / arXiv"],
                  ] as const
                ).map(([id, label]) => {
                  const active = quickFilter === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setQuickFilter(id)}
                      className={[
                        "border px-2.5 py-1 font-mono text-[11px] uppercase tracking-wider transition-colors",
                        active
                          ? "border-ink bg-ink text-paper"
                          : "border-rule bg-paper text-ink-soft hover:border-ink",
                      ].join(" ")}
                    >
                      {label}
                    </button>
                  );
                })}
                {hasActiveFrontFilter && (
                  <button
                    type="button"
                    onClick={() => {
                      setSearchQuery("");
                      setQuickFilter("all");
                      setRegionFilter("All");
                    }}
                    className="inline-flex items-center gap-1 px-2 py-1 font-mono text-[11px] uppercase text-crimson hover:underline"
                  >
                    <X className="h-3 w-3" /> Reset ({filterCounts.matched}/{filterCounts.total})
                  </button>
                )}
              </div>
            </div>

            {hasActiveFrontFilter && filterCounts.matched === 0 && (
              <div className="border border-rule bg-card p-8 text-center font-serif text-muted">
                No stories in this edition match your search or filter.{" "}
                <button
                  type="button"
                  onClick={() => {
                    setSearchQuery("");
                    setQuickFilter("all");
                    setRegionFilter("All");
                  }}
                  className="font-semibold text-crimson underline"
                >
                  Clear filters
                </button>
              </div>
            )}

            {SECTION_ORDER.map((sectionName) => {
              let stories = edition.sections[sectionName] || [];
              if (sectionName === "Around the World" && regionFilter !== "All") {
                stories = stories.filter((s) => s.region === regionFilter);
              }
              stories = stories.filter(matchesStoryFilter);
              if (stories.length === 0) return null;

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
                              "border px-2 py-0.5 font-mono text-[11px] uppercase tracking-wider transition-colors",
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
                            pending={Boolean(pendingClusters[stories[0].cluster_id])}
                            index={0}
                            totalInSection={stories.length}
                            onOpenReader={openDigestReader}
                            onPin={handlePin}
                            onHide={handleHide}
                            onMove={(_s, d) => handleMove(sectionName, 0, d)}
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
                                pending={Boolean(pendingClusters[st.cluster_id])}
                                index={i + 1}
                                totalInSection={stories.length}
                                onOpenReader={openDigestReader}
                                onPin={handlePin}
                                onHide={handleHide}
                                onMove={(_s, d) => handleMove(sectionName, i + 1, d)}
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
                                pending={Boolean(pendingClusters[st.cluster_id])}
                                index={i + 4}
                                totalInSection={stories.length}
                                onOpenReader={openDigestReader}
                                onPin={handlePin}
                                onHide={handleHide}
                                onMove={(_s, d) => handleMove(sectionName, i + 4, d)}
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
                            pending={Boolean(pendingClusters[st.cluster_id])}
                            index={idx}
                            totalInSection={stories.length}
                            onOpenReader={openDigestReader}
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
                </section>
              );
            })}
          </main>
        )}

        {/* Footer */}
        <footer className="mt-14 border-t-4 border-double border-ink pt-4 text-center font-mono text-[11px] uppercase tracking-wider text-muted">
          The AI Times · Built on open, free sources · Every headline, date, and link traces to
          a real retrieved article
        </footer>
      </div>

      <ReaderDrawer
        story={readerStory}
        target={readerTarget}
        onClose={handleCloseReader}
      />
      <SourceHealthDrawer
        open={healthOpen}
        onClose={handleCloseHealth}
        health={edition?.source_health || null}
      />
      <ArchiveDrawer
        open={archiveOpen}
        onClose={handleCloseArchive}
        editions={editions}
        currentId={edition?.id || null}
        onSelect={handleSelectEdition}
      />
    </div>
  );
}

export default App;
