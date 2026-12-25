export const SECTION_ORDER = [
  "Top Stories",
  "Models & Products",
  "Research",
  "Business",
  "Policy",
  "Around the World",
] as const;

export type SectionName = (typeof SECTION_ORDER)[number];

export interface StorySource {
  id: number;
  source_id: string;
  source_name: string;
  source_domain: string;
  url: string;
  canonical_url: string;
  title: string;
  published_at: string;
  region: string;
  hn_points: number;
  hn_comments: number;
  hn_object_id?: string | null;
  hn_discussion_url?: string;
  arxiv_id?: string | null;
  is_primary: number;
}

export interface ScoreBreakdown {
  unique_domains?: number;
  max_source_tier?: number;
  avg_source_tier?: number;
  hn_points?: number;
  hn_comments?: number;
  official_lab_source?: boolean;
  metadata_only?: boolean;
}

export interface Story {
  cluster_id: number;
  cluster_key: string;
  headline: string;
  summary: string;
  summary_method: string;
  primary_date: string;
  latest_date: string;
  region: string;
  section: SectionName;
  auto_section: string;
  pinned: boolean;
  hidden: boolean;
  sort_order: number;
  source_count: number;
  domain_count: number;
  quality_score: number;
  impact_score: number;
  breadth_score: number;
  recency_score: number;
  total_score: number;
  hn_points: number;
  hn_comments: number;
  score_breakdown: ScoreBreakdown;
  sources: StorySource[];
}

export interface SourceHealthEntry {
  id: string;
  name: string;
  url: string;
  source_type: string;
  category: string;
  quality_tier: number;
  supports_date_search: boolean;
  notes: string;
  status: "ok" | "partial" | "rate_limited" | "failed" | "skipped" | "never_run";
  http_status: number | null;
  items_fetched: number;
  items_in_window: number;
  items_new: number;
  oldest_item_date: string | null;
  newest_item_date: string | null;
  duration_ms?: number;
  db_total_articles: number;
  db_oldest_date: string | null;
  gap_note: string | null;
  error_message: string | null;
}

export interface SourceHealthSnapshot {
  run: {
    id: number;
    started_at: string;
    finished_at: string | null;
    range_days: number;
    window_start: string;
    window_end: string;
    status: string;
    total_fetched: number;
    total_new: number;
    sources_ok: number;
    sources_partial: number;
    sources_failed: number;
  } | null;
  summary: {
    total: number;
    ok: number;
    partial: number;
    rate_limited: number;
    failed: number;
  };
  sources: SourceHealthEntry[];
}

export interface EditionSummary {
  id: number;
  issue_number: number;
  title: string;
  subtitle: string;
  range_days: number;
  window_start: string;
  window_end: string;
  status: "draft" | "published";
  created_at: string;
  updated_at: string;
  published_at: string | null;
  visible_stories: number;
}

export interface EditionDetail {
  id: number;
  issue_number: number;
  title: string;
  subtitle: string;
  range_days: number;
  window_start: string;
  window_end: string;
  status: "draft" | "published";
  fetch_run_id: number | null;
  created_at: string;
  updated_at: string;
  published_at: string | null;
  stats: {
    visible_stories: number;
    hidden_stories: number;
    pinned_stories: number;
  };
  sections: Record<SectionName, Story[]>;
  hidden_stories: Story[];
  source_health: SourceHealthSnapshot;
}

export interface ReaderBlock {
  type: "h2" | "p" | "quote" | "li";
  text: string;
}

export interface ReaderComment {
  id?: string;
  author: string;
  created_at: string | null;
  text: string;
  reply_count?: number;
}

export interface ReaderSwitchedFrom {
  article_id: number;
  source_name: string;
  url: string;
  reason: string;
}

export interface ReaderAlternateSource {
  id?: number;
  article_id?: number;
  source_id?: string;
  source_name: string;
  source_domain?: string;
  url: string;
  title?: string;
  published_at?: string;
  is_primary?: boolean;
  reader_status?: string | null;
  hn_object_id?: string | null;
  arxiv_id?: string | null;
}

export interface ReaderTarget {
  clusterId?: number | null;
  articleId: number;
  title: string;
  sourceId?: string;
  sourceName: string;
  sourceDomain?: string;
  company?: string | null;
  region?: string | null;
  url: string;
  publishedAt?: string | null;
  summary?: string;
  isOfficialBlog?: boolean;
  alternateSources?: ReaderAlternateSource[];
}

export interface ReaderPayload {
  article_id: number;
  cluster_id?: number | null;
  source_id: string;
  source_name: string;
  source_domain?: string;
  company?: string | null;
  is_official_blog?: boolean;
  url: string;
  canonical_url?: string;
  title: string;
  author: string | null;
  published_at: string | null;
  region: string | null;
  status: "ok" | "partial" | "blocked" | "error";
  http_status: number | null;
  blocks: ReaderBlock[];
  comments: ReaderComment[];
  word_count: number;
  read_minutes: number;
  message: string | null;
  cached: boolean;
  fetched_at?: string;
  switched_from?: ReaderSwitchedFrom | null;
  extra_links: {
    arxiv_html?: string;
    arxiv_pdf?: string;
    hn_discussion?: string;
  };
  alternate_sources: ReaderAlternateSource[];
}

export interface CompanyBlogSummary {
  company: string;
  source_ids: string[];
  category: string;
  count: number;
  latest_date: string | null;
  url: string;
}

export interface CompanyBlogPost {
  id: number;
  cluster_id?: number | null;
  source_id: string;
  source_name: string;
  source_domain: string;
  company: string;
  url: string;
  title: string;
  raw_summary: string;
  author: string;
  published_at: string;
  region: string;
  hn_points: number;
  reader_status: "ok" | "partial" | "blocked" | "error" | string | null;
}

export interface CompanyBlogsResponse {
  companies: CompanyBlogSummary[];
  posts: CompanyBlogPost[];
  total_posts: number;
  archive_total_posts?: number;
}

export interface MagazineMonthOption {
  year_month: string;
  label: string;
  issue_label: string;
  article_count: number;
}

export interface MagazineAlternateSource {
  article_id: number;
  source_id?: string;
  source_name: string;
  url: string;
  is_primary?: boolean;
  reader_status?: string | null;
}

export interface MagazineStory {
  article_id: number;
  cluster_id?: number | null;
  cluster_key: string;
  headline: string;
  summary: string;
  summary_method: string;
  date: string;
  region: string;
  section: string;
  total_score: number;
  domain_count: number;
  hn_points: number;
  primary_url: string;
  is_official_blog?: boolean;
  alternate_sources?: MagazineAlternateSource[];
  sources: {
    article_id: number;
    source_id: string;
    label: string;
    url: string;
    published_at: string;
    hn_discussion_url?: string | null;
  }[];
}

export interface MagazineBlogItem {
  article_id: number;
  cluster_id?: number | null;
  company: string;
  source_name: string;
  title: string;
  summary: string;
  date: string;
  url: string;
  hn_points: number;
  is_official_blog?: boolean;
  alternate_sources?: MagazineAlternateSource[];
}

export interface MagazineTimelineItem {
  article_id: number;
  cluster_id?: number | null;
  date: string;
  headline: string;
  section: string;
  region: string;
  url: string;
  hn_points: number;
  is_official_blog?: boolean;
  alternate_sources?: MagazineAlternateSource[];
}

export interface MagazineIssue {
  year_month: string;
  month_label: string;
  issue_label: string;
  window_start: string;
  window_end: string;
  is_current_month: boolean;
  generated_at: string;
  stats: {
    total_articles: number;
    unique_clusters: number;
    unique_domains: number;
    sources_with_data: number;
    sources_total: number;
    official_lab_posts: number;
    engineering_blog_posts: number;
    curated_stories: number;
  };
  region_breakdown: { region: string; count: number; pct: number }[];
  top_companies: { company: string; mentions: number }[];
  defining_stories: MagazineStory[];
  chapters: Record<string, MagazineStory[]>;
  company_blogs: MagazineBlogItem[];
  timeline: MagazineTimelineItem[];
  source_coverage: {
    id: string;
    name: string;
    category: string;
    count: number;
    oldest_in_month: string | null;
    status: "covered" | "gap";
    note: string;
  }[];
  available_months: MagazineMonthOption[];
}
