export type ScanStatus = "pending" | "running" | "completed" | "stopped" | "failed";
export type DownloadStatus = "pending" | "processing" | "completed" | "failed";
export type Category = "product" | "banner" | "gallery" | "logo" | "background" | "blog" | "other";
export type Theme = "dark" | "light" | "system";
export type RenderMode = "auto" | "always" | "never";
export type SrcsetMode = "largest" | "all";

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

interface ScanCounts {
  pages_discovered: number;
  pages_scanned: number;
  images_found: number;
  unique_images: number;
  duplicate_images: number;
  failed_requests: number;
  skipped_images: number;
  blocked_by_robots: number;
}

export interface Scan extends ScanCounts {
  id: number;
  url: string;
  status: ScanStatus;
  error: string | null;
  notes: string[];
  progress: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface ScanProgress extends ScanCounts {
  id: number;
  status: ScanStatus;
  phase: string;
  error: string | null;
  notes: string[];
  current_url: string | null;
  images_queued: number;
  images_processed: number;
  percent: number;
}

export interface ScanOptions {
  max_pages: number;
  max_depth: number;
  request_timeout: number;
  concurrent_requests: number;
  crawl_delay: number;
  render_mode: RenderMode;
  srcset_mode: SrcsetMode;
  min_dimension: number;
  perceptual_detection: boolean;
}

export interface ScannedPage {
  id: number;
  url: string;
  title: string | null;
  depth: number;
  status: "scanned" | "failed" | "blocked" | "skipped";
  http_status: number | null;
  rendered: boolean;
  image_count: number;
  error: string | null;
}

export interface ImageAsset {
  id: number;
  scan_id: number;
  url: string;
  source_page: string;
  filename: string;
  alt: string | null;
  found_via: string;
  category: Category;
  status: "ok" | "failed" | "pending";
  error: string | null;
  format: string | null;
  width: number | null;
  height: number | null;
  size_bytes: number;
  sha256: string | null;
  has_thumbnail: boolean;
  is_duplicate: boolean;
  duplicate_type: "exact" | "similar" | null;
  duplicate_of_id: number | null;
}

export interface ImageFacets {
  total: number;
  unique: number;
  duplicates: number;
  failed: number;
  total_bytes: number;
  formats: Record<string, number>;
  categories: Partial<Record<Category, number>>;
}

export interface DownloadRequest {
  scan_id: number;
  mode: "all" | "selected" | "category" | "format";
  image_ids?: number[];
  categories?: Category[];
  formats?: string[];
  include_duplicates: boolean;
  organize_by_category: boolean;
  filename: string;
}

export interface Download {
  id: number;
  scan_id: number | null;
  website_url: string;
  filename: string;
  status: DownloadStatus;
  options: {
    mode: DownloadRequest["mode"];
    categories: Category[];
    formats: string[];
    include_duplicates: boolean;
    organize_by_category: boolean;
  };
  error: string | null;
  total_images: number;
  processed_images: number;
  failed_images: number;
  size_bytes: number;
  file_available: boolean;
  created_at: string;
  finished_at: string | null;
  expires_at: string | null;
}

export interface DownloadDetail extends Download {
  failed_items: { id: number; url: string; filename: string; error: string | null }[];
}

export interface Settings extends ScanOptions {
  zip_filename: string;
  include_duplicates: boolean;
  organize_by_category: boolean;
  archive_retention_days: number;
  max_archive_mb: number;
  max_cache_mb: number;
  auto_cleanup: boolean;
  theme: Theme;
}

export interface Dashboard {
  websites: number;
  scans: number;
  pages: number;
  images: number;
  unique_images: number;
  downloads: number;
  storage_bytes: number;
  activity: { date: string; scans: number; images: number }[];
  recent_scans: Scan[];
  recent_downloads: Download[];
}

export interface Storage {
  cache_bytes: number;
  archive_bytes: number;
  tmp_bytes: number;
  total_bytes: number;
  disk_free_bytes: number;
}

export interface Health {
  status: "ok" | "degraded";
  version: string;
  database: boolean;
  rendering: "ready" | "unavailable" | "disabled";
  rendering_error: string | null;
  disk_free_bytes: number;
  active_scans: number;
  active_downloads: number;
}
