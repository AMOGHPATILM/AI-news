import React from "react";
import { AlertTriangle, CheckCircle2, Clock, X, XCircle } from "lucide-react";
import type { SourceHealthEntry, SourceHealthSnapshot } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  health: SourceHealthSnapshot | null;
}

function StatusBadge({ status }: { status: SourceHealthEntry["status"] }) {
  if (status === "ok") {
    return (
      <span className="inline-flex items-center gap-1 border border-forest/40 bg-forest/5 px-1.5 py-0.5 font-mono text-[10px] uppercase font-semibold text-forest">
        <CheckCircle2 className="h-3 w-3" /> OK
      </span>
    );
  }
  if (status === "partial" || status === "skipped") {
    return (
      <span className="inline-flex items-center gap-1 border border-ochre/40 bg-ochre/5 px-1.5 py-0.5 font-mono text-[10px] uppercase font-semibold text-ochre">
        <AlertTriangle className="h-3 w-3" /> Gap / Partial
      </span>
    );
  }
  if (status === "rate_limited") {
    return (
      <span className="inline-flex items-center gap-1 border border-ochre/50 bg-ochre/10 px-1.5 py-0.5 font-mono text-[10px] uppercase font-semibold text-ochre">
        <Clock className="h-3 w-3" /> Rate Limited
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="inline-flex items-center gap-1 border border-crimson/40 bg-crimson/5 px-1.5 py-0.5 font-mono text-[10px] uppercase font-semibold text-crimson">
        <XCircle className="h-3 w-3" /> Failed
      </span>
    );
  }
  return (
    <span className="inline-flex items-center border border-rule px-1.5 py-0.5 font-mono text-[10px] uppercase text-muted">
      Not run
    </span>
  );
}

export const SourceHealthDrawer: React.FC<Props> = ({ open, onClose, health }) => {
  if (!open) return null;

  const summary = health?.summary;
  const run = health?.run;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-ink/40 backdrop-blur-[1px]">
      <div className="relative flex h-full w-full max-w-3xl flex-col border-l border-ink bg-paper shadow-2xl">
        <div className="flex items-start justify-between border-b-2 border-ink bg-card px-5 py-4">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-crimson">
              Transparency &amp; Audit
            </p>
            <h2 className="font-display text-2xl font-bold text-ink">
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
            type="button"
            onClick={onClose}
            aria-label="Close source health report"
            className="border border-rule p-1.5 text-ink hover:border-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {summary && (
          <div className="grid grid-cols-2 sm:grid-cols-5 border-b border-rule bg-paper px-5 py-3 gap-2 font-mono text-[11px]">
            <div>
              <div className="text-[10px] uppercase text-muted">Configured</div>
              <div className="text-lg font-bold text-ink">{summary.total}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase text-forest">Full OK</div>
              <div className="text-lg font-bold text-forest">{summary.ok}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase text-ochre">Partial/Gap</div>
              <div className="text-lg font-bold text-ochre">{summary.partial}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase text-ochre">Rate Ltd</div>
              <div className="text-lg font-bold text-ochre">{summary.rate_limited}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase text-crimson">Failed</div>
              <div className="text-lg font-bold text-crimson">{summary.failed}</div>
            </div>
          </div>
        )}

        <div className="flex-1 overflow-y-auto px-5 py-4">
          <p className="mb-4 font-serif text-[13.5px] leading-relaxed text-ink-soft">
            Rolling RSS feeds only expose their most recent posts. Date-searchable APIs
            (<strong>Hacker News</strong>, <strong>arXiv</strong>, and <strong>GDELT</strong>)
            provide 30- and 60-day reach immediately, while your local SQLite database
            permanently retains every fetched article so gaps shrink over time.
          </p>

          <div className="overflow-x-auto border border-rule bg-card">
            <table className="w-full text-left font-sans text-xs">
              <thead className="border-b border-rule bg-[#f2ece0] font-mono text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th className="px-3 py-2.5">Source</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Window / DB</th>
                  <th className="px-3 py-2.5">Oldest</th>
                  <th className="px-3 py-2.5">Gap / Error Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule/70">
                {(health?.sources || []).map((s) => (
                  <tr key={s.id} className="align-top hover:bg-paper/60">
                    <td className="px-3 py-2.5">
                      <a
                        href={s.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-semibold text-ink hover:text-crimson hover:underline"
                      >
                        {s.name}
                      </a>
                      <div className="mt-0.5 font-mono text-[10px] text-muted">
                        {s.source_type} · tier {s.quality_tier.toFixed(1)}
                        {s.supports_date_search ? " · date-search" : ""}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <StatusBadge status={s.status} />
                      {s.http_status && (
                        <div className="mt-1 font-mono text-[10px] text-muted">
                          HTTP {s.http_status}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] whitespace-nowrap">
                      <div>{s.items_in_window} in window</div>
                      <div className="text-[10px] text-muted">{s.db_total_articles} in DB</div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] whitespace-nowrap text-ink-soft">
                      {(s.oldest_item_date || "—").slice(0, 10)}
                    </td>
                    <td className="px-3 py-2.5 text-[11.5px] leading-snug text-ink-soft">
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
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
