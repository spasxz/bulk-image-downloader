from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.text import zip_name

Category = Literal["product", "banner", "gallery", "logo", "background", "blog", "other"]
Format = Literal["jpg", "png", "webp", "gif", "svg", "avif"]


class Orm(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ScanOptionsIn(BaseModel):
    """Overrides for one scan; anything omitted comes from Settings."""

    max_pages: int | None = Field(None, ge=1, le=5000)
    max_depth: int | None = Field(None, ge=0, le=20)
    request_timeout: int | None = Field(None, ge=3, le=120)
    concurrent_requests: int | None = Field(None, ge=1, le=20)
    crawl_delay: float | None = Field(None, ge=0, le=30)
    render_mode: Literal["auto", "always", "never"] | None = None
    srcset_mode: Literal["largest", "all"] | None = None
    min_dimension: int | None = Field(None, ge=0, le=2000)
    perceptual_detection: bool | None = None


class ScanCreate(ScanOptionsIn):
    url: str = Field(min_length=1, max_length=4096)


class ScanOut(Orm):
    id: int
    url: str
    status: str
    options: dict
    error: str | None
    notes: list[str]
    pages_discovered: int
    pages_scanned: int
    images_found: int
    unique_images: int
    duplicate_images: int
    failed_requests: int
    skipped_images: int
    blocked_by_robots: int
    progress: float
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ScanProgress(BaseModel):
    id: int
    status: str
    phase: str
    error: str | None
    notes: list[str]
    current_url: str | None
    pages_discovered: int
    pages_scanned: int
    images_queued: int
    images_processed: int
    images_found: int
    unique_images: int
    duplicate_images: int
    failed_requests: int
    skipped_images: int
    blocked_by_robots: int
    percent: float


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class PageOut(Orm):
    id: int
    url: str
    title: str | None
    depth: int
    status: str
    http_status: int | None
    rendered: bool
    image_count: int
    error: str | None


class ImageOut(Orm):
    id: int
    scan_id: int
    url: str
    source_page: str
    filename: str
    alt: str | None
    found_via: str
    category: str
    status: str
    error: str | None
    format: str | None
    width: int | None
    height: int | None
    size_bytes: int
    sha256: str | None
    has_thumbnail: bool
    is_duplicate: bool
    duplicate_type: str | None
    duplicate_of_id: int | None


class ImageFacets(BaseModel):
    total: int
    unique: int
    duplicates: int
    failed: int
    total_bytes: int
    formats: dict[str, int]
    categories: dict[str, int]


class ImageUpdate(BaseModel):
    category: Category


class ImageBulk(BaseModel):
    image_ids: list[int] = Field(min_length=1, max_length=20_000)


class ImageBulkCategory(ImageBulk):
    category: Category


class DownloadCreate(BaseModel):
    scan_id: int
    mode: Literal["all", "selected", "category", "format"] = "all"
    image_ids: list[int] = Field(default_factory=list, max_length=20_000)
    categories: list[Category] = Field(default_factory=list)
    formats: list[Format] = Field(default_factory=list)
    include_duplicates: bool | None = None
    organize_by_category: bool | None = None
    filename: str | None = Field(None, max_length=120)


class DownloadOut(Orm):
    id: int
    scan_id: int | None
    website_url: str
    filename: str
    status: str
    options: dict
    error: str | None
    total_images: int
    processed_images: int
    failed_images: int
    size_bytes: int
    file_available: bool
    created_at: datetime
    finished_at: datetime | None
    expires_at: datetime | None


class DownloadItemOut(Orm):
    id: int
    url: str
    filename: str
    category: str
    format: str | None
    size_bytes: int
    archive_path: str | None
    status: str
    error: str | None


class DownloadDetail(DownloadOut):
    failed_items: list[DownloadItemOut]


class SettingsOut(Orm):
    max_pages: int
    max_depth: int
    request_timeout: int
    concurrent_requests: int
    crawl_delay: float
    render_mode: str
    srcset_mode: str
    min_dimension: int
    perceptual_detection: bool
    zip_filename: str
    include_duplicates: bool
    organize_by_category: bool
    archive_retention_days: int
    max_archive_mb: int
    max_cache_mb: int
    auto_cleanup: bool
    theme: str


class SettingsUpdate(ScanOptionsIn):
    zip_filename: str | None = Field(None, min_length=1, max_length=120)
    include_duplicates: bool | None = None
    organize_by_category: bool | None = None
    archive_retention_days: int | None = Field(None, ge=0, le=365)
    max_archive_mb: int | None = Field(None, ge=10, le=200_000)
    max_cache_mb: int | None = Field(None, ge=0, le=1_000_000)
    auto_cleanup: bool | None = None
    theme: Literal["dark", "light", "system"] | None = None

    @field_validator("zip_filename")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        return zip_name(value) if value else value


class ActivityDay(BaseModel):
    date: str
    scans: int
    images: int


class DashboardOut(BaseModel):
    websites: int
    scans: int
    pages: int
    images: int
    unique_images: int
    downloads: int
    storage_bytes: int
    activity: list[ActivityDay]
    recent_scans: list[ScanOut]
    recent_downloads: list[DownloadOut]


class StorageOut(BaseModel):
    cache_bytes: int
    archive_bytes: int
    tmp_bytes: int
    total_bytes: int
    disk_free_bytes: int


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: bool
    rendering: Literal["ready", "unavailable", "disabled"]
    rendering_error: str | None
    disk_free_bytes: int
    active_scans: int
    active_downloads: int
