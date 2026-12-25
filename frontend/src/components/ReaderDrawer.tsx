import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRightLeft,
  BookOpen,
  Check,
  Clock,
  Copy,
  ExternalLink,
  FileText,
  MessageSquare,
  RefreshCw,
  X,
} from "lucide-react";
import {
  extractDomain,
  fetchArticleReader,
  fetchClusterReader,
  isArxivUrl,
  isGoogleNewsWrapper,
  isPdfUrl,
  safeHttpUrl,
} from "../api";
import { useDrawerA11y } from "../hooks/useDrawerA11y";
import type {
  CompanyBlogPost,
  ReaderAlternateSource,
  ReaderBlock,
  ReaderPayload,
  ReaderTarget,
  Story,
} from "../types";

interface ReaderDrawerProps {
  story: Story | null;
  article?: CompanyBlogPost | null;
  target?: ReaderTarget | null;
  onClose: () => void;
}

type ReaderTheme = "paper" | "sepia" | "night";
type ReaderMeasure = "compact" | "comfortable" | "wide";

const FONT_SIZES = [15, 17, 19, 21] as const;

const THEME_STYLES: Record<
  ReaderTheme,
  {
    shell: string;
    header: string;
    toolbar: string;
    card: string;
    text: string;
    soft: string;
    muted: string;
    rule: string;
    accent: string;
    chipActive: string;
    chipIdle: string;
    skeleton: string;
    scrollClass: string;
    noticeWarn: string;
    noticeInfo: string;
    noticeSwitch: string;
    toolbarFade: string;
  }
> = {
  paper: {
    shell: "bg-[#faf7f0] text-[#171614] border-[#171614]",
    header: "bg-[#fffdf8] border-[#171614]",
    toolbar: "bg-[#faf7f0] border-[#d5cdbd]",
    card: "bg-[#fffdf8] border-[#d5cdbd]",
    text: "text-[#171614]",
    soft: "text-[#3a3731]",
    muted: "text-[#5f5950]",
    rule: "border-[#d5cdbd]",
    accent: "text-[#8b1e24]",
    chipActive: "border-[#171614] bg-[#171614] text-[#faf7f0]",
    chipIdle: "border-[#d5cdbd] bg-[#fffdf8] text-[#3a3731] hover:border-[#171614]",
    skeleton: "bg-[#e7dfd0]",
    scrollClass: "editorial-scroll",
    noticeWarn: "border-[#8a5a00]/45 bg-[#8a5a00]/10 text-[#3a3731]",
    noticeInfo: "border-[#d5cdbd] bg-[#fffdf8] text-[#3a3731]",
    noticeSwitch: "border-[#1f5f3a]/40 bg-[#1f5f3a]/10 text-[#1c3d29]",
    toolbarFade: "from-[#faf7f0]",
  },
  sepia: {
    shell: "bg-[#f3ead8] text-[#241f18] border-[#3d3428]",
    header: "bg-[#ebe0ca] border-[#3d3428]",
    toolbar: "bg-[#f3ead8] border-[#cbbda2]",
    card: "bg-[#faf3e5] border-[#cbbda2]",
    text: "text-[#241f18]",
    soft: "text-[#3f372b]",
    muted: "text-[#5c5142]",
    rule: "border-[#cbbda2]",
    accent: "text-[#7d1b21]",
    chipActive: "border-[#241f18] bg-[#241f18] text-[#f3ead8]",
    chipIdle: "border-[#cbbda2] bg-[#faf3e5] text-[#3f372b] hover:border-[#241f18]",
    skeleton: "bg-[#dfd2b9]",
    scrollClass: "editorial-scroll",
    noticeWarn: "border-[#7a4f00]/45 bg-[#8a5a00]/12 text-[#3f372b]",
    noticeInfo: "border-[#cbbda2] bg-[#faf3e5] text-[#3f372b]",
    noticeSwitch: "border-[#1f5f3a]/45 bg-[#1f5f3a]/10 text-[#1d3e2a]",
    toolbarFade: "from-[#f3ead8]",
  },
  night: {
    shell: "bg-[#171614] text-[#f0eae0] border-[#4a453d]",
    header: "bg-[#1f1d1a] border-[#4a453d]",
    toolbar: "bg-[#171614] border-[#35312b]",
    card: "bg-[#22201c] border-[#3b362f]",
    text: "text-[#f0eae0]",
    soft: "text-[#d5cdc0]",
    muted: "text-[#aba294]",
    rule: "border-[#3b362f]",
    accent: "text-[#ea8e93]",
    chipActive: "border-[#f0eae0] bg-[#f0eae0] text-[#171614]",
    chipIdle: "border-[#454038] bg-[#22201c] text-[#d5cdc0] hover:border-[#f0eae0]",
    skeleton: "bg-[#2b2823]",
    scrollClass: "editorial-scroll-dark",
    noticeWarn: "border-[#d39c3b]/50 bg-[#d39c3b]/12 text-[#f0eae0]",
    noticeInfo: "border-[#454038] bg-[#22201c] text-[#d5cdc0]",
    noticeSwitch: "border-[#56b078]/45 bg-[#1f5f3a]/30 text-[#d8f3e2]",
    toolbarFade: "from-[#171614]",
  },
};

const MEASURE_CLASSES: Record<ReaderMeasure, string> = {
  compact: "max-w-[56ch]",
  comfortable: "max-w-[65ch]",
  wide: "max-w-[78ch]",
};

function readPref<T extends string | number>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(key);
    if (raw === null) return fallback;
    if (typeof fallback === "number") {
      const parsed = Number(raw);
      return (Number.isFinite(parsed) ? parsed : fallback) as T;
    }
    return raw as T;
  } catch {
    return fallback;
  }
}

function writePref(key: string, value: string | number) {
  try {
    window.localStorage.setItem(key, String(value));
  } catch {
    // ignore storage quota / privacy errors
  }
}

interface NormalizedSource {
  id: number;
  source_id: string;
  source_name: string;
  source_domain: string;
  url: string;
  is_primary?: boolean;
  reader_status?: string | null;
}

function normalizeAltSources(
  sources?: ReaderAlternateSource[] | null
): NormalizedSource[] {
  if (!sources?.length) return [];
  const seen = new Set<number>();
  const out: NormalizedSource[] = [];
  for (const s of sources) {
    const id = s.article_id ?? s.id;
    if (id === undefined || id === null || seen.has(id)) continue;
    seen.add(id);
    out.push({
      id,
      source_id: s.source_id || "",
      source_name: s.source_name || extractDomain(s.url),
      source_domain: s.source_domain || extractDomain(s.url),
      url: s.url,
      is_primary: s.is_primary,
      reader_status: s.reader_status,
    });
  }
  return out;
}

type GroupedBlock =
  | { kind: "single"; block: ReaderBlock; key: string }
  | { kind: "list"; items: ReaderBlock[]; key: string };

function groupBlocks(blocks: ReaderBlock[]): GroupedBlock[] {
  const groups: GroupedBlock[] = [];
  for (let i = 0; i < blocks.length; i++) {
    const blk = blocks[i];
    if (blk.type === "li") {
      const last = groups[groups.length - 1];
      if (last && last.kind === "list") {
        last.items.push(blk);
      } else {
        groups.push({ kind: "list", items: [blk], key: `ul-${i}` });
      }
    } else {
      groups.push({ kind: "single", block: blk, key: `b-${i}` });
    }
  }
  return groups;
}

function isAbortError(err: unknown): boolean {
  return (
    (err instanceof DOMException && err.name === "AbortError") ||
    (err instanceof Error && err.name === "AbortError")
  );
}

function displayLabel(sourceId: string, name: string, domain: string): string {
  if (sourceId === "hacker_news" && domain && domain !== "news.ycombinator.com") {
    return domain;
  }
  return name || domain || "Source";
}

function shortUrlHint(url: string): string {
  const safe = safeHttpUrl(url);
  if (!safe) return "";
  try {
    const parsed = new URL(safe);
    const segments = parsed.pathname.split("/").filter(Boolean);
    const last = segments[segments.length - 1];
    if (last && last.length >= 2 && !/^(index|article|post)\.?html?$/i.test(last)) {
      const cleaned = decodeURIComponent(last).replace(/\.[a-z0-9]{1,5}$/i, "");
      return cleaned.length > 14 ? `${cleaned.slice(0, 12)}…` : cleaned;
    }
    return parsed.hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

function buildAltPillLabels(sources: NormalizedSource[]): Record<number, string> {
  const baseById = new Map<number, string>();
  const counts = new Map<string, number>();
  for (const s of sources) {
    const base = displayLabel(s.source_id, s.source_name, s.source_domain);
    baseById.set(s.id, base);
    counts.set(base, (counts.get(base) || 0) + 1);
  }
  const seenCount = new Map<string, number>();
  const labels: Record<number, string> = {};
  for (const s of sources) {
    const base = baseById.get(s.id) || "Source";
    if ((counts.get(base) || 0) <= 1) {
      labels[s.id] = base;
    } else {
      const idx = (seenCount.get(base) || 0) + 1;
      seenCount.set(base, idx);
      const hint =
        s.source_domain && s.source_domain.toLowerCase() !== base.toLowerCase()
          ? s.source_domain
          : shortUrlHint(s.url);
      labels[s.id] = hint && hint.toLowerCase() !== base.toLowerCase()
        ? `${base} · ${hint}`
        : `${base} #${idx}`;
    }
  }
  return labels;
}

function fallbackCopyText(text: string): boolean {
  const prevActive = document.activeElement as HTMLElement | null;
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.left = "-9999px";
  textarea.style.top = "0";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  let ok = false;
  try {
    textarea.select();
    textarea.setSelectionRange(0, text.length);
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  } finally {
    document.body.removeChild(textarea);
    if (prevActive && typeof prevActive.focus === "function") {
      prevActive.focus({ preventScroll: true });
    }
  }
  return ok;
}

function inferUnavailableReason(payload: ReaderPayload): string {
  const url = payload.url || "";
  if (isGoogleNewsWrapper(url)) {
    return "This item links to a Google News RSS redirect wrapper rather than the publisher's direct article page. Try an alternate source above if available, or open the original link.";
  }
  if (isPdfUrl(url)) {
    return "This source is a PDF document. Open the original PDF to read the full paper or report.";
  }
  if (payload.http_status === 401 || payload.http_status === 402 || payload.http_status === 403 || payload.http_status === 405) {
    return `The publisher returned HTTP ${payload.http_status} (subscription, paywall, or automated-reader protection). We respect publisher access gates — open the original page directly or switch to an alternate source.`;
  }
  if (payload.status === "blocked") {
    return "This publisher restricts automated in-app extraction. Use an alternate source tab above, check the Hacker News thread below, or open the original article.";
  }
  if (payload.status === "error") {
    return "We couldn't extract clean article text right now (network timeout or unexpected page format). You can retry or open the original article.";
  }
  return "Only a brief excerpt was returned for this link. Open the original article or try an alternate source for full coverage.";
}

export const ReaderDrawer: React.FC<ReaderDrawerProps> = ({
  story,
  article,
  target,
  onClose,
}) => {
  const [payload, setPayload] = useState<ReaderPayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeArticleId, setActiveArticleId] = useState<number | null>(null);
  const [scrollProgress, setScrollProgress] = useState(0);
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");

  const [fontSize, setFontSize] = useState<number>(() => {
    const saved = readPref<number>("aitimes_reader_fontsize", 17);
    return FONT_SIZES.includes(saved as (typeof FONT_SIZES)[number]) ? saved : 17;
  });
  const [theme, setTheme] = useState<ReaderTheme>(() => {
    const saved = readPref<string>("aitimes_reader_theme", "paper");
    return saved === "sepia" || saved === "night" ? saved : "paper";
  });
  const [measure, setMeasure] = useState<ReaderMeasure>(() => {
    const saved = readPref<string>("aitimes_reader_measure", "comfortable");
    return saved === "compact" || saved === "wide" ? saved : "comfortable";
  });

  const titleId = useId();
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const commentsRef = useRef<HTMLElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const reqSeqRef = useRef(0);
  const copyTimerRef = useRef<number | null>(null);

  const isOpen = Boolean(story || article || target);
  const { containerRef, initialFocusRef } = useDrawerA11y(isOpen, onClose);

  // Unified initial metadata from whichever prop was supplied
  const resolvedClusterId =
    story?.cluster_id ?? target?.clusterId ?? article?.cluster_id ?? null;
  const resolvedArticleId =
    target?.articleId ?? article?.id ?? story?.sources[0]?.id ?? null;
  const fallbackTitle =
    story?.headline ?? target?.title ?? article?.title ?? "";
  const fallbackDate =
    story?.primary_date ?? target?.publishedAt ?? article?.published_at ?? "";
  const fallbackRegion =
    story?.region ?? target?.region ?? article?.region ?? target?.company ?? article?.company ?? "Global";
  const fallbackUrl =
    story?.sources[0]?.url ?? target?.url ?? article?.url ?? "";
  const fallbackSourceName =
    story?.sources[0]?.source_name ??
    target?.sourceName ??
    article?.source_name ??
    extractDomain(fallbackUrl);
  const fallbackSourceId =
    story?.sources[0]?.source_id ?? target?.sourceId ?? article?.source_id ?? "";
  const fallbackCompany = target?.company ?? article?.company ?? null;
  const fallbackIsOfficialBlog =
    target?.isOfficialBlog === true ||
    (Boolean(article) && !story && !target);

  const initialKey = isOpen
    ? `${story ? `c:${story.cluster_id}` : target ? `t:${target.clusterId ?? "n"}:${target.articleId}` : `a:${article!.cluster_id ?? "n"}:${article!.id}`}`
    : "";

  const resetScroll = useCallback(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = 0;
    setScrollProgress(0);
  }, []);

  const cancelPending = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
  }, []);

  // Load initial article/cluster when opened or switched
  useEffect(() => {
    cancelPending();
    if (!isOpen) {
      setPayload(null);
      setActiveArticleId(null);
      setError(null);
      setLoading(false);
      setScrollProgress(0);
      return;
    }

    // Clear stale content immediately and reset scroll
    setPayload(null);
    setError(null);
    setActiveArticleId(resolvedArticleId);
    setLoading(true);
    resetScroll();

    const seq = ++reqSeqRef.current;
    const controller = new AbortController();
    abortRef.current = controller;

    (async () => {
      try {
        const data =
          resolvedClusterId !== null && resolvedClusterId !== undefined
            ? await fetchClusterReader(resolvedClusterId, false, controller.signal)
            : resolvedArticleId !== null
            ? await fetchArticleReader(resolvedArticleId, undefined, false, controller.signal)
            : null;
        if (seq !== reqSeqRef.current || controller.signal.aborted) return;
        if (!data) {
          throw new Error("No article identifier available for reader.");
        }
        setPayload(data);
        setActiveArticleId(data.article_id);
        resetScroll();
      } catch (e) {
        if (seq !== reqSeqRef.current || isAbortError(e)) return;
        setError(e instanceof Error ? e.message : "Failed to load article reader");
      } finally {
        if (seq === reqSeqRef.current) {
          setLoading(false);
        }
      }
    })();

    return () => {
      controller.abort();
    };
  }, [initialKey, isOpen, resolvedClusterId, resolvedArticleId, cancelPending, resetScroll]);

  useEffect(() => {
    return () => {
      cancelPending();
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, [cancelPending]);

  const loadArticle = async (articleId: number, refresh = false) => {
    cancelPending();
    const seq = ++reqSeqRef.current;
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      setLoading(true);
      setError(null);
      setActiveArticleId(articleId);
      if (!refresh) setPayload(null);
      resetScroll();
      const clusterIdForReq = payload?.cluster_id ?? resolvedClusterId;
      const data = await fetchArticleReader(
        articleId,
        clusterIdForReq ?? undefined,
        refresh,
        controller.signal
      );
      if (seq !== reqSeqRef.current || controller.signal.aborted) return;
      setPayload(data);
      setActiveArticleId(data.article_id);
      resetScroll();
    } catch (e) {
      if (seq !== reqSeqRef.current || isAbortError(e)) return;
      setError(e instanceof Error ? e.message : "Could not load selected source");
    } finally {
      if (seq === reqSeqRef.current) {
        setLoading(false);
      }
    }
  };

  const retryCurrent = () => {
    const idToRetry = activeArticleId ?? payload?.article_id ?? resolvedArticleId;
    if (idToRetry !== null) {
      loadArticle(idToRetry, true);
    } else if (resolvedClusterId !== null) {
      cancelPending();
      const seq = ++reqSeqRef.current;
      const controller = new AbortController();
      abortRef.current = controller;
      setLoading(true);
      setError(null);
      fetchClusterReader(resolvedClusterId, true, controller.signal)
        .then((data) => {
          if (seq !== reqSeqRef.current || controller.signal.aborted) return;
          setPayload(data);
          setActiveArticleId(data.article_id);
          resetScroll();
        })
        .catch((e) => {
          if (seq !== reqSeqRef.current || isAbortError(e)) return;
          setError(e instanceof Error ? e.message : "Retry failed");
        })
        .finally(() => {
          if (seq === reqSeqRef.current) setLoading(false);
        });
    }
  };

  const handleScroll = () => {
    const el = bodyRef.current;
    if (!el) return;
    const max = el.scrollHeight - el.clientHeight;
    if (max <= 0) {
      setScrollProgress(0);
      return;
    }
    setScrollProgress(Math.min(100, Math.max(0, (el.scrollTop / max) * 100)));
  };

  const handleCopyLink = async () => {
    const safeUrl = safeHttpUrl(payload?.url || fallbackUrl);
    if (!safeUrl) return;
    let ok = false;
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(safeUrl);
        ok = true;
      }
    } catch {
      ok = false;
    }
    if (!ok) {
      ok = fallbackCopyText(safeUrl);
    }
    setCopyState(ok ? "copied" : "failed");
    if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    copyTimerRef.current = window.setTimeout(() => setCopyState("idle"), 1800);
  };

  const cycleFontSize = (delta: -1 | 1) => {
    const idx = FONT_SIZES.indexOf(fontSize as (typeof FONT_SIZES)[number]);
    const nextIdx = Math.min(FONT_SIZES.length - 1, Math.max(0, (idx === -1 ? 1 : idx) + delta));
    const next = FONT_SIZES[nextIdx];
    setFontSize(next);
    writePref("aitimes_reader_fontsize", next);
  };

  const selectTheme = (next: ReaderTheme) => {
    setTheme(next);
    writePref("aitimes_reader_theme", next);
  };

  const selectMeasure = (next: ReaderMeasure) => {
    setMeasure(next);
    writePref("aitimes_reader_measure", next);
  };

  const altSources = useMemo<NormalizedSource[]>(() => {
    const fromPayload = normalizeAltSources(payload?.alternate_sources);
    const fromTarget = normalizeAltSources(target?.alternateSources);
    if (
      fromTarget.length > 0 &&
      (resolvedClusterId === null || resolvedClusterId === undefined)
    ) {
      return normalizeAltSources([
        ...(target?.alternateSources || []),
        ...(payload?.alternate_sources || []),
      ]);
    }
    if (fromPayload.length > 0) return fromPayload;
    if (story?.sources?.length) {
      return story.sources.map((s) => ({
        id: s.id,
        source_id: s.source_id,
        source_name: s.source_name,
        source_domain: s.source_domain,
        url: s.url,
        is_primary: s.is_primary === 1,
        reader_status: null,
      }));
    }
    return fromTarget;
  }, [payload?.alternate_sources, story?.sources, target?.alternateSources, resolvedClusterId]);

  const altPillLabels = useMemo(
    () => buildAltPillLabels(altSources),
    [altSources]
  );

  const groupedBlocks = useMemo(
    () => groupBlocks(payload?.blocks || []),
    [payload?.blocks]
  );

  if (!isOpen) return null;

  const t = THEME_STYLES[theme];
  const currentUrl = safeHttpUrl(payload?.url || fallbackUrl);
  const switchedFromUrl = safeHttpUrl(payload?.switched_from?.url);
  const arxivHtmlUrl = safeHttpUrl(payload?.extra_links?.arxiv_html);
  const arxivPdfUrl = safeHttpUrl(payload?.extra_links?.arxiv_pdf);
  const hnUrl = safeHttpUrl(payload?.extra_links?.hn_discussion);

  const isOfficialBlog =
    payload?.is_official_blog !== undefined
      ? payload.is_official_blog
      : fallbackIsOfficialBlog;
  const activeRegion = payload?.region || fallbackRegion;
  const activeSourceName = payload
    ? displayLabel(
        payload.source_id,
        payload.source_name,
        payload.source_domain || extractDomain(payload.url)
      )
    : displayLabel(fallbackSourceId, fallbackSourceName, extractDomain(fallbackUrl));
  const activeDomain = payload?.source_domain || extractDomain(payload?.url || fallbackUrl);
  const activeDate = (payload?.published_at || fallbackDate || "").slice(0, 10);

  const isArxiv = Boolean(
    payload && (payload.source_id === "arxiv_api" || isArxivUrl(payload.url))
  );

  const statusBadge = (() => {
    if (!payload) return null;
    if (payload.switched_from) {
      return {
        label: "Alternate source",
        cls: "border-[#1f5f3a]/50 bg-[#1f5f3a]/12 text-[#1f5f3a]",
        sepiaCls: "border-[#1f5f3a]/50 bg-[#1f5f3a]/10 text-[#1d3e2a]",
        darkCls: "border-[#56b078]/50 bg-[#1f5f3a]/30 text-[#c9f0d7]",
      };
    }
    if (isArxiv && payload.status === "ok") {
      return {
        label: "arXiv Abstract",
        cls: "border-[#8a5a00]/45 bg-[#8a5a00]/10 text-[#8a5a00]",
        sepiaCls: "border-[#6b4600]/45 bg-[#8a5a00]/10 text-[#6b4600]",
        darkCls: "border-[#d39c3b]/50 bg-[#d39c3b]/15 text-[#f0cf8e]",
      };
    }
    if (payload.status === "ok" && payload.blocks.length > 0) {
      return {
        label: "Full text",
        cls: "border-[#1f5f3a]/45 bg-[#1f5f3a]/10 text-[#1f5f3a]",
        sepiaCls: "border-[#1f5f3a]/45 bg-[#1f5f3a]/10 text-[#1d3e2a]",
        darkCls: "border-[#56b078]/50 bg-[#1f5f3a]/25 text-[#c9f0d7]",
      };
    }
    if (payload.status === "blocked") {
      return {
        label: payload.http_status ? `Blocked (HTTP ${payload.http_status})` : "Blocked",
        cls: "border-[#8a5a00]/50 bg-[#8a5a00]/12 text-[#8a5a00]",
        sepiaCls: "border-[#6b4600]/50 bg-[#8a5a00]/12 text-[#6b4600]",
        darkCls: "border-[#d39c3b]/50 bg-[#d39c3b]/20 text-[#f0cf8e]",
      };
    }
    if (payload.status === "error") {
      return {
        label: payload.http_status ? `Error (HTTP ${payload.http_status})` : "Error",
        cls: "border-[#8b1e24]/50 bg-[#8b1e24]/10 text-[#8b1e24]",
        sepiaCls: "border-[#7d1b21]/50 bg-[#7d1b21]/10 text-[#7d1b21]",
        darkCls: "border-[#ea8e93]/50 bg-[#8b1e24]/25 text-[#f5b4b8]",
      };
    }
    return {
      label: payload.http_status ? `Partial excerpt (HTTP ${payload.http_status})` : "Partial excerpt",
      cls: "border-[#8a5a00]/45 bg-[#8a5a00]/10 text-[#8a5a00]",
      sepiaCls: "border-[#6b4600]/45 bg-[#8a5a00]/10 text-[#6b4600]",
      darkCls: "border-[#d39c3b]/50 bg-[#d39c3b]/15 text-[#f0cf8e]",
    };
  })();

  const showNoticeCard = Boolean(
    payload &&
      (payload.blocks.length === 0 ||
        payload.status === "blocked" ||
        payload.status === "error" ||
        (payload.status === "partial" && payload.word_count < 80))
  );

  const otherAltSources = altSources.filter((s) => s.id !== (payload?.article_id ?? activeArticleId));

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-ink/50 backdrop-blur-[1px]"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={`relative flex h-full w-full max-w-3xl flex-col border-l-2 shadow-2xl transition-colors ${t.shell}`}
      >
        {/* Header (compact on mobile) */}
        <header className={`border-b-2 px-4 py-3 sm:px-5 sm:py-4 ${t.header}`}>
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11px] uppercase tracking-[0.08em]">
                <span className={`inline-flex items-center gap-1 font-semibold ${t.accent}`}>
                  <BookOpen className="h-3 w-3 shrink-0" /> Reader
                </span>
                {activeRegion && <span className={t.muted}>· {activeRegion}</span>}
                {isOfficialBlog && (
                  <span
                    className={`border px-1.5 py-0.5 text-[11px] font-semibold ${
                      theme === "night"
                        ? "border-[#56b078]/45 text-[#c9f0d7]"
                        : "border-[#1f5f3a]/40 text-[#1f5f3a]"
                    }`}
                  >
                    Official Blog
                  </span>
                )}
                {statusBadge && (
                  <span
                    className={`border px-1.5 py-0.25 text-[11px] font-semibold normal-case tracking-normal ${
                      theme === "night"
                        ? statusBadge.darkCls
                        : theme === "sepia"
                        ? statusBadge.sepiaCls
                        : statusBadge.cls
                    }`}
                  >
                    {statusBadge.label}
                  </span>
                )}
                {payload?.read_minutes ? (
                  <span className={`inline-flex items-center gap-1 ${t.muted}`}>
                    <Clock className="h-3 w-3" /> {payload.read_minutes} min
                  </span>
                ) : null}
                {payload?.cached && (
                  <span className={`hidden sm:inline border px-1.5 text-[11px] ${t.rule} ${t.muted}`}>
                    Cached
                  </span>
                )}
              </div>
              <h2
                id={titleId}
                className={`mt-1 font-display text-lg sm:text-2xl font-bold leading-snug line-clamp-2 sm:line-clamp-none ${t.text}`}
              >
                {payload?.title || fallbackTitle}
              </h2>
              <div className={`mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 font-mono text-[11px] ${t.muted}`}>
                <span className="font-medium">{activeSourceName}</span>
                {activeDate && <span>· {activeDate}</span>}
                {payload?.author && <span className="hidden sm:inline">· By {payload.author}</span>}
                {payload && payload.word_count > 0 && (
                  <span>· {payload.word_count.toLocaleString()} words</span>
                )}
              </div>
            </div>

            <button
              ref={initialFocusRef}
              type="button"
              onClick={onClose}
              aria-label="Close reader"
              className={`shrink-0 border p-1.5 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson ${t.chipIdle}`}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </header>

        {/* Reading progress bar */}
        <div className={`h-[3px] w-full ${theme === "night" ? "bg-[#2b2823]" : "bg-[#e3dac8]"}`}>
          <div
            className="h-full bg-[#8b1e24] transition-[width] duration-150"
            style={{ width: `${scrollProgress}%` }}
            aria-hidden="true"
          />
        </div>

        {/* Source Switcher + Compact Reading Comfort Toolbar */}
        <div className={`border-b px-4 py-2 sm:px-5 space-y-2 ${t.toolbar}`}>
          {/* Row 1: Alternate sources & primary actions */}
          <div className="flex items-center justify-between gap-2">
            <div className="relative min-w-0 flex-1 overflow-hidden">
              <div
                className={`no-scrollbar flex min-w-0 w-full items-center gap-1.5 overflow-x-auto pb-0.5 ${
                  altSources.length > 1 ? "pr-6" : ""
                }`}
              >
                {altSources.length > 0 ? (
                  altSources.map((src) => {
                    const active = (payload?.article_id ?? activeArticleId) === src.id;
                    const label =
                      altPillLabels[src.id] ||
                      displayLabel(src.source_id, src.source_name, src.source_domain);
                    const safeAltUrl = safeHttpUrl(src.url);
                    const tooltip = [
                      src.reader_status
                        ? `${src.source_name} (status: ${src.reader_status})`
                        : src.source_name,
                      safeAltUrl || src.url,
                    ]
                      .filter(Boolean)
                      .join(" — ");
                    return (
                      <button
                        key={src.id}
                        type="button"
                        disabled={loading}
                        onClick={() => loadArticle(src.id, false)}
                        className={[
                          "shrink-0 border px-2 py-1 font-mono text-[11px] transition-colors disabled:opacity-50",
                          active ? t.chipActive : t.chipIdle,
                        ].join(" ")}
                        title={tooltip}
                      >
                        {label}
                        {src.reader_status === "ok" && !active ? (
                          <span
                            className={`ml-1 inline-block h-1.5 w-1.5 rounded-full ${
                              theme === "night" ? "bg-[#56b078]" : "bg-[#1f5f3a]"
                            }`}
                          />
                        ) : src.reader_status === "blocked" && !active ? (
                          <span
                            className={`ml-1 inline-block h-1.5 w-1.5 rounded-full ${
                              theme === "night" ? "bg-[#d39c3b]" : "bg-[#8a5a00]"
                            }`}
                          />
                        ) : null}
                      </button>
                    );
                  })
                ) : (
                  <span className={`shrink-0 border px-2 py-1 font-mono text-[11px] ${t.chipActive}`}>
                    {isOfficialBlog && fallbackCompany
                      ? `${fallbackCompany} · Official Blog`
                      : activeSourceName}
                  </span>
                )}
              </div>
              {altSources.length > 1 && (
                <div
                  aria-hidden="true"
                  className={`pointer-events-none absolute inset-y-0 right-0 w-6 bg-gradient-to-l ${t.toolbarFade} to-transparent`}
                />
              )}
            </div>

            <div className="flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                onClick={handleCopyLink}
                disabled={!currentUrl}
                className={`inline-flex items-center gap-1 border px-2 py-1 font-mono text-[11px] transition-colors disabled:opacity-40 ${t.chipIdle}`}
                title={
                  copyState === "copied"
                    ? "Copied article URL"
                    : copyState === "failed"
                    ? "Copy failed"
                    : "Copy article URL"
                }
                aria-label={
                  copyState === "copied"
                    ? "Copied article URL"
                    : copyState === "failed"
                    ? "Copy article URL failed"
                    : "Copy article URL"
                }
              >
                {copyState === "copied" ? (
                  <Check
                    className={`h-3 w-3 ${
                      theme === "night" ? "text-[#56b078]" : "text-[#1f5f3a]"
                    }`}
                  />
                ) : copyState === "failed" ? (
                  <AlertTriangle
                    className={`h-3 w-3 ${
                      theme === "night"
                        ? "text-[#ea8e93]"
                        : theme === "sepia"
                        ? "text-[#7d1b21]"
                        : "text-[#8b1e24]"
                    }`}
                  />
                ) : (
                  <Copy className="h-3 w-3" />
                )}
                <span className="hidden sm:inline">
                  {copyState === "copied"
                    ? "Copied"
                    : copyState === "failed"
                    ? "Failed"
                    : "Copy"}
                </span>
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={retryCurrent}
                className={`inline-flex items-center gap-1 border px-2 py-1 font-mono text-[11px] uppercase disabled:opacity-40 ${t.chipIdle}`}
                title="Re-fetch article text from source"
                aria-label="Refresh article"
              >
                <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
                <span className="hidden sm:inline">Refresh</span>
              </button>
              {currentUrl && (
                <a
                  href={currentUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 border border-[#171614] bg-[#8b1e24] px-2.5 py-1 font-sans text-[11px] font-semibold text-white hover:bg-[#74181d]"
                >
                  <span className="hidden sm:inline">Open original</span>
                  <span className="sm:hidden">Original</span>
                  <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>
          </div>

          {/* Row 2: Reading comfort controls */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
            <div className="flex items-center gap-1.5" role="group" aria-label="Text size">
              <span className={`font-mono text-[11px] uppercase ${t.muted}`}>Size</span>
              <button
                type="button"
                onClick={() => cycleFontSize(-1)}
                disabled={fontSize <= FONT_SIZES[0]}
                className={`border px-1.5 py-0.5 font-mono text-[11px] font-semibold disabled:opacity-35 ${t.chipIdle}`}
                aria-label="Decrease font size"
              >
                A-
              </button>
              <span className={`w-7 text-center font-mono text-[11px] ${t.soft}`}>
                {fontSize}
              </span>
              <button
                type="button"
                onClick={() => cycleFontSize(1)}
                disabled={fontSize >= FONT_SIZES[FONT_SIZES.length - 1]}
                className={`border px-1.5 py-0.5 font-mono text-[11px] font-semibold disabled:opacity-35 ${t.chipIdle}`}
                aria-label="Increase font size"
              >
                A+
              </button>
            </div>

            <div className="hidden sm:flex items-center gap-1" role="group" aria-label="Reading width">
              <span className={`mr-1 font-mono text-[11px] uppercase ${t.muted}`}>Width</span>
              {(["compact", "comfortable", "wide"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => selectMeasure(m)}
                  className={`border px-2 py-0.5 font-mono text-[11px] capitalize ${
                    measure === m ? t.chipActive : t.chipIdle
                  }`}
                >
                  {m === "comfortable" ? "Normal" : m}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1" role="group" aria-label="Reading theme">
              <span className={`mr-1 font-mono text-[11px] uppercase ${t.muted}`}>Theme</span>
              {(["paper", "sepia", "night"] as const).map((th) => (
                <button
                  key={th}
                  type="button"
                  onClick={() => selectTheme(th)}
                  className={`border px-2 py-0.5 font-mono text-[11px] capitalize ${
                    theme === th ? t.chipActive : t.chipIdle
                  }`}
                >
                  {th}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Reading Body */}
        <div
          ref={bodyRef}
          onScroll={handleScroll}
          className={`flex-1 overflow-y-auto px-5 sm:px-8 py-6 ${t.scrollClass}`}
        >
          {loading ? (
            <div className={`mx-auto ${MEASURE_CLASSES[measure]} space-y-4 animate-pulse`} aria-busy="true">
              <div className={`h-4 w-1/3 ${t.skeleton}`} />
              <div className={`h-7 w-11/12 ${t.skeleton}`} />
              <div className={`h-7 w-3/4 ${t.skeleton}`} />
              <div className="pt-4 space-y-3">
                <div className={`h-4 w-full ${t.skeleton}`} />
                <div className={`h-4 w-[96%] ${t.skeleton}`} />
                <div className={`h-4 w-[92%] ${t.skeleton}`} />
                <div className={`h-4 w-5/6 ${t.skeleton}`} />
              </div>
              <div className="pt-3 space-y-3">
                <div className={`h-4 w-full ${t.skeleton}`} />
                <div className={`h-4 w-[94%] ${t.skeleton}`} />
                <div className={`h-4 w-[89%] ${t.skeleton}`} />
                <div className={`h-4 w-2/3 ${t.skeleton}`} />
              </div>
              <p className={`pt-2 font-mono text-[11px] uppercase tracking-wider ${t.muted}`}>
                Extracting readable article text…
              </p>
            </div>
          ) : error ? (
            <div className={`mx-auto ${MEASURE_CLASSES[measure]} border p-5 space-y-3 ${t.noticeWarn}`} role="alert">
              <div className="flex items-start gap-2.5">
                <AlertTriangle
                  className={`mt-0.5 h-5 w-5 shrink-0 ${
                    theme === "night"
                      ? "text-[#ea8e93]"
                      : theme === "sepia"
                      ? "text-[#7d1b21]"
                      : "text-[#8b1e24]"
                  }`}
                />
                <div>
                  <h3 className={`font-display text-lg font-bold ${t.text}`}>
                    Could not load article in reader
                  </h3>
                  <p className={`mt-1 text-sm leading-relaxed ${t.soft}`}>{error}</p>
                </div>
              </div>
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  type="button"
                  onClick={retryCurrent}
                  className={`inline-flex items-center gap-1.5 border px-3 py-1.5 font-sans text-xs font-semibold ${t.chipActive}`}
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Retry
                </button>
                {currentUrl && (
                  <a
                    href={currentUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 border border-[#171614] bg-[#8b1e24] px-3 py-1.5 font-sans text-xs font-semibold text-white hover:bg-[#74181d]"
                  >
                    Open Original Article <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                )}
              </div>
            </div>
          ) : payload ? (
            <div className={`mx-auto ${MEASURE_CLASSES[measure]} space-y-5`}>
              {/* Auto-switched alternate source banner */}
              {payload.switched_from && (
                <div className={`flex items-start gap-2.5 border px-4 py-3 text-[13px] leading-relaxed ${t.noticeSwitch}`}>
                  <ArrowRightLeft className="mt-0.5 h-4 w-4 shrink-0" />
                  <div className="space-y-1">
                    <p>
                      Original link (<strong>{payload.switched_from.source_name}</strong>) was
                      unavailable or wrapped ({payload.switched_from.reason}) — showing{" "}
                      {payload.status === "ok" ? "full text" : "a longer excerpt"} from{" "}
                      {payload.source_name === "Hacker News" && payload.url ? (
                        <>
                          <strong>{extractDomain(payload.url)}</strong> (via Hacker News)
                        </>
                      ) : (
                        <strong>{payload.source_name}</strong>
                      )}{" "}
                      covering the same story.
                    </p>
                    {switchedFromUrl && (
                      <a
                        href={switchedFromUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 font-mono text-[11px] underline underline-offset-2 hover:opacity-80"
                      >
                        Open original {payload.switched_from.source_name} link
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                </div>
              )}

              {/* Reader Notice Card for blocked / error / empty / very short partial */}
              {showNoticeCard ? (
                <div className={`border p-4 sm:p-5 space-y-3 ${t.noticeWarn}`}>
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
                    <div className="space-y-1">
                      <h3 className={`font-display text-lg font-bold leading-snug ${t.text}`}>
                        {payload.status === "blocked"
                          ? "Publisher blocks automated readers"
                          : payload.status === "error"
                          ? "Reader extraction failed"
                          : isGoogleNewsWrapper(payload.url)
                          ? "External Google News redirect link"
                          : "Full text unavailable in-app"}
                      </h3>
                      <p className={`text-[13.5px] leading-relaxed ${t.soft}`}>
                        {payload.message || inferUnavailableReason(payload)}
                      </p>
                    </div>
                  </div>

                  {otherAltSources.length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      <div className={`font-mono text-[11px] uppercase tracking-wider ${t.muted}`}>
                        Try an alternate source covering this story:
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {otherAltSources.map((src) => (
                          <button
                            key={`card-alt-${src.id}`}
                            type="button"
                            onClick={() => loadArticle(src.id, false)}
                            className={`border px-2.5 py-1 font-mono text-[11px] ${t.chipIdle}`}
                          >
                            {altPillLabels[src.id] ||
                              displayLabel(src.source_id, src.source_name, src.source_domain)}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    {currentUrl && (
                      <a
                        href={currentUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 border border-[#171614] bg-[#8b1e24] px-3 py-1.5 font-sans text-xs font-semibold text-white hover:bg-[#74181d]"
                      >
                        Open Original Article <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                    <button
                      type="button"
                      onClick={retryCurrent}
                      className={`inline-flex items-center gap-1.5 border px-3 py-1.5 font-sans text-xs font-semibold ${t.chipIdle}`}
                    >
                      <RefreshCw className="h-3.5 w-3.5" /> Retry
                    </button>
                    {payload.comments.length > 0 ? (
                      <button
                        type="button"
                        onClick={() => commentsRef.current?.scrollIntoView({ behavior: "smooth" })}
                        className={`inline-flex items-center gap-1.5 border px-3 py-1.5 font-sans text-xs font-semibold ${t.chipIdle}`}
                      >
                        <MessageSquare className="h-3.5 w-3.5" /> Hacker News Discussion ({payload.comments.length})
                      </button>
                    ) : hnUrl ? (
                      <a
                        href={hnUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className={`inline-flex items-center gap-1.5 border px-3 py-1.5 font-sans text-xs font-semibold ${t.chipIdle}`}
                      >
                        <MessageSquare className="h-3.5 w-3.5" /> Hacker News Discussion <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : null}
                  </div>
                </div>
              ) : payload.message && !payload.switched_from ? (
                <div className={`flex items-start gap-2 border px-3.5 py-2.5 text-[13px] leading-relaxed ${t.noticeInfo}`}>
                  <span>{payload.message}</span>
                </div>
              ) : null}

              {/* arXiv extra action links */}
              {(arxivHtmlUrl || arxivPdfUrl) && (
                <div className="flex flex-wrap gap-2">
                  {arxivHtmlUrl && (
                    <a
                      href={arxivHtmlUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={`inline-flex items-center gap-1.5 border px-3 py-1.5 font-mono text-[11px] uppercase ${t.chipIdle}`}
                    >
                      <FileText className="h-3.5 w-3.5" /> Open arXiv HTML
                    </a>
                  )}
                  {arxivPdfUrl && (
                    <a
                      href={arxivPdfUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={`inline-flex items-center gap-1.5 border px-3 py-1.5 font-mono text-[11px] uppercase ${t.chipIdle}`}
                    >
                      <FileText className="h-3.5 w-3.5" /> Open arXiv PDF
                    </a>
                  )}
                </div>
              )}

              {/* Extracted safe prose blocks with semantic <ul><li> */}
              {groupedBlocks.length > 0 && (
                <div
                  className={`space-y-4 font-serif leading-[1.74] ${t.text}`}
                  style={{ fontSize: `${fontSize}px` }}
                >
                  {groupedBlocks.map((entry) => {
                    if (entry.kind === "list") {
                      return (
                        <ul
                          key={entry.key}
                          className={`list-disc space-y-2 pl-6 ${
                            theme === "night" ? "marker:text-[#ea8e93]" : "marker:text-[#8b1e24]"
                          }`}
                        >
                          {entry.items.map((item, idx) => (
                            <li key={`${entry.key}-${idx}`} className="pl-1">
                              {item.text}
                            </li>
                          ))}
                        </ul>
                      );
                    }
                    const { block } = entry;
                    if (block.type === "h2") {
                      return (
                        <h3
                          key={entry.key}
                          className={`pt-4 font-display text-[1.28em] font-bold leading-snug ${t.text}`}
                        >
                          {block.text}
                        </h3>
                      );
                    }
                    if (block.type === "quote") {
                      return (
                        <blockquote
                          key={entry.key}
                          className={`border-l-2 pl-4 italic ${
                            theme === "night" ? "border-[#ea8e93]" : "border-[#8b1e24]"
                          } ${t.soft}`}
                        >
                          {block.text}
                        </blockquote>
                      );
                    }
                    return <p key={entry.key}>{block.text}</p>;
                  })}
                </div>
              )}

              {/* Attribution footer */}
              {payload.word_count > 0 && (
                <p className={`pt-4 border-t font-mono text-[11px] uppercase tracking-wider ${t.rule} ${t.muted}`}>
                  Extracted {payload.word_count.toLocaleString()} words · Attributed to{" "}
                  {currentUrl ? (
                    <a
                      href={currentUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline hover:opacity-80"
                    >
                      {activeDomain}
                    </a>
                  ) : (
                    <span>{activeDomain}</span>
                  )}
                </p>
              )}

              {/* Top Hacker News Comments & always-visible HN discussion link */}
              {(payload.comments.length > 0 || hnUrl) && (
                <section ref={commentsRef} className={`mt-8 border-t-2 pt-5 ${t.rule}`}>
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <h4 className={`inline-flex items-center gap-1.5 font-sans text-xs font-extrabold uppercase tracking-[0.12em] ${t.accent}`}>
                      <MessageSquare className="h-3.5 w-3.5" />
                      {payload.comments.length > 0
                        ? `Top Hacker News Comments (${payload.comments.length})`
                        : "Hacker News Discussion"}
                    </h4>
                    {hnUrl && (
                      <a
                        href={hnUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className={`inline-flex items-center gap-1 font-mono text-[11px] uppercase underline underline-offset-2 ${t.muted} hover:opacity-80`}
                      >
                        Full HN thread <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                  {payload.comments.length > 0 ? (
                    <div className="space-y-3">
                      {payload.comments.map((c, idx) => (
                        <div
                          key={c.id || `hn-${idx}-${c.author}`}
                          className={`border p-3.5 font-sans text-[13.5px] leading-relaxed ${t.card} ${t.soft}`}
                        >
                          <div className={`mb-1 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] ${t.muted}`}>
                            <span className={`font-semibold ${t.text}`}>{c.author}</span>
                            <span>
                              {c.created_at || ""}
                              {c.reply_count && c.reply_count > 0
                                ? ` · ${c.reply_count} replies`
                                : ""}
                            </span>
                          </div>
                          <p className="whitespace-pre-line">{c.text}</p>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className={`font-serif text-sm ${t.muted}`}>
                      No cached comment preview for this article — open the full Hacker News thread
                      to read the discussion.
                    </p>
                  )}
                </section>
              )}
            </div>
          ) : null}
        </div>
      </aside>
    </div>
  );
};
