import React, { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  EyeOff,
  GripVertical,
  Pin,
} from "lucide-react";
import { isArxivUrl, isGoogleNewsWrapper, isPdfUrl, safeHttpUrl } from "../api";
import { SECTION_ORDER, type SectionName, type Story } from "../types";

interface StoryCardProps {
  story: Story;
  variant?: "lead" | "compact" | "grid";
  editMode: boolean;
  pending?: boolean;
  index: number;
  totalInSection: number;
  onOpenReader: (story: Story) => void;
  onPin: (story: Story) => void;
  onHide: (story: Story) => void;
  onMove: (story: Story, direction: -1 | 1) => void;
  onChangeSection: (story: Story, section: SectionName) => void;
  onDragStart?: (index: number) => void;
  onDragOver?: (e: React.DragEvent, index: number) => void;
  onDrop?: (index: number) => void;
  isDragTarget?: boolean;
}

function formatDate(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function ScoreBar({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex items-center gap-2">
      <span className="w-16 font-mono text-[11px] uppercase tracking-wider text-muted">
        {label}
      </span>
      <div className="h-1.5 flex-1 bg-rule/60">
        <div
          className="h-full bg-crimson transition-all"
          style={{ width: `${Math.min(100, Math.max(0, value))}%` }}
        />
      </div>
      <span className="w-7 text-right font-mono text-[11px] text-ink-soft">
        {Math.round(value)}
      </span>
    </div>
  );
}

export const StoryCard: React.FC<StoryCardProps> = ({
  story,
  variant = "grid",
  editMode,
  pending = false,
  index,
  totalInSection,
  onOpenReader,
  onPin,
  onHide,
  onMove,
  onChangeSection,
  onDragStart,
  onDragOver,
  onDrop,
  isDragTarget,
}) => {
  const [expanded, setExpanded] = useState(false);
  const isLead = variant === "lead";

  const primarySrc = story.sources.find((s) => s.is_primary === 1) || story.sources[0];
  const hasDirectNonWrapper = story.sources.some(
    (s) => !isGoogleNewsWrapper(s.url) && !isPdfUrl(s.url)
  );
  const primaryIsGnews = primarySrc ? isGoogleNewsWrapper(primarySrc.url) : false;
  const primaryIsArxiv = primarySrc ? isArxivUrl(primarySrc.url) : false;
  const primaryIsPdf = primarySrc ? isPdfUrl(primarySrc.url) : false;

  const readabilityCue = (() => {
    if (primaryIsArxiv) return { label: "arXiv", cls: "border-ochre/40 text-ochre bg-ochre/5" };
    if (primaryIsPdf && !hasDirectNonWrapper) return { label: "PDF", cls: "border-rule text-muted bg-card" };
    if (primaryIsGnews && hasDirectNonWrapper) {
      return { label: "Alt text ready", cls: "border-forest/40 text-forest bg-forest/5" };
    }
    if (primaryIsGnews && !hasDirectNonWrapper) {
      return { label: "Google News link", cls: "border-ochre/40 text-ochre bg-ochre/5" };
    }
    return null;
  })();

  return (
    <article
      draggable={editMode && !pending}
      onDragStart={() => onDragStart?.(index)}
      onDragOver={(e) => {
        if (editMode) onDragOver?.(e, index);
      }}
      onDrop={() => {
        if (editMode) onDrop?.(index);
      }}
      className={[
        "group relative flex flex-col justify-between transition-colors",
        editMode
          ? "rounded-sm border border-dashed border-rule bg-card/80 p-3 hover:border-ink/40"
          : "",
        pending ? "opacity-60 pointer-events-none" : "",
        isDragTarget ? "ring-2 ring-crimson ring-offset-2 ring-offset-paper" : "",
        story.pinned && !editMode ? "border-l-2 border-crimson pl-3" : "",
      ].join(" ")}
    >
      <div>
        {/* Kicker metadata row */}
        <div className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11px] uppercase tracking-[0.05em] text-muted">
          {editMode && (
            <span
              className="inline-flex cursor-grab items-center text-muted hover:text-ink active:cursor-grabbing"
              title="Drag to reorder"
            >
              <GripVertical className="h-3.5 w-3.5" />
            </span>
          )}
          {story.pinned && (
            <span className="inline-flex items-center gap-1 bg-crimson px-1.5 py-0.5 text-[11px] font-semibold text-white">
              <Pin className="h-2.5 w-2.5" /> Pinned
            </span>
          )}
          <span className="font-semibold text-crimson">{story.region}</span>
          <span>·</span>
          <span>{formatDate(story.primary_date)}</span>
          <span>·</span>
          <span>
            {story.domain_count} {story.domain_count === 1 ? "source" : "sources"}
          </span>
          {story.hn_points > 0 && (
            <>
              <span>·</span>
              <span className="text-ink-soft">{story.hn_points} HN pts</span>
            </>
          )}
          {readabilityCue && (
            <span className={`border px-1.5 py-0.5 text-[11px] normal-case tracking-normal ${readabilityCue.cls}`}>
              {readabilityCue.label}
            </span>
          )}
        </div>

        {/* Headline opens In-App Reader View */}
        <h3
          className={[
            "font-display font-bold leading-snug text-ink transition-colors group-hover:text-crimson",
            isLead
              ? "text-2xl sm:text-3xl lg:text-[2.15rem] lg:leading-[1.13]"
              : variant === "compact"
              ? "text-lg leading-[1.24]"
              : "text-[1.16rem] leading-[1.26]",
          ].join(" ")}
        >
          <button
            type="button"
            onClick={() => onOpenReader(story)}
            className="text-left hover:underline hover:decoration-crimson/60 hover:underline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson"
          >
            {story.headline}
          </button>
        </h3>

        {/* 2-3 sentence summary */}
        <p
          className={[
            "mt-2 font-serif text-ink-soft",
            isLead ? "text-[16px] leading-[1.6]" : "text-[14.5px] leading-[1.52]",
          ].join(" ")}
        >
          {story.summary}
        </p>
      </div>

      {/* Sources + metrics footer */}
      <div className="mt-3 pt-2.5 border-t border-rule/60">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 font-sans text-[12px] text-muted">
          <span className="font-semibold uppercase tracking-wide text-[11px] text-ink">
            Sources:
          </span>
          {(() => {
            const seenLabels = new Set<string>();
            const topHnThread = safeHttpUrl(
              story.sources.find((s) => s.hn_discussion_url)?.hn_discussion_url
            );
            const displaySources = story.sources.filter((src) => {
              const label =
                src.source_id === "hacker_news" && src.source_domain !== "news.ycombinator.com"
                  ? src.source_domain
                  : src.source_name;
              if (seenLabels.has(label)) return false;
              seenLabels.add(label);
              return true;
            });
            return (
              <>
                {displaySources.slice(0, isLead ? 4 : 3).map((src) => {
                  const label =
                    src.source_id === "hacker_news" && src.source_domain !== "news.ycombinator.com"
                      ? src.source_domain
                      : src.source_name;
                  const href = safeHttpUrl(src.url);
                  if (!href) {
                    return (
                      <span key={src.id} className="text-ink-soft">
                        {label}
                      </span>
                    );
                  }
                  return (
                    <a
                      key={src.id}
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-0.5 text-ink-soft underline decoration-rule underline-offset-2 hover:text-crimson hover:decoration-crimson"
                    >
                      {label}
                      <ExternalLink className="h-2.5 w-2.5 opacity-65" />
                    </a>
                  );
                })}
                {topHnThread && (
                  <a
                    href={topHnThread}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-0.5 text-ink-soft underline decoration-rule underline-offset-2 hover:text-crimson hover:decoration-crimson"
                  >
                    HN Thread
                    <ExternalLink className="h-2.5 w-2.5 opacity-65" />
                  </a>
                )}
              </>
            );
          })()}
        </div>

        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={() => onOpenReader(story)}
              className="inline-flex items-center gap-1 border border-crimson/40 bg-crimson/5 px-2.5 py-1 font-mono text-[11px] font-semibold uppercase tracking-wider text-crimson transition-colors hover:border-crimson hover:bg-crimson hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson"
            >
              <BookOpen className="h-3 w-3" /> Read here
            </button>
            <button
              type="button"
              onClick={() => setExpanded((v) => !v)}
              className="inline-flex items-center gap-1 font-mono text-[11px] uppercase tracking-wider text-muted hover:text-ink"
            >
              <span>Score {Math.round(story.total_score)}</span>
              {story.sources.length > (isLead ? 4 : 3) && (
                <span>· +{story.sources.length - (isLead ? 4 : 3)} alt</span>
              )}
              {expanded ? (
                <ChevronUp className="h-3 w-3" />
              ) : (
                <ChevronDown className="h-3 w-3" />
              )}
            </button>
          </div>

          {story.summary_method.startsWith("llm:") && (
            <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
              {story.summary_method.replace("llm:", "")}
            </span>
          )}
        </div>

        {expanded && (
          <div className="mt-2.5 space-y-2 border border-rule/80 bg-card p-3">
            <div className="space-y-1">
              <ScoreBar label="Sources" value={story.breadth_score} />
              <ScoreBar label="Quality" value={story.quality_score} />
              <ScoreBar label="Impact" value={story.impact_score} />
              <ScoreBar label="Recency" value={story.recency_score} />
            </div>
            <div className="border-t border-rule/60 pt-2">
              <p className="mb-1.5 font-mono text-[11px] uppercase tracking-wider text-muted">
                All Verified Links ({story.sources.length})
              </p>
              <ul className="space-y-1.5 text-[12px] font-sans">
                {story.sources.map((src) => {
                  const href = safeHttpUrl(src.url);
                  return (
                    <li key={`all-${src.id}`} className="flex items-start gap-2">
                      <span className="mt-0.5 font-mono text-[11px] text-muted shrink-0">
                        {src.published_at.slice(0, 10)}
                      </span>
                      {href ? (
                        <a
                          href={href}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-ink-soft hover:text-crimson hover:underline break-words"
                        >
                          <strong className="font-semibold text-ink">{src.source_name}:</strong>{" "}
                          {src.title}
                        </a>
                      ) : (
                        <span className="text-ink-soft break-words">
                          <strong className="font-semibold text-ink">{src.source_name}:</strong>{" "}
                          {src.title}
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          </div>
        )}

        {/* Editorial controls visible in Edit Desk mode */}
        {editMode && (
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-dashed border-rule pt-2">
            <button
              type="button"
              disabled={pending}
              onClick={() => onPin(story)}
              className={[
                "inline-flex items-center gap-1 border px-2 py-1 font-mono text-[11px] uppercase tracking-wider transition-colors disabled:opacity-40",
                story.pinned
                  ? "border-crimson bg-crimson text-white"
                  : "border-rule bg-paper text-ink hover:border-crimson hover:text-crimson",
              ].join(" ")}
            >
              <Pin className="h-3 w-3" />
              {story.pinned ? "Unpin" : "Pin"}
            </button>
            <button
              type="button"
              disabled={pending}
              onClick={() => onHide(story)}
              className="inline-flex items-center gap-1 border border-rule bg-paper px-2 py-1 font-mono text-[11px] uppercase tracking-wider text-ink hover:border-crimson hover:text-crimson disabled:opacity-40"
            >
              <EyeOff className="h-3 w-3" />
              Hide
            </button>
            <button
              type="button"
              disabled={pending || index === 0}
              onClick={() => onMove(story, -1)}
              aria-label="Move story up"
              className="inline-flex items-center border border-rule bg-paper px-1.5 py-1 text-ink hover:border-ink disabled:opacity-35"
            >
              <ArrowUp className="h-3 w-3" />
            </button>
            <button
              type="button"
              disabled={pending || index >= totalInSection - 1}
              onClick={() => onMove(story, 1)}
              aria-label="Move story down"
              className="inline-flex items-center border border-rule bg-paper px-1.5 py-1 text-ink hover:border-ink disabled:opacity-35"
            >
              <ArrowDown className="h-3 w-3" />
            </button>
            <select
              aria-label="Move story to section"
              disabled={pending}
              value={story.section}
              onChange={(e) => onChangeSection(story, e.target.value as SectionName)}
              className="ml-auto border border-rule bg-paper px-1.5 py-1 font-mono text-[11px] text-ink focus:border-crimson focus:outline-none disabled:opacity-40"
            >
              {SECTION_ORDER.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>
    </article>
  );
};
