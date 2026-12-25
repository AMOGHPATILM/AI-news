import type {
  CompanyBlogsResponse,
  EditionDetail,
  EditionSummary,
  MagazineIssue,
  MagazineMonthOption,
  ReaderPayload,
  SectionName,
} from "./types";

export function safeHttpUrl(url?: string | null): string | undefined {
  if (!url) return undefined;
  const trimmed = url.trim();
  if (!trimmed) return undefined;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.toString();
    }
    return undefined;
  } catch {
    return undefined;
  }
}

export function extractDomain(url?: string | null): string {
  const safe = safeHttpUrl(url);
  if (!safe) return "source";
  try {
    return new URL(safe).hostname.replace(/^www\./, "");
  } catch {
    return "source";
  }
}

export function isGoogleNewsWrapper(url?: string | null): boolean {
  if (!url) return false;
  return /news\.google\.com\/rss\/articles\//i.test(url);
}

export function isArxivUrl(url?: string | null): boolean {
  if (!url) return false;
  return /arxiv\.org\/(abs|html|pdf)\//i.test(url);
}

export function isPdfUrl(url?: string | null): boolean {
  if (!url) return false;
  return /\.pdf($|[?#])/i.test(url);
}

async function jsonRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      detail = data.detail || detail;
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export function fetchEditions(signal?: AbortSignal): Promise<{ editions: EditionSummary[] }> {
  return jsonRequest("/api/editions", { signal });
}

export function fetchEdition(id: number, signal?: AbortSignal): Promise<EditionDetail> {
  return jsonRequest(`/api/editions/${id}`, { signal });
}

export function buildEdition(params: {
  range_days: number;
  start_date?: string | null;
  end_date?: string | null;
  refresh_sources: boolean;
  edition_id?: number | null;
}): Promise<EditionDetail> {
  return jsonRequest("/api/editions/build", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export function fetchClusterReader(
  clusterId: number,
  refresh = false,
  signal?: AbortSignal
): Promise<ReaderPayload> {
  return jsonRequest(`/api/clusters/${clusterId}/reader?refresh=${refresh}`, { signal });
}

export function fetchArticleReader(
  articleId: number,
  clusterId?: number | null,
  refresh = false,
  signal?: AbortSignal
): Promise<ReaderPayload> {
  const q = new URLSearchParams({ refresh: String(refresh) });
  if (clusterId !== undefined && clusterId !== null) q.set("cluster_id", String(clusterId));
  return jsonRequest(`/api/articles/${articleId}/reader?${q.toString()}`, { signal });
}

export function fetchCompanyBlogs(
  params: {
    company?: string;
    q?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal
): Promise<CompanyBlogsResponse> {
  const sp = new URLSearchParams();
  if (params.company) sp.set("company", params.company);
  if (params.q) sp.set("q", params.q);
  if (params.limit) sp.set("limit", String(params.limit));
  if (params.offset !== undefined && params.offset > 0) sp.set("offset", String(params.offset));
  return jsonRequest(`/api/blogs?${sp.toString()}`, { signal });
}

export function fetchBlogs(
  params: {
    company?: string;
    q?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal
): Promise<CompanyBlogsResponse> {
  return fetchCompanyBlogs(params, signal);
}

export function refreshCompanyBlogs(): Promise<{ blogs: CompanyBlogsResponse }> {
  return jsonRequest("/api/blogs/refresh", { method: "POST" });
}

export function fetchMagazineMonths(
  signal?: AbortSignal
): Promise<{ months: MagazineMonthOption[] }> {
  return jsonRequest("/api/magazine/months", { signal });
}

export function fetchMagazineIssue(
  yearMonth: string,
  refresh = false,
  signal?: AbortSignal
): Promise<MagazineIssue> {
  return jsonRequest(`/api/magazine/${encodeURIComponent(yearMonth)}?refresh=${refresh}`, {
    signal,
  });
}

export function updateEditionItem(
  editionId: number,
  clusterId: number,
  patch: {
    pinned?: boolean;
    hidden?: boolean;
    section?: SectionName;
    sort_order?: number;
  }
): Promise<EditionDetail> {
  return jsonRequest(`/api/editions/${editionId}/items/${clusterId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function reorderSection(
  editionId: number,
  section: SectionName,
  clusterIds: number[]
): Promise<EditionDetail> {
  return jsonRequest(`/api/editions/${editionId}/reorder`, {
    method: "POST",
    body: JSON.stringify({ section, cluster_ids: clusterIds }),
  });
}

export function publishEdition(editionId: number): Promise<EditionDetail> {
  return jsonRequest(`/api/editions/${editionId}/publish`, {
    method: "POST",
  });
}
