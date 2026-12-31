from __future__ import annotations

import asyncio
import logging

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import get_config
from app.crawler.engine import Progress, ScanEngine, ScanFailedError, ScanOptions
from app.crawler.renderer import BrowserPool
from app.database.session import run_db
from app.models import ImageAsset, ScanJob
from app.models.entities import utcnow
from app.services.storage import invalidate_usage

log = logging.getLogger(__name__)
_COUNTERS = (
    "pages_discovered",
    "pages_scanned",
    "images_found",
    "unique_images",
    "duplicate_images",
    "failed_requests",
    "skipped_images",
    "blocked_by_robots",
)


def recount(session: Session, scan_id: int) -> None:
    """Recompute image totals from the rows; used after edits and at the end of a scan."""
    session.flush()
    total, duplicates = session.execute(
        select(func.count(), func.coalesce(func.sum(ImageAsset.is_duplicate), 0)).where(
            ImageAsset.scan_id == scan_id, ImageAsset.status != "failed"
        )
    ).one()
    session.execute(
        update(ScanJob)
        .where(ScanJob.id == scan_id)
        .values(images_found=total, duplicate_images=duplicates, unique_images=total - duplicates)
    )


class ScanManager:
    """Runs scans as background tasks, a few at a time."""

    def __init__(self) -> None:
        self.browsers = BrowserPool()
        self._slots = asyncio.Semaphore(get_config().max_concurrent_scans)
        self._tasks: dict[int, asyncio.Task] = {}
        self._stops: dict[int, asyncio.Event] = {}
        self._engines: dict[int, ScanEngine] = {}

    @property
    def active(self) -> int:
        return len(self._tasks)

    def is_active(self, scan_id: int) -> bool:
        return scan_id in self._tasks

    async def recover(self) -> None:
        """Scans cut off by a restart keep their results and are marked as stopped."""

        def work(session: Session) -> None:
            ids = session.scalars(
                select(ScanJob.id).where(ScanJob.status.in_(("pending", "running")))
            ).all()
            for scan_id in ids:
                scan = session.get(ScanJob, scan_id)
                scan.status, scan.finished_at = "stopped", utcnow()
                scan.error = "Interrupted by a server restart. Results found so far were kept."
                recount(session, scan_id)

        await run_db(work)

    def start(self, scan_id: int, url: str, options: ScanOptions) -> None:
        self._stops[scan_id] = asyncio.Event()
        self._tasks[scan_id] = asyncio.create_task(self._run(scan_id, url, options))

    def stop(self, scan_id: int) -> bool:
        event = self._stops.get(scan_id)
        if event is None:
            return False
        event.set()
        return True

    async def stop_and_wait(self, scan_id: int) -> None:
        task = self._tasks.get(scan_id)
        if self.stop(scan_id) and task:
            await asyncio.gather(task, return_exceptions=True)

    def live_progress(self, scan_id: int) -> Progress | None:
        engine = self._engines.get(scan_id)
        return engine.snapshot() if engine else None

    async def close(self) -> None:
        for event in self._stops.values():
            event.set()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        await self.browsers.close()

    async def _run(self, scan_id: int, url: str, options: ScanOptions) -> None:
        stop = self._stops[scan_id]
        status, error = "failed", None
        engine: ScanEngine | None = None
        try:
            acquire = asyncio.create_task(self._slots.acquire())
            waiting = asyncio.create_task(stop.wait())
            await asyncio.wait({acquire, waiting}, return_when=asyncio.FIRST_COMPLETED)
            waiting.cancel()
            if not acquire.done():
                acquire.cancel()
                status = "stopped"
                return
            try:
                if stop.is_set():
                    status = "stopped"
                    return
                engine = self._engines[scan_id] = ScanEngine(
                    scan_id, url, options, self.browsers, stop
                )
                await self._save(scan_id, status="running", started_at=utcnow())
                saver = asyncio.create_task(self._save_periodically(scan_id, engine))
                try:
                    status = "completed" if await engine.run() else "stopped"
                finally:
                    saver.cancel()
                    await asyncio.gather(saver, return_exceptions=True)
            finally:
                self._slots.release()
        except ScanFailedError as exc:
            error = str(exc)
        except Exception:
            log.exception("Scan %s failed", scan_id)
            error = "An unexpected error stopped this scan. See the server log for details."
        finally:
            values: dict = {"status": status, "error": error, "finished_at": utcnow()}
            if engine:
                values |= self._counters(engine.progress)
            if status == "completed":
                values["progress"] = 100.0
            try:
                await self._save(scan_id, **values)
                await run_db(lambda s: recount(s, scan_id))
            finally:
                self._tasks.pop(scan_id, None)
                self._stops.pop(scan_id, None)
                self._engines.pop(scan_id, None)
                invalidate_usage()

    @staticmethod
    def _counters(progress: Progress) -> dict:
        values = {name: getattr(progress, name) for name in _COUNTERS}
        return values | {"progress": progress.percent, "notes": list(progress.notes)}

    async def _save(self, scan_id: int, **values) -> None:
        await run_db(
            lambda s: s.execute(update(ScanJob).where(ScanJob.id == scan_id).values(**values))
        )

    async def _save_periodically(self, scan_id: int, engine: ScanEngine) -> None:
        while True:
            await asyncio.sleep(2)
            await self._save(scan_id, **self._counters(engine.progress))
