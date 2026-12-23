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
import { SECTION_ORDER, type SectionName, type Story } from "../types";

interface StoryCardProps {
  story: Story;
  variant?: "lead" | "compact" | "grid";
  editMode: boolean;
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
      <span className="w-16 font-mono text-[10px] uppercase tracking-wider text-muted">
        {label}
      </span>
      <div className="h-1.5 flex-1 bg-rule/60">
        <div
          className="h-full bg-crimson transition-all"
          style={{ width: `${Math.min(100, Math.max(0, value))}%` }}
        />
      </div>
      <span className="w-7 text-right font-mono text-[10px] text-ink-soft">
        {Math.round(value)}
      </span>
    </div>
  );
}

export const StoryCard: React.FC<StoryCardProps> = ({
  story,
  variant = "grid",
  editMode,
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

  return (
    <article
      draggable={editMode}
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
        isDragTarget ? "ring-2 ring-crimson ring-offset-2 ring-offset-paper" : "",
        story.pinned && !editMode ? "border-l-2 border-crimson pl-3" : "",
      ].join(" ")}
    >
      <div>
        {/* Kicker metadata row */}
        <div className="mb-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 font-mono text-[10px] uppercase tracking-[0.07em] text-muted">
          {editMode && (
            <span
              className="inline-flex cursor-grab items-center text-muted hover:text-ink active:cursor-grabbing"
              title="Drag to reorder"
            >
              <GripVertical className="h-3.5 w-3.5" />
            </span>
          )}
          {story.pinned && (
            <span className="inline-flex items-center gap-1 bg-crimson px-1.5 py-0.5 text-[9px] font-semibold text-white">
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
            className="text-left hover:underline hover:decoration-crimson/60 hover:underline-offset-2"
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
      <div className="mt-3 pt-2 border-t border-rule/60">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-sans text-[11.5px] text-muted">
          <span className="font-semibold uppercase tracking-wide text-[10px] text-ink">
            Sources:
          </span>
          {(() => {
            const seenLabels = new Set<string>();
            const topHnThread = story.sources.find((s) => s.hn_discussion_url)?.hn_discussion_url;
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
                  return (
                    <a
                      key={src.canonical_url}
                      href={src.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-0.5 text-ink-soft underline decoration-rule underline-offset-2 hover:text-crimson hover:decoration-crimson"
                    >
                      {label}
                      <ExternalLink className="h-2.5 w-2.5 opacity-60" />
                    </a>
                  );
                })}
                {topHnThread && (
                  <a
                    href={topHnThread}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-ink-soft underline decoration-rule underline-offset-2 hover:text-crimson hover:decoration-crimson"
                  >
                    HN Thread
                  </a>
                )}
              </>
            );
          })()}
        </div>

        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => onOpenReader(story)}
              className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-crimson hover:underline"
            >
              <BookOpen className="h-3 w-3" /> Read here
            </button>
            <button
              type="button"
              onClick={() => setExpanded((v) => !v)}
              className="inline-flex items-center gap-1 font-mono text-[10px] uppercase tracking-wider text-muted hover:text-ink"
            >
              <span>Score {Math.round(story.total_score)}</span>
              {story.sources.length > (isLead ? 4 : 3) && (
                <span>· +{story.sources.length - (isLead ? 4 : 3)} more</span>
              )}
              {expanded ? (
                <ChevronUp className="h-3 w-3" />
              ) : (
                <ChevronDown className="h-3 w-3" />
              )}
            </button>
          </div>

          {story.summary_method.startsWith("llm:") && (
            <span className="font-mono text-[9px] uppercase tracking-wider text-muted">
              Summarized ({story.summary_method.replace("llm:", "")})
            </span>
          )}
        </div>

        {expanded && (
          <div className="mt-2.5 space-y-2 border border-rule/80 bg-card p-2.5">
            <div className="space-y-1">
              <ScoreBar label="Sources" value={story.breadth_score} />
              <ScoreBar label="Quality" value={story.quality_score} />
              <ScoreBar label="Impact" value={story.impact_score} />
              <ScoreBar label="Recency" value={story.recency_score} />
            </div>
            <div className="border-t border-rule/60 pt-2">
              <p className="mb-1 font-mono text-[10px] uppercase tracking-wider text-muted">
                All Verified Links ({story.sources.length})
              </p>
              <ul className="space-y-1 text-[11.5px] font-sans">
                {story.sources.map((src) => (
                  <li key={`all-${src.canonical_url}`} className="flex items-start gap-1.5">
                    <span className="mt-0.5 font-mono text-[10px] text-muted shrink-0">
                      {src.published_at.slice(0, 10)}
                    </span>
                    <a
                      href={src.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-ink-soft hover:text-crimson hover:underline break-words"
                    >
                      <strong className="font-semibold text-ink">{src.source_name}:</strong>{" "}
                      {src.title}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}

        {/* Editorial controls visible in Edit Desk mode */}
        {editMode && (
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-dashed border-rule pt-2">
            <button
              type="button"
              onClick={() => onPin(story)}
              className={[
                "inline-flex items-center gap-1 border px-2 py-1 font-mono text-[10px] uppercase tracking-wider transition-colors",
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
              onClick={() => onHide(story)}
              className="inline-flex items-center gap-1 border border-rule bg-paper px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-ink hover:border-crimson hover:text-crimson"
            >
              <EyeOff className="h-3 w-3" />
              Hide
            </button>
            <button
              type="button"
              onClick={() => onMove(story, -1)}
              disabled={index === 0}
              aria-label="Move story up"
              className="inline-flex items-center border border-rule bg-paper px-1.5 py-1 text-ink hover:border-ink disabled:opacity-35"
            >
              <ArrowUp className="h-3 w-3" />
            </button>
            <button
              type="button"
              onClick={() => onMove(story, 1)}
              disabled={index >= totalInSection - 1}
              aria-label="Move story down"
              className="inline-flex items-center border border-rule bg-paper px-1.5 py-1 text-ink hover:border-ink disabled:opacity-35"
            >
              <ArrowDown className="h-3 w-3" />
            </button>
            <select
              aria-label="Move story to section"
              value={story.section}
              onChange={(e) => onChangeSection(story, e.target.value as SectionName)}
              className="ml-auto border border-rule bg-paper px-1.5 py-1 font-mono text-[10px] text-ink focus:border-crimson focus:outline-none"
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
