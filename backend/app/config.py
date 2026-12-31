"""Process-level configuration, read from environment variables / .env.

User-editable preferences live in the database (ApplicationSettings); this file only
holds what an operator sets at deploy time, including hard safety ceilings.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Advanced Bulk Website Image Downloader"
    app_version: str = "1.0.0"
    log_level: str = "INFO"

    data_dir: Path = Path("./data")
    database_url: str | None = None

    # Exported frontend to serve from this process (npm run build:static). Skipped if absent.
    web_dir: Path = Path(__file__).resolve().parents[1] / "web"

    # Browser origins allowed to call the API directly. Empty = same-origin only.
    cors_origins: str = ""

    # Crawler identity and concurrency
    user_agent: str = "Mozilla/5.0 (compatible; BulkImageDownloader/1.0)"
    robots_agent: str = "BulkImageDownloader"
    max_concurrent_scans: int = Field(3, ge=1, le=20)
    max_concurrent_downloads: int = Field(2, ge=1, le=10)
    max_concurrent_renders: int = Field(2, ge=1, le=10)

    # Hard ceilings, not exposed in the UI
    max_image_bytes: int = 50 * 1024 * 1024
    max_page_bytes: int = 10 * 1024 * 1024
    max_images_per_scan: int = 20_000
    max_redirects: int = 5
    min_free_disk_bytes: int = 500 * 1024 * 1024

    # Security
    allowed_ports: str = "80,443,8080,8443"
    # Exact host:port pairs exempt from private-address blocking (tests / own LAN only).
    ssrf_allowlist: str = ""
    # Optional corporate egress proxy. DNS is then resolved by the proxy.
    outbound_proxy: str | None = None
    rate_limit_scans_per_minute: int = 10
    rate_limit_downloads_per_minute: int = 30
    rate_limit_requests_per_minute: int = 1200

    # Playwright
    rendering_enabled: bool = True
    chromium_executable: str | None = None

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.data_dir.resolve() / 'app.db'}"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def archive_dir(self) -> Path:
        return self.data_dir / "archives"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def port_set(self) -> set[int]:
        return {int(p) for p in self.allowed_ports.split(",") if p.strip()}

    @property
    def allowlist(self) -> set[str]:
        return {h.strip().lower() for h in self.ssrf_allowlist.split(",") if h.strip()}

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.cache_dir, self.archive_dir, self.tmp_dir):
            path.mkdir(parents=True, exist_ok=True, mode=0o700)


@lru_cache
def get_config() -> Config:
    return Config()
