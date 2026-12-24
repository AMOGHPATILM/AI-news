import type {
  CompanyBlogsResponse,
  EditionDetail,
  EditionSummary,
  MagazineIssue,
  MagazineMonthOption,
  ReaderPayload,
  SectionName,
} from "./types";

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

export function fetchEditions(): Promise<{ editions: EditionSummary[] }> {
  return jsonRequest("/api/editions");
}

export function fetchEdition(id: number): Promise<EditionDetail> {
  return jsonRequest(`/api/editions/${id}`);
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
  refresh = false
): Promise<ReaderPayload> {
  return jsonRequest(`/api/clusters/${clusterId}/reader?refresh=${refresh}`);
}

export function fetchArticleReader(
  articleId: number,
  clusterId?: number,
  refresh = false
): Promise<ReaderPayload> {
  const q = new URLSearchParams({ refresh: String(refresh) });
  if (clusterId !== undefined) q.set("cluster_id", String(clusterId));
  return jsonRequest(`/api/articles/${articleId}/reader?${q.toString()}`);
}

export function fetchCompanyBlogs(params: {
  company?: string;
  q?: string;
  limit?: number;
} = {}): Promise<CompanyBlogsResponse> {
  const sp = new URLSearchParams();
  if (params.company) sp.set("company", params.company);
  if (params.q) sp.set("q", params.q);
  if (params.limit) sp.set("limit", String(params.limit));
  return jsonRequest(`/api/blogs?${sp.toString()}`);
}

export function refreshCompanyBlogs(): Promise<{ blogs: CompanyBlogsResponse }> {
  return jsonRequest("/api/blogs/refresh", { method: "POST" });
}

export function fetchMagazineMonths(): Promise<{ months: MagazineMonthOption[] }> {
  return jsonRequest("/api/magazine/months");
}

export function fetchMagazineIssue(
  yearMonth: string,
  refresh = false
): Promise<MagazineIssue> {
  return jsonRequest(`/api/magazine/${encodeURIComponent(yearMonth)}?refresh=${refresh}`);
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
