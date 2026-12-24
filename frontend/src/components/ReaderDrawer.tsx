import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Clock,
  ExternalLink,
  FileText,
  MessageSquare,
  RefreshCw,
  X,
} from "lucide-react";
import { fetchArticleReader, fetchClusterReader } from "../api";
import type { CompanyBlogPost, ReaderPayload, Story } from "../types";

interface ReaderDrawerProps {
  story: Story | null;
  article?: CompanyBlogPost | null;
  onClose: () => void;
}

export const ReaderDrawer: React.FC<ReaderDrawerProps> = ({ story, article, onClose }) => {
  const [payload, setPayload] = useState<ReaderPayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeArticleId, setActiveArticleId] = useState<number | null>(null);

  const isOpen = Boolean(story || article);

  useEffect(() => {
    if (!story && !article) {
      setPayload(null);
      setActiveArticleId(null);
      setError(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        setLoading(true);
        setError(null);
        const data = story
          ? await fetchClusterReader(story.cluster_id, false)
          : await fetchArticleReader(article!.id, undefined, false);
        if (!cancelled) {
          setPayload(data);
          setActiveArticleId(data.article_id);
        }
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Failed to load article reader");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [story, article]);

  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const fallbackTitle = story ? story.headline : article!.title;
  const fallbackDate = story ? story.primary_date : article!.published_at;
  const fallbackRegion = story ? story.region : article!.company;
  const fallbackUrl = story ? story.sources[0]?.url || "#" : article!.url;
  const fallbackSourceName = story ? story.sources[0]?.source_name : article!.source_name;

  const loadArticle = async (articleId: number, refresh = false) => {
    try {
      setLoading(true);
      setError(null);
      setActiveArticleId(articleId);
      const data = await fetchArticleReader(articleId, story?.cluster_id, refresh);
      setPayload(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load selected source");
    } finally {
      setLoading(false);
    }
  };

  const displayLabel = (sourceId: string, name: string, domain: string) =>
    sourceId === "hacker_news" && domain !== "news.ycombinator.com" ? domain : name;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-ink/45 backdrop-blur-[1px]"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside className="relative flex h-full w-full max-w-3xl flex-col border-l-2 border-ink bg-paper shadow-2xl">
        {/* Sticky Header */}
        <div className="flex items-start justify-between gap-3 border-b-2 border-ink bg-card px-5 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] uppercase tracking-[0.12em] text-crimson">
              <span className="inline-flex items-center gap-1 font-semibold">
                <BookOpen className="h-3 w-3" /> In-App Reader
              </span>
              <span className="text-muted">· {fallbackRegion}</span>
              {payload?.read_minutes ? (
                <span className="inline-flex items-center gap-1 text-muted">
                  · <Clock className="h-2.5 w-2.5" /> {payload.read_minutes} min read
                </span>
              ) : null}
              {payload?.cached && (
                <span className="border border-rule px-1 text-[9px] text-muted">Cached</span>
              )}
            </div>
            <h2 className="mt-1 font-display text-xl sm:text-2xl font-bold leading-snug text-ink">
              {payload?.title || fallbackTitle}
            </h2>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10.5px] text-muted">
              <span>
                {payload
                  ? displayLabel(payload.source_id, payload.source_name, payload.source_domain)
                  : fallbackSourceName}
              </span>
              <span>· {(payload?.published_at || fallbackDate).slice(0, 10)}</span>
              {payload?.author && <span>· By {payload.author}</span>}
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close reader"
            className="shrink-0 border border-rule bg-paper p-1.5 text-ink hover:border-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Source Switcher + Actions */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule bg-paper px-5 py-2.5">
          <div className="flex flex-wrap items-center gap-1.5">
            {story
              ? (payload?.alternate_sources?.length
                  ? payload.alternate_sources
                  : story.sources
                ).map((src) => {
                  const active = activeArticleId === src.id;
                  return (
                    <button
                      key={src.id}
                      type="button"
                      disabled={loading}
                      onClick={() => loadArticle(src.id, false)}
                      className={[
                        "border px-2 py-1 font-mono text-[10px] transition-colors",
                        active
                          ? "border-ink bg-ink text-paper"
                          : "border-rule bg-card text-ink-soft hover:border-ink",
                      ].join(" ")}
                    >
                      {displayLabel(src.source_id, src.source_name, src.source_domain)}
                    </button>
                  );
                })
              : (
                <span className="border border-ink bg-ink px-2 py-1 font-mono text-[10px] text-paper">
                  {article!.company} · Official Blog
                </span>
              )}
          </div>

          <div className="flex items-center gap-2">
            {payload && (
              <button
                type="button"
                disabled={loading}
                onClick={() => loadArticle(payload.article_id, true)}
                className="inline-flex items-center gap-1 border border-rule bg-card px-2 py-1 font-mono text-[10px] uppercase text-ink hover:border-ink disabled:opacity-40"
                title="Re-fetch full text from source"
              >
                <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
                Refresh
              </button>
            )}
            <a
              href={payload?.url || fallbackUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 border border-ink bg-crimson px-2.5 py-1 font-sans text-[11px] font-semibold text-white hover:bg-crimson/90"
            >
              Open original
              <ExternalLink className="h-3 w-3" />
            </a>
          </div>
        </div>

        {/* Reading Body */}
        <div className="flex-1 overflow-y-auto px-5 sm:px-8 py-6">
          {loading ? (
            <div className="flex items-center gap-2 py-16 justify-center font-serif text-muted">
              <RefreshCw className="h-4 w-4 animate-spin text-crimson" />
              <span>Extracting article text for in-app reading…</span>
            </div>
          ) : error ? (
            <div className="border border-crimson bg-crimson/5 p-4 text-sm text-crimson">
              {error}
            </div>
          ) : payload ? (
            <div className="mx-auto max-w-[65ch] space-y-4">
              {payload.message && (
                <div
                  className={[
                    "flex items-start gap-2 border px-3.5 py-2.5 text-xs leading-relaxed",
                    payload.status === "blocked" || payload.status === "error"
                      ? "border-ochre/50 bg-ochre/10 text-ink-soft"
                      : "border-rule bg-card text-muted",
                  ].join(" ")}
                >
                  {(payload.status === "blocked" || payload.status === "error") && (
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-ochre" />
                  )}
                  <span>{payload.message}</span>
                </div>
              )}

              {/* arXiv / HN extra action links */}
              {(payload.extra_links.arxiv_html || payload.extra_links.arxiv_pdf) && (
                <div className="flex flex-wrap gap-2">
                  {payload.extra_links.arxiv_html && (
                    <a
                      href={payload.extra_links.arxiv_html}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 border border-ink bg-card px-3 py-1.5 font-mono text-[11px] uppercase hover:border-crimson hover:text-crimson"
                    >
                      <FileText className="h-3.5 w-3.5" /> Open arXiv HTML
                    </a>
                  )}
                  {payload.extra_links.arxiv_pdf && (
                    <a
                      href={payload.extra_links.arxiv_pdf}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 border border-ink bg-card px-3 py-1.5 font-mono text-[11px] uppercase hover:border-crimson hover:text-crimson"
                    >
                      <FileText className="h-3.5 w-3.5" /> Open arXiv PDF
                    </a>
                  )}
                </div>
              )}

              {/* Extracted safe prose blocks */}
              <div className="space-y-4 font-serif text-[17px] leading-[1.72] text-ink">
                {payload.blocks.map((block, i) => {
                  if (block.type === "h2") {
                    return (
                      <h3
                        key={i}
                        className="pt-3 font-display text-xl font-bold leading-snug text-ink"
                      >
                        {block.text}
                      </h3>
                    );
                  }
                  if (block.type === "quote") {
                    return (
                      <blockquote
                        key={i}
                        className="border-l-2 border-crimson pl-4 italic text-ink-soft"
                      >
                        {block.text}
                      </blockquote>
                    );
                  }
                  if (block.type === "li") {
                    return (
                      <p key={i} className="pl-5 relative before:content-['•'] before:absolute before:left-1 before:text-crimson">
                        {block.text}
                      </p>
                    );
                  }
                  return <p key={i}>{block.text}</p>;
                })}
              </div>

              {payload.word_count > 0 && (
                <p className="pt-4 border-t border-rule font-mono text-[10.5px] uppercase tracking-wider text-muted">
                  Extracted {payload.word_count.toLocaleString()} words · Attributed to{" "}
                  <a
                    href={payload.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline hover:text-crimson"
                  >
                    {payload.source_domain}
                  </a>
                </p>
              )}

              {/* Top Hacker News Comments */}
              {payload.comments.length > 0 && (
                <section className="mt-8 border-t-2 border-ink pt-5">
                  <div className="mb-3 flex items-center justify-between">
                    <h4 className="inline-flex items-center gap-1.5 font-sans text-xs font-extrabold uppercase tracking-[0.12em] text-crimson">
                      <MessageSquare className="h-3.5 w-3.5" />
                      Top Hacker News Comments ({payload.comments.length})
                    </h4>
                    {payload.extra_links.hn_discussion && (
                      <a
                        href={payload.extra_links.hn_discussion}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-mono text-[10px] uppercase underline text-muted hover:text-crimson"
                      >
                        Full thread ↗
                      </a>
                    )}
                  </div>
                  <div className="space-y-3">
                    {payload.comments.map((c) => (
                      <div
                        key={c.id}
                        className="border border-rule bg-card p-3 font-sans text-[13px] leading-relaxed text-ink-soft"
                      >
                        <div className="mb-1 flex items-center justify-between font-mono text-[10px] text-muted">
                          <span className="font-semibold text-ink">{c.author}</span>
                          <span>
                            {c.created_at}
                            {c.reply_count > 0 ? ` · ${c.reply_count} replies` : ""}
                          </span>
                        </div>
                        <p>{c.text}</p>
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </div>
          ) : null}
        </div>
      </aside>
    </div>
  );
};
