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
  range_days: 7 | 30 | 60;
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
  range_days: 7 | 30 | 60;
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
