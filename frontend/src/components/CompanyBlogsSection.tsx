import React, { useCallback, useEffect, useState } from "react";
import { BookOpen, Building2, ExternalLink, RefreshCw, Search } from "lucide-react";
import { fetchCompanyBlogs, refreshCompanyBlogs } from "../api";
import type { CompanyBlogPost, CompanyBlogsResponse } from "../types";

interface Props {
  onOpenPost: (post: CompanyBlogPost) => void;
}

export const CompanyBlogsSection: React.FC<Props> = ({ onOpenPost }) => {
  const [data, setData] = useState<CompanyBlogsResponse | null>(null);
  const [selectedCompany, setSelectedCompany] = useState<string>("");
  const [query, setQuery] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (company: string, q: string) => {
    try {
      setLoading(true);
      setError(null);
      const res = await fetchCompanyBlogs({ company, q, limit: 150 });
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load company blogs");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      load(selectedCompany, query);
    }, query ? 220 : 0);
    return () => clearTimeout(timer);
  }, [selectedCompany, query, load]);

  const handleRefresh = async () => {
    try {
      setRefreshing(true);
      setError(null);
      const res = await refreshCompanyBlogs();
      if (!selectedCompany && !query) {
        setData(res.blogs);
      } else {
        await load(selectedCompany, query);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to refresh company blogs");
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <section className="mt-6 space-y-5">
      <div className="broadsheet-rule-top flex flex-wrap items-center justify-between gap-3 py-3">
        <div>
          <div className="flex items-center gap-2 font-sans text-sm font-extrabold uppercase tracking-[0.14em] text-crimson">
            <Building2 className="h-4 w-4" />
            Company Tech &amp; Engineering Blogs
          </div>
          <p className="mt-1 font-serif text-sm text-ink-soft">
            Direct engineering, research, and product announcements from{" "}
            <strong>{data?.companies.length || 18}</strong> official company blogs
            {data ? ` (${data.total_posts.toLocaleString()} archived posts)` : ""}. Click any
            headline to read in full inside The AI Times.
          </p>
        </div>

        <button
          type="button"
          disabled={refreshing}
          onClick={handleRefresh}
          className="inline-flex items-center gap-1.5 border border-ink bg-card px-3 py-1.5 font-sans text-xs font-semibold text-ink hover:border-crimson hover:text-crimson disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
          {refreshing ? "Refreshing Blogs…" : "Refresh Company Blogs"}
        </button>
      </div>

      {/* Search + Company Filter Pills */}
      <div className="space-y-3 border border-rule bg-card p-3.5">
        <div className="relative max-w-md">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-muted" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search company blog posts (e.g. Claude, CUDA, security, Rust)…"
            className="w-full border border-rule bg-paper py-1.5 pl-8 pr-3 font-sans text-xs text-ink placeholder:text-muted focus:border-ink focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => setSelectedCompany("")}
            className={[
              "border px-2.5 py-1 font-mono text-[10.5px] uppercase tracking-wider transition-colors",
              selectedCompany === ""
                ? "border-ink bg-ink text-paper"
                : "border-rule bg-paper text-ink-soft hover:border-ink",
            ].join(" ")}
          >
            All Companies {data ? `(${data.total_posts})` : ""}
          </button>
          {(data?.companies || []).map((c) => {
            const active = selectedCompany === c.company;
            return (
              <button
                key={c.company}
                type="button"
                onClick={() => setSelectedCompany(c.company)}
                className={[
                  "border px-2.5 py-1 font-mono text-[10.5px] transition-colors",
                  active
                    ? "border-crimson bg-crimson text-white"
                    : "border-rule bg-paper text-ink-soft hover:border-ink",
                ].join(" ")}
              >
                {c.company}{" "}
                <span className={active ? "opacity-80" : "text-muted"}>({c.count})</span>
              </button>
            );
          })}
        </div>
      </div>

      {error && (
        <div className="border border-crimson bg-crimson/5 px-4 py-2.5 text-xs text-crimson">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-16 text-center font-serif text-muted">
          Loading official company blogs…
        </div>
      ) : !data || data.posts.length === 0 ? (
        <div className="border border-rule bg-card p-8 text-center font-serif text-muted">
          No company blog posts matched your filter. Try clearing the search or clicking{" "}
          <strong>Refresh Company Blogs</strong>.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-7 gap-y-6">
          {data.posts.map((post) => (
            <article
              key={post.id}
              className="group flex flex-col justify-between border-b border-rule pb-5"
            >
              <div>
                <div className="mb-1.5 flex flex-wrap items-center gap-x-2 font-mono text-[10px] uppercase tracking-[0.07em] text-muted">
                  <span className="font-bold text-crimson">{post.company}</span>
                  <span>·</span>
                  <span>{post.published_at.slice(0, 10)}</span>
                  {post.reader_status === "ok" && (
                    <>
                      <span>·</span>
                      <span className="text-forest">Cached</span>
                    </>
                  )}
                </div>
                <h3 className="font-display text-[1.14rem] font-bold leading-[1.25] text-ink transition-colors group-hover:text-crimson">
                  <button
                    type="button"
                    onClick={() => onOpenPost(post)}
                    className="text-left hover:underline hover:decoration-crimson/60 hover:underline-offset-2"
                  >
                    {post.title}
                  </button>
                </h3>
                {post.raw_summary && (
                  <p className="mt-2 font-serif text-[14px] leading-[1.52] text-ink-soft line-clamp-4">
                    {post.raw_summary}
                  </p>
                )}
              </div>

              <div className="mt-3 flex items-center justify-between gap-2 border-t border-rule/60 pt-2">
                <button
                  type="button"
                  onClick={() => onOpenPost(post)}
                  className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-crimson hover:underline"
                >
                  <BookOpen className="h-3 w-3" /> Read here
                </button>
                <a
                  href={post.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-0.5 font-sans text-[11px] text-muted underline decoration-rule hover:text-ink"
                >
                  {post.source_name}
                  <ExternalLink className="h-2.5 w-2.5" />
                </a>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
};
