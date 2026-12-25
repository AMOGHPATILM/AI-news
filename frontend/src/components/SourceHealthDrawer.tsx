import React, { useId, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, X, XCircle } from "lucide-react";
import { safeHttpUrl } from "../api";
import { useDrawerA11y } from "../hooks/useDrawerA11y";
import type { SourceHealthEntry, SourceHealthSnapshot } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  health: SourceHealthSnapshot | null;
}

type HealthFilter = "all" | "ok" | "partial" | "failed";

function StatusBadge({ status }: { status: SourceHealthEntry["status"] }) {
  if (status === "ok") {
    return (
      <span className="inline-flex items-center gap-1 border border-forest/40 bg-forest/5 px-1.5 py-0.5 font-mono text-[11px] uppercase font-semibold text-forest">
        <CheckCircle2 className="h-3 w-3" /> OK
      </span>
    );
  }
  if (status === "partial" || status === "skipped") {
    return (
      <span className="inline-flex items-center gap-1 border border-ochre/40 bg-ochre/5 px-1.5 py-0.5 font-mono text-[11px] uppercase font-semibold text-ochre">
        <AlertTriangle className="h-3 w-3" /> Partial
      </span>
    );
  }
  if (status === "rate_limited") {
    return (
      <span className="inline-flex items-center gap-1 border border-ochre/50 bg-ochre/10 px-1.5 py-0.5 font-mono text-[11px] uppercase font-semibold text-ochre">
        <Clock className="h-3 w-3" /> Rate Ltd
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="inline-flex items-center gap-1 border border-crimson/40 bg-crimson/5 px-1.5 py-0.5 font-mono text-[11px] uppercase font-semibold text-crimson">
        <XCircle className="h-3 w-3" /> Failed
      </span>
    );
  }
  return (
    <span className="inline-flex items-center border border-rule px-1.5 py-0.5 font-mono text-[11px] uppercase text-muted">
      Not run
    </span>
  );
}

export const SourceHealthDrawer: React.FC<Props> = ({ open, onClose, health }) => {
  const titleId = useId();
  const [filter, setFilter] = useState<HealthFilter>("all");
  const { containerRef, initialFocusRef } = useDrawerA11y(open, onClose);

  const sources = health?.sources || [];
  const filteredSources = useMemo(() => {
    if (filter === "all") return sources;
    if (filter === "ok") return sources.filter((s) => s.status === "ok");
    if (filter === "partial") {
      return sources.filter(
        (s) => s.status === "partial" || s.status === "skipped" || s.status === "rate_limited"
      );
    }
    return sources.filter((s) => s.status === "failed");
  }, [sources, filter]);

  if (!open) return null;

  const summary = health?.summary;
  const run = health?.run;

  const filterChips: { id: HealthFilter; label: string; count: number }[] = [
    { id: "all", label: "All", count: sources.length },
    { id: "ok", label: "OK", count: sources.filter((s) => s.status === "ok").length },
    {
      id: "partial",
      label: "Partial",
      count: sources.filter(
        (s) => s.status === "partial" || s.status === "skipped" || s.status === "rate_limited"
      ).length,
    },
    { id: "failed", label: "Failed", count: sources.filter((s) => s.status === "failed").length },
  ];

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
        className="relative flex h-full w-full max-w-3xl flex-col border-l-2 border-ink bg-paper shadow-2xl"
      >
        <div className="flex items-start justify-between border-b-2 border-ink bg-card px-5 py-4">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-crimson">
              Transparency &amp; Audit
            </p>
            <h2 id={titleId} className="font-display text-2xl font-bold text-ink">
              Source Health &amp; Coverage Gaps
            </h2>
            {run && (
              <p className="mt-1 font-mono text-[11px] text-muted">
                Run #{run.id} · {run.range_days}-day window ({run.window_start.slice(0, 10)} →{" "}
                {run.window_end.slice(0, 10)}) · {run.total_new} new articles saved
              </p>
            )}
          </div>
          <button
            ref={initialFocusRef}
            type="button"
            onClick={onClose}
            aria-label="Close source health report"
            className="border border-rule bg-paper p-1.5 text-ink hover:border-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {summary && (
          <div className="grid grid-cols-3 sm:grid-cols-5 border-b border-rule bg-paper px-5 py-3 gap-2 font-mono text-[11px]">
            <div>
              <div className="text-[11px] uppercase text-muted">Configured</div>
              <div className="text-lg font-bold text-ink">{summary.total}</div>
            </div>
            <div>
              <div className="text-[11px] uppercase text-forest">Full OK</div>
              <div className="text-lg font-bold text-forest">{summary.ok}</div>
            </div>
            <div>
              <div className="text-[11px] uppercase text-ochre">Partial/Gap</div>
              <div className="text-lg font-bold text-ochre">{summary.partial}</div>
            </div>
            <div>
              <div className="text-[11px] uppercase text-ochre">Rate Ltd</div>
              <div className="text-lg font-bold text-ochre">{summary.rate_limited}</div>
            </div>
            <div>
              <div className="text-[11px] uppercase text-crimson">Failed</div>
              <div className="text-lg font-bold text-crimson">{summary.failed}</div>
            </div>
          </div>
        )}

        <div className="editorial-scroll flex-1 overflow-y-auto px-5 py-4">
          <p className="mb-3 font-serif text-[14px] leading-relaxed text-ink-soft">
            Rolling RSS feeds only expose their most recent posts. Date-searchable APIs
            (<strong>Hacker News</strong>, <strong>arXiv</strong>, and <strong>GDELT</strong>)
            provide 30- and 60-day reach immediately, while your local SQLite database
            permanently retains every fetched article so gaps shrink over time.
          </p>

          {/* Status Filter Chips */}
          <div className="mb-3 flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter sources by status">
            {filterChips.map((chip) => {
              const active = filter === chip.id;
              return (
                <button
                  key={chip.id}
                  type="button"
                  onClick={() => setFilter(chip.id)}
                  className={[
                    "border px-2.5 py-1 font-mono text-[11px] uppercase tracking-wider transition-colors",
                    active
                      ? chip.id === "failed"
                        ? "border-crimson bg-crimson text-white"
                        : chip.id === "ok"
                        ? "border-forest bg-forest text-white"
                        : chip.id === "partial"
                        ? "border-ochre bg-ochre text-white"
                        : "border-ink bg-ink text-paper"
                      : "border-rule bg-card text-ink-soft hover:border-ink",
                  ].join(" ")}
                >
                  {chip.label} ({chip.count})
                </button>
              );
            })}
          </div>

          <div className="editorial-scroll overflow-x-auto border border-rule bg-card">
            <table className="w-full text-left font-sans text-xs">
              <thead className="border-b border-rule bg-[#f2ece0] font-mono text-[11px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="sticky left-0 z-10 bg-[#f2ece0] px-3 py-2.5 border-r border-rule/60">
                    Source
                  </th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Window / DB</th>
                  <th className="px-3 py-2.5">Oldest</th>
                  <th className="px-3 py-2.5">Gap / Error Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule/70">
                {filteredSources.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center font-serif text-sm text-muted">
                      No sources match the selected status filter.
                    </td>
                  </tr>
                ) : (
                  filteredSources.map((s) => {
                    const safeUrl = safeHttpUrl(s.url);
                    return (
                      <tr key={s.id} className="align-top hover:bg-paper/60">
                        <td className="sticky left-0 z-10 bg-card px-3 py-2.5 border-r border-rule/60 min-w-[160px]">
                          {safeUrl ? (
                            <a
                              href={safeUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="font-semibold text-ink hover:text-crimson hover:underline"
                            >
                              {s.name}
                            </a>
                          ) : (
                            <span className="font-semibold text-ink">{s.name}</span>
                          )}
                          <div className="mt-0.5 font-mono text-[11px] text-muted">
                            {s.source_type} · tier {s.quality_tier.toFixed(1)}
                            {s.supports_date_search ? " · date-search" : ""}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          <StatusBadge status={s.status} />
                          {s.http_status && (
                            <div className="mt-1 font-mono text-[11px] text-muted">
                              HTTP {s.http_status}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2.5 font-mono text-[11px] whitespace-nowrap">
                          <div>{s.items_in_window} in window</div>
                          <div className="text-[11px] text-muted">{s.db_total_articles} in DB</div>
                        </td>
                        <td className="px-3 py-2.5 font-mono text-[11px] whitespace-nowrap text-ink-soft">
                          {(s.oldest_item_date || "—").slice(0, 10)}
                        </td>
                        <td className="px-3 py-2.5 text-[12px] leading-snug text-ink-soft min-w-[200px]">
                          {s.error_message && (
                            <div className="font-medium text-crimson mb-0.5">
                              {s.error_message}
                            </div>
                          )}
                          {s.gap_note && <div>{s.gap_note}</div>}
                          {!s.error_message && !s.gap_note && (
                            <span className="text-muted">Covered cleanly within window.</span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      </aside>
    </div>
  );
};
