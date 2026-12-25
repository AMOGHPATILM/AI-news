import React, { useId } from "react";
import { BookOpen, CheckCircle2, FileEdit, X } from "lucide-react";
import { useDrawerA11y } from "../hooks/useDrawerA11y";
import type { EditionSummary } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  editions: EditionSummary[];
  currentId: number | null;
  onSelect: (id: number) => void;
}

export const ArchiveDrawer: React.FC<Props> = ({
  open,
  onClose,
  editions,
  currentId,
  onSelect,
}) => {
  const titleId = useId();
  const { containerRef, initialFocusRef } = useDrawerA11y(open, onClose);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-ink/45 backdrop-blur-[1px]"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="flex h-full w-full max-w-md flex-col border-l-2 border-ink bg-paper shadow-2xl"
      >
        <div className="flex items-start justify-between border-b-2 border-ink bg-card px-5 py-4">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-crimson">
              Back Issues &amp; Drafts
            </p>
            <h2 id={titleId} className="font-display text-2xl font-bold text-ink">
              Edition Archive
            </h2>
          </div>
          <button
            ref={initialFocusRef}
            type="button"
            onClick={onClose}
            aria-label="Close archive"
            className="border border-rule bg-paper p-1.5 text-ink hover:border-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="editorial-scroll flex-1 overflow-y-auto p-4 space-y-2.5">
          {editions.length === 0 ? (
            <p className="p-4 text-center font-serif text-sm text-muted">
              No saved editions yet. Build your first edition to start the archive.
            </p>
          ) : (
            editions.map((ed) => {
              const active = ed.id === currentId;
              return (
                <button
                  key={ed.id}
                  type="button"
                  onClick={() => {
                    onSelect(ed.id);
                    onClose();
                  }}
                  className={[
                    "w-full border p-3.5 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson",
                    active
                      ? "border-crimson bg-card shadow-sm"
                      : "border-rule bg-card/60 hover:border-ink",
                  ].join(" ")}
                >
                  <div className="flex items-center justify-between gap-2 font-mono text-[11px] uppercase tracking-wider">
                    <span className="font-bold text-ink">
                      Issue #{ed.issue_number} · {ed.range_days}d
                    </span>
                    <span
                      className={[
                        "inline-flex items-center gap-1 font-semibold",
                        ed.status === "published" ? "text-forest" : "text-ochre",
                      ].join(" ")}
                    >
                      {ed.status === "published" ? (
                        <CheckCircle2 className="h-3 w-3" />
                      ) : (
                        <FileEdit className="h-3 w-3" />
                      )}
                      {ed.status}
                    </span>
                  </div>
                  <div className="mt-1 font-serif text-[15px] font-semibold text-ink">
                    {ed.subtitle}
                  </div>
                  <div className="mt-1.5 flex items-center gap-3 font-mono text-[11px] text-muted">
                    <span className="inline-flex items-center gap-1">
                      <BookOpen className="h-3 w-3" /> {ed.visible_stories} stories
                    </span>
                    <span>Updated {ed.updated_at.slice(0, 10)}</span>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>
    </div>
  );
};
