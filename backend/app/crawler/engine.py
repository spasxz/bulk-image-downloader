"""Crawl one website: discover pages, extract image URLs, fetch and fingerprint images."""

from __future__ import annotations

import asyncio
import itertools
import logging
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_config
from app.crawler.categorize import categorize
from app.crawler.extractor import (
    ImageCandidate,
    PageContent,
    extract_css,
    extract_page,
    image_key,
    image_url,
    needs_rendering,
    normalize_page_url,
)
from app.crawler.fetching import (
    HostThrottle,
    download_to_file,
    raise_for_status,
    with_retries,
)
from app.crawler.media import NotAnImageError, group_similar, inspect_image
from app.crawler.renderer import BrowserPool
from app.crawler.robots import RobotsCache
from app.crawler.sitemap import discover_sitemaps
from app.database.session import run_db
from app.models import DiscoveredPage, ImageAsset
from app.security.http_client import Fetched, FetchError, SafeHttpClient
from app.security.urls import UnsafeURLError, assert_public_target
from app.services.storage import original_path, storage_usage, thumbnail_path
from app.utils.text import filename_from_url, with_extension

log = logging.getLogger(__name__)
_MAX_KNOWN_PAGES = 100_000


class ScanFailedError(Exception):
    """The scan could not start; the message is shown to the user."""


@dataclass
class ScanOptions:
    max_pages: int = 100
    max_depth: int = 4
    request_timeout: int = 20
    concurrent_requests: int = 6
    crawl_delay: float = 0.1
    render_mode: str = "auto"  # auto | always | never
    srcset_mode: str = "largest"  # largest | all
    min_dimension: int = 3
    perceptual_detection: bool = False
    max_cache_mb: int = 10_000


@dataclass
class Progress:
    phase: str = "queued"
    current_url: str | None = None
    pages_discovered: int = 0
    pages_scanned: int = 0
    images_queued: int = 0
    images_processed: int = 0
    images_found: int = 0
    unique_images: int = 0
    duplicate_images: int = 0
    failed_requests: int = 0
    skipped_images: int = 0
    blocked_by_robots: int = 0
    percent: float = 0.0
    notes: list[str] = field(default_factory=list)


@dataclass
class _ImageJob:
    candidate: ImageCandidate
    page_url: str
    is_article: bool


def _site(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


class ScanEngine:
    def __init__(
        self,
        scan_id: int,
        url: str,
        options: ScanOptions,
        browsers: BrowserPool,
        stop_event: asyncio.Event,
    ):
        self.scan_id = scan_id
        self.start_url = url
        self.options = options
        self.progress = Progress()
        self._browsers = browsers
        self._stop = stop_event
        self._client = SafeHttpClient(options.request_timeout, options.concurrent_requests)
        self._robots = RobotsCache(self._client)
        self._throttle = HostThrottle(options.crawl_delay)
        self._requests = asyncio.Semaphore(options.concurrent_requests)
        self._sites = {_site(url)}
        self._sequence = itertools.count()
        self._pages: asyncio.PriorityQueue[tuple[int, int, str]] = asyncio.PriorityQueue()
        self._images: asyncio.Queue[_ImageJob] = asyncio.Queue()
        self._known_pages: set[str] = set()
        self._known_images: set[str] = set()
        self._known_css: set[str] = set()
        self._unfinished: dict[str, _ImageJob] = {}
        self._pages_started = 0
        self._page_rows: list[dict] = []
        self._image_rows: list[dict] = []
        self._first_by_hash: dict[str, int] = {}
        self._flush_lock = asyncio.Lock()
        self._start_error: str | None = None
        self._keep_originals = True

    # ---- lifecycle -----------------------------------------------------------------

    async def run(self) -> bool:
        """Return True when finished, False when stopped by the user."""
        usage = await asyncio.to_thread(storage_usage, 0)
        self._cache_left = self.options.max_cache_mb * 1024 * 1024 - usage["cache_bytes"]
        self._disk_left = usage["disk_free_bytes"] - get_config().min_free_disk_bytes
        work = asyncio.create_task(self._crawl())
        stop = asyncio.create_task(self._stop.wait())
        flusher = asyncio.create_task(self._flush_periodically())
        try:
            await asyncio.wait({work, stop}, return_when=asyncio.FIRST_COMPLETED)
            finished = work.done()
            if not finished:
                self.progress.phase = "stopping"
            await self._cancel(work, stop, flusher)
            if finished:
                work.result()  # surface errors
            else:
                self._keep_unfinished_images()
            await self._flush()
            if finished and self.options.perceptual_detection:
                self.progress.phase = "comparing images"
                await self._mark_similar()
            return finished
        finally:
            await self._cancel(work, stop, flusher)
            await self._robots.close()
            await self._client.close()

    @staticmethod
    async def _cancel(*tasks: asyncio.Task) -> None:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _crawl(self) -> None:
        self.progress.phase = "checking website"
        self.progress.current_url = self.start_url
        try:
            await assert_public_target(self.start_url)
        except UnsafeURLError as exc:
            raise ScanFailedError(str(exc)) from exc
        if not await self._robots.allowed(self.start_url):
            raise ScanFailedError("This website's robots.txt does not allow scanning this URL.")
        self._add_page(self.start_url, 0)
        count = self.options.concurrent_requests
        workers = [asyncio.create_task(self._page_worker()) for _ in range(count)]
        workers += [asyncio.create_task(self._image_worker()) for _ in range(count)]
        try:
            if self.options.max_depth > 0:
                self.progress.phase = "reading sitemap"
                await self._load_sitemaps()
            self.progress.phase = "scanning"
            await self._pages.join()
            if self._start_error:
                if self.progress.pages_scanned == 0:
                    raise ScanFailedError(self._start_error)
                self._note(f"The start page could not be read: {self._start_error}")
            self.progress.phase = "processing images"
            await self._images.join()
        finally:
            await self._cancel(*workers)

    # ---- fetching ------------------------------------------------------------------

    async def _fetch(self, url: str, max_bytes: int, *, page: bool = False) -> Fetched:
        delay = await self._robots.crawl_delay(url) if page else None

        async def once() -> Fetched:
            async with self._requests:
                result = await self._client.get(url, max_bytes)
            raise_for_status(result.status, result.headers)
            return result

        return await with_retries(url, self._throttle, once, delay=delay)

    async def _fetch_quietly(self, url: str, max_bytes: int | None = None) -> Fetched | None:
        """For stylesheets, sitemaps and rendering resources: absence is not an error."""
        try:
            if not await self._robots.allowed(url):
                return None
            return await self._fetch(url, max_bytes or get_config().max_page_bytes)
        except (FetchError, UnsafeURLError):
            return None

    # ---- pages ---------------------------------------------------------------------

    def _add_page(self, url: str, depth: int) -> None:
        url = normalize_page_url(url)
        key = url.split("://", 1)[-1].removeprefix("www.").rstrip("/")
        if (
            depth > self.options.max_depth
            or key in self._known_pages
            or _site(url) not in self._sites
            or len(self._known_pages) >= _MAX_KNOWN_PAGES
        ):
            return
        self._known_pages.add(key)
        self.progress.pages_discovered += 1
        self._pages.put_nowait((depth, next(self._sequence), url))

    async def _load_sitemaps(self) -> None:
        declared = await self._robots.sitemaps(self.start_url)
        found = await discover_sitemaps(
            self.start_url, declared, self._fetch_quietly, max(self.options.max_pages * 5, 500)
        )
        for url in found.pages:
            self._add_page(url, 1)
        for image, page_url in found.images:
            if _site(page_url) in self._sites and (url := image_url(page_url, image)):
                self._add_image(ImageCandidate(url, "sitemap"), page_url, False)

    async def _page_worker(self) -> None:
        while True:
            depth, _seq, url = await self._pages.get()
            try:
                if self._pages_started >= self.options.max_pages:
                    continue
                self._pages_started += 1
                self.progress.current_url = url
                await self._scan_page(url, depth)
            except Exception:
                log.exception("Unexpected error on page %s", url)
                self._page_failed(url, depth, "Unexpected error while reading the page")
            finally:
                self._update_percent()
                self._pages.task_done()

    def _page_failed(
        self, url: str, depth: int, error: str, status: int | None = None, kind: str = "failed"
    ) -> None:
        if kind == "blocked":
            self.progress.blocked_by_robots += 1
        elif kind == "failed":
            self.progress.failed_requests += 1
        if depth == 0:
            self._start_error = error
        self._page_rows.append(
            {"url": url, "depth": depth, "status": kind, "http_status": status, "error": error}
        )

    async def _scan_page(self, url: str, depth: int) -> None:
        if not await self._robots.allowed(url):
            self._pages_started -= 1
            return self._page_failed(url, depth, "Blocked by robots.txt", kind="blocked")
        try:
            document = await self._fetch(url, get_config().max_page_bytes, page=True)
        except (FetchError, UnsafeURLError) as exc:
            return self._page_failed(url, depth, str(exc), getattr(exc, "status", None))

        if depth == 0:
            self._sites.add(_site(document.url))  # example.com -> www.example.org
        elif _site(document.url) not in self._sites:
            return self._page_failed(url, depth, "Redirects to another website", kind="skipped")
        if document.content_type.startswith("image/"):
            self._add_image(ImageCandidate(document.url, "link"), url, False)
            self.progress.pages_scanned += 1
            self._page_rows.append(
                {"url": url, "depth": depth, "status": "scanned", "http_status": document.status}
            )
            return None
        if document.content_type not in ("text/html", "application/xhtml+xml", ""):
            return self._page_failed(url, depth, f"Not a web page ({document.content_type})")

        mode = self.options.srcset_mode
        content = await asyncio.to_thread(extract_page, document.body, document.url, mode)
        rendered = False
        if self.options.render_mode == "always" or (
            self.options.render_mode == "auto" and needs_rendering(content)
        ):
            rendered = await self._render_page(document, content)

        before = len(self._known_images)
        for candidate in content.images:
            self._add_image(candidate, document.url, content.is_article)
        await self._scan_stylesheets(content.stylesheets, document.url)
        for link in content.links:
            self._add_page(link, depth + 1)
        self.progress.pages_scanned += 1
        self._page_rows.append(
            {
                "url": url,
                "depth": depth,
                "status": "scanned",
                "http_status": document.status,
                "title": content.title,
                "rendered": rendered,
                "image_count": len(self._known_images) - before,
            }
        )
        return None

    async def _render_page(self, document: Fetched, content: PageContent) -> bool:
        result = await self._browsers.render(
            document, self._fetch_quietly, self.options.request_timeout
        )
        if result is None:
            if not get_config().rendering_enabled:
                self._note(
                    "JavaScript rendering is turned off, so images that only appear through "
                    "scripts may be missing."
                )
            elif self._browsers.error:
                self._note(f"JavaScript rendering is unavailable: {self._browsers.error}")
            return False
        if _site(result.url) not in self._sites:
            return False
        dynamic = await asyncio.to_thread(
            extract_page, result.html, result.url, self.options.srcset_mode
        )
        known = {image_key(i.url) for i in content.images}

        def add(raw: str, via: str, alt: str = "", context: str = "") -> None:
            url = image_url(result.url, raw)
            if url and image_key(url) not in known:
                known.add(image_key(url))
                content.images.append(ImageCandidate(url, via, alt, context))

        for item in dynamic.images:
            add(item.url, item.via, item.alt, item.context)
        for src, alt, context in result.images:
            add(src, "script", alt, context)
        for css, context in result.backgrounds:
            for item in extract_css(f"x{{background:{css}}}", result.url)[0]:
                add(item.url, "css", context=context)
        # Requests made by scripts. With "largest", renditions the browser chose from a
        # srcset would only add smaller copies, so skip those that appear in the markup.
        for url in result.requested_images:
            if self.options.srcset_mode == "all" or urlsplit(url).path not in result.html:
                add(url, "script")
        content.links = list(dict.fromkeys(content.links + dynamic.links))
        content.stylesheets = list(dict.fromkeys(content.stylesheets + dynamic.stylesheets))
        content.title = dynamic.title or content.title
        content.is_article = content.is_article or dynamic.is_article
        return True

    async def _scan_stylesheets(self, urls: list[str], page_url: str) -> None:
        pending = [(url, 0) for url in urls]
        while pending:
            url, level = pending.pop(0)
            if url in self._known_css or len(self._known_css) > 500:
                continue
            self._known_css.add(url)
            sheet = await self._fetch_quietly(url)
            if sheet is None:
                continue
            text = sheet.body.decode("utf-8", errors="replace")
            images, imports = await asyncio.to_thread(extract_css, text, sheet.url)
            for candidate in images:
                self._add_image(candidate, page_url, False)
            if level < 3:
                pending.extend((item, level + 1) for item in imports)

    # ---- images --------------------------------------------------------------------

    def _add_image(self, candidate: ImageCandidate, page_url: str, is_article: bool) -> None:
        key = image_key(candidate.url)
        if key in self._known_images:
            return
        if len(self._known_images) >= get_config().max_images_per_scan:
            self._note(f"Stopped collecting at {get_config().max_images_per_scan:,} images.")
            return
        self._known_images.add(key)
        job = _ImageJob(candidate, page_url, is_article)
        self._unfinished[candidate.url] = job
        self.progress.images_queued += 1
        self._images.put_nowait(job)

    async def _image_worker(self) -> None:
        while True:
            job = await self._images.get()
            url = job.candidate.url
            try:
                await self._process_image(job)
                self._unfinished.pop(url, None)
            except Exception:
                log.exception("Unexpected error on image %s", url)
                self._image_failed(job, "Unexpected error while processing the image")
                self._unfinished.pop(url, None)
            finally:
                self.progress.images_processed += 1
                self._update_percent()
                self._images.task_done()

    def _image_failed(self, job: _ImageJob, error: str) -> None:
        self.progress.failed_requests += 1
        self._image_rows.append(self._row(job, status="failed", error=error))

    async def _process_image(self, job: _ImageJob) -> None:
        url = job.candidate.url
        if not await self._robots.allowed(url):
            self.progress.blocked_by_robots += 1
            return
        self.progress.current_url = url

        async def once():
            async with self._requests:
                return await download_to_file(
                    self._client, url, job.page_url, get_config().max_image_bytes
                )

        try:
            file = await with_retries(url, self._throttle, once)
        except (FetchError, UnsafeURLError) as exc:
            # URLs guessed from script text are often not real files.
            if job.candidate.via == "script" and getattr(exc, "status", None) in (404, 410):
                self.progress.skipped_images += 1
            else:
                self._image_failed(job, str(exc))
            return
        try:
            thumb = thumbnail_path(self.scan_id, file.sha256)
            try:
                info = await asyncio.to_thread(inspect_image, file.path, thumb)
            except NotAnImageError:
                self.progress.skipped_images += 1
                return
            smallest = self.options.min_dimension
            if info.width and info.height and max(info.width, info.height) < smallest:
                thumb.unlink(missing_ok=True)
                self.progress.skipped_images += 1
                return
            await asyncio.to_thread(self._store_original, file, info.format)
        finally:
            file.path.unlink(missing_ok=True)
        self._image_rows.append(
            self._row(
                job,
                status="ok",
                format=info.format,
                width=info.width,
                height=info.height,
                pixels=(info.width or 0) * (info.height or 0),
                size_bytes=file.size,
                sha256=file.sha256,
                dhash=info.dhash,
                has_thumbnail=info.has_thumbnail,
            )
        )

    def _store_original(self, file, fmt: str) -> None:
        """Keep the file for fast ZIP creation, unless storage is running out."""
        if file.size > min(self._cache_left, self._disk_left):
            self._note(
                "The image cache is full, so some originals will be downloaded again "
                "when you create a ZIP."
            )
            return
        target = original_path(self.scan_id, file.sha256, fmt)
        if target.exists():
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        file.path.replace(target)
        self._cache_left -= file.size
        self._disk_left -= file.size

    def _row(self, job: _ImageJob, **values) -> dict:
        c = job.candidate
        return {
            "url": c.url,
            "source_page": job.page_url,
            "filename": with_extension(filename_from_url(c.url), values.get("format")),
            "alt": c.alt or None,
            "found_via": c.via,
            "category": categorize(
                url=c.url,
                via=c.via,
                alt=c.alt,
                context=c.context,
                source_page=job.page_url,
                is_article=job.is_article,
                width=values.get("width"),
                height=values.get("height"),
            ),
            **values,
        }

    def _keep_unfinished_images(self) -> None:
        """After a stop, remember images that were found but not fetched yet."""
        saved = {row["url"] for row in self._image_rows}
        for url, job in self._unfinished.items():
            if url not in saved:
                self._image_rows.append(self._row(job, status="pending"))
        self._unfinished.clear()

    # ---- progress and persistence --------------------------------------------------

    def _note(self, text: str) -> None:
        if text not in self.progress.notes:
            self.progress.notes.append(text)

    def _update_percent(self) -> None:
        p = self.progress
        pages_total = max(min(p.pages_discovered, self.options.max_pages), 1)
        pages_done = min(self._pages_started, pages_total)
        total = pages_total + p.images_queued
        value = 100 * (pages_done + p.images_processed) / total
        p.percent = round(max(p.percent, min(value, 99.0)), 1)

    async def _flush_periodically(self) -> None:
        while True:
            await asyncio.sleep(1)
            # Shielded: cancelling mid-write would lose rows already taken from the buffer.
            await asyncio.shield(asyncio.ensure_future(self._flush()))

    async def _flush(self) -> None:
        async with self._flush_lock:
            pages, self._page_rows = self._page_rows, []
            images, self._image_rows = self._image_rows, []
            if pages or images:
                await run_db(lambda s: self._write(s, pages, images))

    def _write(self, session: Session, pages: list[dict], images: list[dict]) -> None:
        session.add_all(DiscoveredPage(scan_id=self.scan_id, **row) for row in pages)
        for row in images:
            asset = ImageAsset(scan_id=self.scan_id, **row)
            original = self._first_by_hash.get(asset.sha256) if asset.sha256 else None
            if original is not None:
                asset.is_duplicate = True
                asset.duplicate_type = "exact"
                asset.duplicate_of_id = original
            session.add(asset)
            if asset.status == "failed":
                continue
            self.progress.images_found += 1
            if original is not None:
                self.progress.duplicate_images += 1
                continue
            self.progress.unique_images += 1
            if asset.sha256:
                session.flush()
                self._first_by_hash[asset.sha256] = asset.id

    async def _mark_similar(self) -> None:
        def load(session: Session):
            rows = session.execute(
                select(
                    ImageAsset.id,
                    ImageAsset.dhash,
                    ImageAsset.pixels,
                    ImageAsset.width,
                    ImageAsset.height,
                ).where(
                    ImageAsset.scan_id == self.scan_id,
                    ImageAsset.dhash.is_not(None),
                    ImageAsset.is_duplicate.is_(False),
                )
            )
            return [(r.id, r.dhash, r.pixels, r.width / r.height) for r in rows]

        items = await run_db(load)
        similar = await asyncio.to_thread(group_similar, items)

        def save(session: Session) -> None:
            for image_id, better_id in similar.items():
                asset = session.get(ImageAsset, image_id)
                if asset:
                    asset.is_duplicate = True
                    asset.duplicate_type = "similar"
                    asset.duplicate_of_id = better_id

        if similar:
            await run_db(save)
            self.progress.duplicate_images += len(similar)
            self.progress.unique_images -= len(similar)

    def snapshot(self) -> Progress:
        return replace(self.progress, notes=list(self.progress.notes))
