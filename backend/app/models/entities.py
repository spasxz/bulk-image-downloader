from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator):
    """SQLite drops tzinfo; store UTC and hand back aware datetimes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.astimezone(UTC).replace(tzinfo=None) if value and value.tzinfo else value

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=UTC) if value else value


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Website(Base):
    __tablename__ = "websites"

    id: Mapped[int] = mapped_column(primary_key=True)
    host: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    url: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_scanned_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    scans: Mapped[list[ScanJob]] = relationship(
        back_populates="website", cascade="all, delete-orphan", passive_deletes=True
    )


class ScanJob(Base):
    __tablename__ = "scan_jobs"
    __table_args__ = (Index("ix_scan_jobs_status_created", "status", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    website_id: Mapped[int] = mapped_column(
        ForeignKey("websites.id", ondelete="CASCADE"), index=True
    )
    url: Mapped[str] = mapped_column(Text)
    # pending | running | completed | stopped | failed
    status: Mapped[str] = mapped_column(String(16), default="pending")
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[list] = mapped_column(JSON, default=list)

    pages_discovered: Mapped[int] = mapped_column(Integer, default=0)
    pages_scanned: Mapped[int] = mapped_column(Integer, default=0)
    images_found: Mapped[int] = mapped_column(Integer, default=0)
    unique_images: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_images: Mapped[int] = mapped_column(Integer, default=0)
    failed_requests: Mapped[int] = mapped_column(Integer, default=0)
    skipped_images: Mapped[int] = mapped_column(Integer, default=0)
    blocked_by_robots: Mapped[int] = mapped_column(Integer, default=0)
    progress: Mapped[float] = mapped_column(Float, default=0.0)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    website: Mapped[Website] = relationship(back_populates="scans")
    pages: Mapped[list[DiscoveredPage]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", passive_deletes=True
    )
    images: Mapped[list[ImageAsset]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", passive_deletes=True
    )
    downloads: Mapped[list[DownloadJob]] = relationship(back_populates="scan", passive_deletes=True)


class DiscoveredPage(Base):
    __tablename__ = "discovered_pages"
    __table_args__ = (Index("uq_pages_scan_url", "scan_id", "url", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_id: Mapped[int] = mapped_column(ForeignKey("scan_jobs.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    depth: Mapped[int] = mapped_column(Integer, default=0)
    # scanned | failed | blocked
    status: Mapped[str] = mapped_column(String(16))
    http_status: Mapped[int | None] = mapped_column(Integer)
    rendered: Mapped[bool] = mapped_column(Boolean, default=False)
    image_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)

    scan: Mapped[ScanJob] = relationship(back_populates="pages")


class ImageAsset(Base):
    __tablename__ = "image_assets"
    __table_args__ = (
        Index("uq_images_scan_url", "scan_id", "url", unique=True),
        Index("ix_images_scan_format", "scan_id", "format"),
        Index("ix_images_scan_category", "scan_id", "category"),
        Index("ix_images_scan_dup", "scan_id", "is_duplicate"),
        Index("ix_images_scan_size", "scan_id", "size_bytes"),
        Index("ix_images_scan_pixels", "scan_id", "pixels"),
        Index("ix_images_sha256", "sha256"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_id: Mapped[int] = mapped_column(ForeignKey("scan_jobs.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(Text)
    source_page: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(String(255))
    alt: Mapped[str | None] = mapped_column(Text)
    # img | srcset | lazy | css | og | link | script | sitemap ...
    found_via: Mapped[str] = mapped_column(String(24), default="img")
    category: Mapped[str] = mapped_column(String(16), default="other")
    category_locked: Mapped[bool] = mapped_column(Boolean, default=False)

    # ok | failed | pending (found, but the scan stopped before it was fetched)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    format: Mapped[str | None] = mapped_column(String(8))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    pixels: Mapped[int] = mapped_column(Integer, default=0)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64))
    dhash: Mapped[str | None] = mapped_column(String(16))
    has_thumbnail: Mapped[bool] = mapped_column(Boolean, default=False)

    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_type: Mapped[str | None] = mapped_column(String(8))  # exact | similar
    duplicate_of_id: Mapped[int | None] = mapped_column(
        ForeignKey("image_assets.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    scan: Mapped[ScanJob] = relationship(back_populates="images")


class DownloadJob(Base):
    __tablename__ = "download_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_id: Mapped[int | None] = mapped_column(
        ForeignKey("scan_jobs.id", ondelete="SET NULL"), index=True
    )
    website_url: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(String(255))
    # pending | processing | completed | failed
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    total_images: Mapped[int] = mapped_column(Integer, default=0)
    processed_images: Mapped[int] = mapped_column(Integer, default=0)
    failed_images: Mapped[int] = mapped_column(Integer, default=0)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    file_available: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    scan: Mapped[ScanJob | None] = relationship(back_populates="downloads")
    items: Mapped[list[DownloadItem]] = relationship(
        back_populates="download", cascade="all, delete-orphan", passive_deletes=True
    )


class DownloadItem(Base):
    """Snapshot of one image in an archive, so retries survive deletion of the scan."""

    __tablename__ = "download_items"
    __table_args__ = (Index("ix_download_items_job_status", "download_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    download_id: Mapped[int] = mapped_column(ForeignKey("download_jobs.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(Text)
    source_page: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(16))
    alt: Mapped[str | None] = mapped_column(Text)
    format: Mapped[str | None] = mapped_column(String(8))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64))
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    cache_path: Mapped[str | None] = mapped_column(Text)
    archive_path: Mapped[str | None] = mapped_column(Text)
    # pending | downloaded | failed
    status: Mapped[str] = mapped_column(String(16), default="pending")
    error: Mapped[str | None] = mapped_column(Text)

    download: Mapped[DownloadJob] = relationship(back_populates="items")


class ApplicationSettings(Base):
    """Single row (id = 1)."""

    __tablename__ = "application_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Scanning
    max_pages: Mapped[int] = mapped_column(Integer, default=100)
    max_depth: Mapped[int] = mapped_column(Integer, default=4)
    request_timeout: Mapped[int] = mapped_column(Integer, default=20)
    concurrent_requests: Mapped[int] = mapped_column(Integer, default=6)
    crawl_delay: Mapped[float] = mapped_column(Float, default=0.1)
    render_mode: Mapped[str] = mapped_column(String(8), default="auto")
    srcset_mode: Mapped[str] = mapped_column(String(8), default="largest")
    min_dimension: Mapped[int] = mapped_column(Integer, default=3)
    perceptual_detection: Mapped[bool] = mapped_column(Boolean, default=False)
    # Downloads
    zip_filename: Mapped[str] = mapped_column(String(120), default="website-images.zip")
    include_duplicates: Mapped[bool] = mapped_column(Boolean, default=False)
    organize_by_category: Mapped[bool] = mapped_column(Boolean, default=True)
    archive_retention_days: Mapped[int] = mapped_column(Integer, default=7)
    # Storage
    max_archive_mb: Mapped[int] = mapped_column(Integer, default=5000)
    max_cache_mb: Mapped[int] = mapped_column(Integer, default=10000)
    auto_cleanup: Mapped[bool] = mapped_column(Boolean, default=True)
    theme: Mapped[str] = mapped_column(String(8), default="dark")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
