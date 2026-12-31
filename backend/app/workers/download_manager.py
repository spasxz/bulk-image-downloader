from __future__ import annotations

import asyncio
import logging
import shutil
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_config
from app.crawler.fetching import HostThrottle, download_to_file, with_retries
from app.crawler.media import NotAnImageError, inspect_image
from app.crawler.robots import RobotsCache
from app.database.session import load_settings, run_db
from app.models import DownloadItem, DownloadJob
from app.models.entities import utcnow
from app.security.http_client import FetchError, SafeHttpClient
from app.security.urls import UnsafeURLError
from app.services import archive as zips
from app.services.storage import archive_path, invalidate_usage, new_temp_file
from app.utils.text import with_extension

log = logging.getLogger(__name__)


@dataclass
class _Ready:
    item: DownloadItem
    path: Path
    temporary: bool


class DownloadManager:
    """Builds ZIP archives in the background."""

    def __init__(self) -> None:
        self._slots = asyncio.Semaphore(get_config().max_concurrent_downloads)
        self._tasks: dict[int, asyncio.Task] = {}

    @property
    def active(self) -> int:
        return len(self._tasks)

    def is_active(self, download_id: int) -> bool:
        return download_id in self._tasks

    def start(self, download_id: int) -> None:
        self._tasks[download_id] = asyncio.create_task(self._run(download_id))

    async def cancel(self, download_id: int) -> None:
        if task := self._tasks.get(download_id):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def recover(self) -> None:
        """Item results are only saved together with a finished archive, so an interrupted
        job can simply run again."""
        ids = await run_db(
            lambda s: s.scalars(
                select(DownloadJob.id).where(DownloadJob.status.in_(("pending", "processing")))
            ).all()
        )
        for download_id in ids:
            self.start(download_id)

    async def close(self) -> None:
        for download_id in list(self._tasks):
            await self.cancel(download_id)

    async def _run(self, download_id: int) -> None:
        try:
            async with self._slots:
                await self._build(download_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("Download %s failed", download_id)
            disk_full = isinstance(exc, OSError) and exc.errno == 28
            message = (
                "The server ran out of disk space."
                if disk_full
                else ("The archive could not be created. See the server log for details.")
            )
            await self._update(
                download_id,
                status="failed",
                error=message,
                finished_at=utcnow(),
                file_available=archive_path(download_id).exists(),
            )
        finally:
            self._tasks.pop(download_id, None)
            invalidate_usage()

    async def _update(self, download_id: int, **values) -> None:
        await run_db(
            lambda s: s.execute(
                update(DownloadJob).where(DownloadJob.id == download_id).values(**values)
            )
        )

    async def _build(self, download_id: int) -> None:
        def load(session: Session):
            job = session.get(DownloadJob, download_id)
            items = session.scalars(
                select(DownloadItem)
                .where(DownloadItem.download_id == download_id)
                .order_by(DownloadItem.id)
            ).all()
            settings = load_settings(session)
            session.expunge_all()
            return job, items, settings

        job, items, settings = await run_db(load)
        if job is None:
            return
        final = archive_path(download_id)
        if not final.exists():
            for item in items:  # nothing to build on: start over
                item.status, item.archive_path = "pending", None
        done = [i for i in items if i.status == "downloaded"]
        todo = [i for i in items if i.status != "downloaded"]
        await self._update(
            download_id,
            status="processing",
            error=None,
            processed_images=len(done),
            failed_images=0,
            finished_at=None,
        )

        limit = settings.max_archive_mb * 1024 * 1024
        names = zips.NameAllocator(
            job.options.get("organize_by_category", True), [i.archive_path for i in done]
        )
        scratch = await asyncio.to_thread(new_temp_file, "zip")
        manifest = await asyncio.to_thread(new_temp_file, "csv")
        counters = {"processed": len(done), "failed": 0}
        reporter = asyncio.create_task(self._report(download_id, counters))
        try:
            with zips.open_archive(scratch) as archive:
                if done:
                    await asyncio.to_thread(zips.copy_entries, final, archive)
                await self._add_items(archive, scratch, todo, names, limit, settings, counters)
                rows = [self._manifest_row(i) for i in items]
                await asyncio.to_thread(zips.write_manifest, archive, rows, manifest)
            reporter.cancel()

            failed = [i for i in items if i.status == "failed"]
            succeeded = len(items) - len(failed)
            size = scratch.stat().st_size
            if succeeded:
                scratch.replace(final)
            else:
                first = failed[0].error if failed else "No images"
                job.error = f"None of the images could be downloaded. First error: {first}"
            days = settings.archive_retention_days

            def save(session: Session) -> None:
                for item in todo:
                    session.merge(item)
                session.execute(
                    update(DownloadJob)
                    .where(DownloadJob.id == download_id)
                    .values(
                        status="completed" if succeeded else "failed",
                        error=None if succeeded else job.error,
                        processed_images=len(items),
                        failed_images=len(failed),
                        size_bytes=size if succeeded else 0,
                        file_available=bool(succeeded),
                        finished_at=utcnow(),
                        expires_at=utcnow() + timedelta(days=days) if days else None,
                    )
                )

            await run_db(save)
        finally:
            reporter.cancel()
            await asyncio.gather(reporter, return_exceptions=True)
            scratch.unlink(missing_ok=True)
            manifest.unlink(missing_ok=True)

    async def _report(self, download_id: int, counters: dict) -> None:
        while True:
            await asyncio.sleep(1)
            await self._update(
                download_id,
                processed_images=counters["processed"],
                failed_images=counters["failed"],
            )

    async def _add_items(
        self,
        archive,
        scratch: Path,
        items: list[DownloadItem],
        names: zips.NameAllocator,
        limit: int,
        settings,
        counters: dict,
    ) -> None:
        """Several fetchers feed one writer through a small queue (a ZIP has one writer)."""
        source = iter(items)
        workers = settings.concurrent_requests
        ready: asyncio.Queue[_Ready | None] = asyncio.Queue(maxsize=workers)
        throttle = HostThrottle(settings.crawl_delay)

        def fail(item: DownloadItem, message: str) -> None:
            item.status, item.error, item.archive_path = "failed", message, None
            counters["processed"] += 1
            counters["failed"] += 1

        async with SafeHttpClient(settings.request_timeout, workers) as client:
            robots = RobotsCache(client)

            async def fetcher() -> None:
                for item in source:
                    try:
                        await ready.put(await self._obtain(client, robots, throttle, item))
                    except (FetchError, UnsafeURLError, NotAnImageError) as exc:
                        fail(item, str(exc))

            async def fetch_all() -> None:
                try:
                    async with asyncio.TaskGroup() as group:
                        for _ in range(workers):
                            group.create_task(fetcher())
                finally:
                    await ready.put(None)

            producer = asyncio.create_task(fetch_all())
            try:
                while (entry := await ready.get()) is not None:
                    item = entry.item
                    try:
                        if archive.start_dir + item.size_bytes > limit:
                            fail(
                                item, f"Skipped: archive size limit ({limit // 1024**2} MB) reached"
                            )
                            continue
                        free = shutil.disk_usage(scratch.parent).free
                        if free - item.size_bytes < get_config().min_free_disk_bytes:
                            fail(item, "Skipped: the server is low on disk space")
                            continue
                        item.archive_path = names.allocate(
                            item.category, with_extension(item.filename, item.format)
                        )
                        await asyncio.to_thread(
                            zips.add_file, archive, entry.path, item.archive_path
                        )
                        item.status, item.error = "downloaded", None
                        counters["processed"] += 1
                    finally:
                        if entry.temporary:
                            entry.path.unlink(missing_ok=True)
                await producer
            finally:
                producer.cancel()
                while not ready.empty():
                    left = ready.get_nowait()
                    if left and left.temporary:
                        left.path.unlink(missing_ok=True)
                await asyncio.gather(producer, return_exceptions=True)
                await robots.close()

    async def _obtain(
        self,
        client: SafeHttpClient,
        robots: RobotsCache,
        throttle: HostThrottle,
        item: DownloadItem,
    ) -> _Ready:
        """Use the copy kept from the scan, or download the original again."""
        if item.cache_path:
            cached = get_config().data_dir / item.cache_path
            if cached.is_file():
                return _Ready(item, cached, temporary=False)
        if not await robots.allowed(item.url):
            raise FetchError("Blocked by robots.txt")
        file = await with_retries(
            item.url,
            throttle,
            lambda: download_to_file(
                client, item.url, item.source_page, get_config().max_image_bytes
            ),
        )
        try:
            info = await asyncio.to_thread(inspect_image, file.path)
        except BaseException:
            file.path.unlink(missing_ok=True)
            raise
        item.format, item.width, item.height = info.format, info.width, info.height
        item.size_bytes, item.sha256 = file.size, file.sha256
        return _Ready(item, file.path, temporary=True)

    @staticmethod
    def _manifest_row(item: DownloadItem) -> dict:
        return {
            "archive_path": (item.archive_path or "").removeprefix(f"{zips.ROOT}/"),
            "original_filename": item.filename,
            "source_url": item.url,
            "source_page": item.source_page,
            "alt_text": item.alt or "",
            "category": item.category,
            "format": item.format or "",
            "width": item.width or "",
            "height": item.height or "",
            "size_bytes": item.size_bytes or "",
            "sha256": item.sha256 or "",
            "is_duplicate": "yes" if item.is_duplicate else "no",
            "download_status": item.status,
            "error": item.error or "",
        }
