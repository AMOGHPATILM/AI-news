import React, { useCallback, useEffect, useRef, useState } from "react";
import { BookOpen, Building2, ExternalLink, RefreshCw, Search } from "lucide-react";
import { fetchCompanyBlogs, refreshCompanyBlogs, safeHttpUrl } from "../api";
import type { CompanyBlogPost, CompanyBlogsResponse, ReaderTarget } from "../types";

interface Props {
  onOpenReader: (target: ReaderTarget) => void;
}

const PAGE_SIZE = 120;

function isAbortError(err: unknown): boolean {
  return (
    (err instanceof DOMException && err.name === "AbortError") ||
    (err instanceof Error && err.name === "AbortError")
  );
}

function mergeUniquePosts(
  existing: CompanyBlogPost[],
  incoming: CompanyBlogPost[]
): { merged: CompanyBlogPost[]; added: number } {
  const seen = new Set(existing.map((p) => p.id));
  const merged = [...existing];
  let added = 0;
  for (const post of incoming) {
    if (!seen.has(post.id)) {
      seen.add(post.id);
      merged.push(post);
      added += 1;
    }
  }
  return { merged, added };
}

function ReaderStatusBadge({ status }: { status?: string | null }) {
  if (!status) return null;
  if (status === "ok") {
    return (
      <span className="border border-forest/40 bg-forest/5 px-1.5 py-0.5 text-[11px] font-medium normal-case tracking-normal text-forest">
        Full text
      </span>
    );
  }
  if (status === "blocked") {
    return (
      <span className="border border-ochre/45 bg-ochre/10 px-1.5 py-0.5 text-[11px] font-medium normal-case tracking-normal text-ochre">
        Blocked
      </span>
    );
  }
  if (status === "partial") {
    return (
      <span className="border border-ochre/40 bg-ochre/5 px-1.5 py-0.5 text-[11px] font-medium normal-case tracking-normal text-ochre">
        Partial
      </span>
    );
  }
  return (
    <span className="border border-crimson/40 bg-crimson/5 px-1.5 py-0.5 text-[11px] font-medium normal-case tracking-normal text-crimson">
      Error
    </span>
  );
}

export const CompanyBlogsSection: React.FC<Props> = ({ onOpenReader }) => {
  const [data, setData] = useState<CompanyBlogsResponse | null>(null);
  const [posts, setPosts] = useState<CompanyBlogPost[]>([]);
  const [exhausted, setExhausted] = useState(false);
  const [selectedCompany, setSelectedCompany] = useState<string>("");
  const [query, setQuery] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const reqSeqRef = useRef(0);

  const load = useCallback(async (company: string, q: string, offset: number, appendMode = false) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const seq = ++reqSeqRef.current;

    try {
      if (appendMode) setLoadingMore(true);
      else setLoading(true);
      setError(null);
      const res = await fetchCompanyBlogs(
        { company, q, limit: PAGE_SIZE, offset },
        controller.signal
      );
      if (seq !== reqSeqRef.current || controller.signal.aborted) return;
      setData(res);
      if (appendMode) {
        setPosts((prev) => {
          const { merged, added } = mergeUniquePosts(prev, res.posts);
          if (added === 0 || res.posts.length < PAGE_SIZE || merged.length >= res.total_posts) {
            setExhausted(true);
          } else {
            setExhausted(false);
          }
          return merged;
        });
      } else {
        setPosts(res.posts);
        setExhausted(res.posts.length < PAGE_SIZE || res.posts.length >= res.total_posts);
      }
    } catch (e) {
      if (seq !== reqSeqRef.current || isAbortError(e)) return;
      setError(e instanceof Error ? e.message : "Failed to load company blogs");
    } finally {
      if (seq === reqSeqRef.current) {
        setLoading(false);
        setLoadingMore(false);
      }
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      load(selectedCompany, query, 0, false);
    }, query ? 220 : 0);
    return () => {
      window.clearTimeout(timer);
      abortRef.current?.abort();
    };
  }, [selectedCompany, query, load]);

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  const handleSelectCompany = (company: string) => {
    setSelectedCompany(company);
    setExhausted(false);
  };

  const handleQueryChange = (val: string) => {
    setQuery(val);
    setExhausted(false);
  };

  const handleLoadMore = () => {
    if (loadingMore || loading) return;
    load(selectedCompany, query, posts.length, true);
  };

  const handleRefresh = async () => {
    abortRef.current?.abort();
    abortRef.current = null;
    const seq = ++reqSeqRef.current;
    try {
      setRefreshing(true);
      setLoadingMore(false);
      setError(null);
      const res = await refreshCompanyBlogs();
      if (seq !== reqSeqRef.current) return;
      if (!selectedCompany && !query) {
        setData(res.blogs);
        setPosts(res.blogs.posts);
        setExhausted(
          res.blogs.posts.length < PAGE_SIZE ||
            res.blogs.posts.length >= res.blogs.total_posts
        );
      } else {
        await load(selectedCompany, query, 0, false);
      }
    } catch (e) {
      if (seq !== reqSeqRef.current || isAbortError(e)) return;
      setError(e instanceof Error ? e.message : "Failed to refresh company blogs");
    } finally {
      if (seq === reqSeqRef.current) {
        setRefreshing(false);
        setLoading(false);
        setLoadingMore(false);
      }
    }
  };

  const openPost = (post: CompanyBlogPost) => {
    onOpenReader({
      clusterId: post.cluster_id ?? null,
      articleId: post.id,
      title: post.title,
      sourceId: post.source_id,
      sourceName: post.source_name,
      sourceDomain: post.source_domain,
      company: post.company,
      region: post.region || "Global",
      url: post.url,
      publishedAt: post.published_at,
      summary: post.raw_summary,
      isOfficialBlog: true,
    });
  };

  const feedCount = data
    ? data.companies.reduce((sum, c) => sum + (c.source_ids?.length || 1), 0)
    : 18;
  const companyCount = data?.companies.length || 17;
  const archiveTotalCount = data
    ? data.archive_total_posts ??
      (data.companies.length > 0
        ? data.companies.reduce((sum, c) => sum + c.count, 0)
        : data.total_posts)
    : 0;
  const showingCount = posts.length;
  const totalCount = data?.total_posts || 0;
  const hasMore = !exhausted && totalCount > showingCount;

  return (
    <section className="mt-6 space-y-5">
      <div className="broadsheet-rule-top flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <div className="flex items-center gap-2 font-sans text-sm font-extrabold uppercase tracking-[0.14em] text-crimson">
            <Building2 className="h-4 w-4 shrink-0" />
            Company Tech &amp; Engineering Blogs
          </div>
          <p className="mt-1 font-serif text-[15px] text-ink-soft">
            Direct engineering, research, and product announcements from{" "}
            <strong>{feedCount} blog feeds</strong> across{" "}
            <strong>{companyCount} companies</strong>
            {data ? ` (${archiveTotalCount.toLocaleString()} archived posts)` : ""} — NVIDIA
            combines its corporate and developer blogs. Click any headline to read in-app.
          </p>
        </div>

        <button
          type="button"
          disabled={refreshing}
          onClick={handleRefresh}
          className="inline-flex shrink-0 self-start sm:self-center items-center gap-1.5 border border-ink bg-card px-3 py-1.5 font-sans text-xs font-semibold text-ink hover:border-crimson hover:text-crimson disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
          {refreshing ? "Refreshing Blogs…" : "Refresh Live Feeds"}
        </button>
      </div>

      {/* Search + Company Filter Pills */}
      <div className="space-y-3 border border-rule bg-card p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="relative w-full max-w-md">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-muted" />
            <input
              type="search"
              value={query}
              onChange={(e) => handleQueryChange(e.target.value)}
              placeholder="Search company blog posts (e.g. Claude, CUDA, security, Rust)…"
              className="w-full border border-rule bg-paper py-1.5 pl-8 pr-3 font-sans text-xs text-ink placeholder:text-muted focus:border-ink focus:outline-none"
            />
          </div>

          {!loading && data && (
            <div className="font-mono text-[11px] uppercase tracking-wider text-muted">
              Showing <strong className="text-ink">{showingCount.toLocaleString()}</strong> of{" "}
              <strong className="text-ink">{totalCount.toLocaleString()}</strong> posts
            </div>
          )}
        </div>

        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => handleSelectCompany("")}
            className={[
              "border px-2.5 py-1 font-mono text-[11px] uppercase tracking-wider transition-colors",
              selectedCompany === ""
                ? "border-ink bg-ink text-paper"
                : "border-rule bg-paper text-ink-soft hover:border-ink",
            ].join(" ")}
          >
            All Companies
          </button>
          {(data?.companies || []).map((c) => {
            const active = selectedCompany === c.company;
            return (
              <button
                key={c.company}
                type="button"
                onClick={() => handleSelectCompany(c.company)}
                className={[
                  "border px-2.5 py-1 font-mono text-[11px] transition-colors",
                  active
                    ? "border-crimson bg-crimson text-white"
                    : "border-rule bg-paper text-ink-soft hover:border-ink",
                ].join(" ")}
              >
                {c.company}{" "}
                <span className={active ? "opacity-85" : "text-muted"}>({c.count})</span>
              </button>
            );
          })}
        </div>
      </div>

      {error && (
        <div role="alert" className="border border-crimson bg-crimson/5 px-4 py-2.5 text-xs text-crimson">
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-7 gap-y-6" aria-busy="true">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="border-b border-rule pb-5 animate-pulse space-y-2.5">
              <div className="h-3 w-1/2 bg-[#e7dfd0]" />
              <div className="h-5 w-11/12 bg-[#e7dfd0]" />
              <div className="h-5 w-3/4 bg-[#e7dfd0]" />
              <div className="pt-1 space-y-1.5">
                <div className="h-3.5 w-full bg-[#ede6d8]" />
                <div className="h-3.5 w-5/6 bg-[#ede6d8]" />
              </div>
            </div>
          ))}
        </div>
      ) : !data || posts.length === 0 ? (
        <div className="border border-rule bg-card p-8 text-center font-serif text-muted">
          No company blog posts matched your filter. Try clearing the search or clicking{" "}
          <strong>Refresh Live Feeds</strong>.
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-x-7 gap-y-6">
            {posts.map((post) => {
              const safeUrl = safeHttpUrl(post.url);
              return (
                <article
                  key={post.id}
                  className="group flex flex-col justify-between border-b border-rule pb-5"
                >
                  <div>
                    <div className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11px] uppercase tracking-[0.05em] text-muted">
                      <span className="font-bold text-crimson">{post.company}</span>
                      <span>·</span>
                      <span>{post.published_at.slice(0, 10)}</span>
                      <ReaderStatusBadge status={post.reader_status} />
                    </div>
                    <h3 className="font-display text-[1.14rem] font-bold leading-[1.25] text-ink transition-colors group-hover:text-crimson">
                      <button
                        type="button"
                        onClick={() => openPost(post)}
                        className="text-left hover:underline hover:decoration-crimson/60 hover:underline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-crimson"
                      >
                        {post.title}
                      </button>
                    </h3>
                    {post.raw_summary && (
                      <p className="mt-2 font-serif text-[14.5px] leading-[1.52] text-ink-soft line-clamp-4">
                        {post.raw_summary}
                      </p>
                    )}
                  </div>

                  <div className="mt-3 flex items-center justify-between gap-2 border-t border-rule/60 pt-2.5">
                    <button
                      type="button"
                      onClick={() => openPost(post)}
                      className="inline-flex items-center gap-1 border border-crimson/40 bg-crimson/5 px-2.5 py-1 font-mono text-[11px] font-semibold uppercase tracking-wider text-crimson transition-colors hover:border-crimson hover:bg-crimson hover:text-white"
                    >
                      <BookOpen className="h-3 w-3" /> Read here
                    </button>
                    {safeUrl ? (
                      <a
                        href={safeUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-0.5 font-sans text-[12px] text-muted underline decoration-rule hover:text-ink"
                      >
                        {post.source_name}
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : (
                      <span className="font-sans text-[12px] text-muted">{post.source_name}</span>
                    )}
                  </div>
                </article>
              );
            })}
          </div>

          {hasMore && (
            <div className="pt-2 text-center">
              <button
                type="button"
                disabled={loadingMore}
                onClick={handleLoadMore}
                className="inline-flex items-center gap-2 border border-ink bg-card px-5 py-2 font-mono text-[11px] font-semibold uppercase tracking-wider text-ink hover:bg-ink hover:text-paper disabled:opacity-50"
              >
                {loadingMore && <RefreshCw className="h-3.5 w-3.5 animate-spin" />}
                Load more posts ({(totalCount - showingCount).toLocaleString()} remaining)
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
};
