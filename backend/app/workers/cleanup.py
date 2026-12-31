from __future__ import annotations

import asyncio
import logging
import shutil
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_config
from app.database.session import load_settings, run_db
from app.models import DownloadJob, ScanJob
from app.models.entities import utcnow
from app.services.storage import (
    archive_path,
    directory_size,
    invalidate_usage,
    scan_dir,
    storage_usage,
)

log = logging.getLogger(__name__)
_TMP_MAX_AGE = 6 * 3600
INTERVAL = 600


def cleanup(session: Session, *, force: bool = False) -> int:
    """Delete expired archives, stale temp files and excess cached originals.

    Scan records and previews are kept: a ZIP made later simply downloads the originals
    again. `force` empties the whole originals cache (the "Clean up now" button).
    Returns the number of bytes freed.
    """
    cfg = get_config()
    settings = load_settings(session)
    before = storage_usage(0)["total_bytes"]

    expired = session.scalars(
        select(DownloadJob).where(
            DownloadJob.file_available.is_(True),
            DownloadJob.expires_at < utcnow(),
            DownloadJob.status == "completed",
        )
    ).all()
    for job in expired:
        archive_path(job.id).unlink(missing_ok=True)
        job.file_available = False

    known = {str(i) for i in session.scalars(select(DownloadJob.id))}
    for path in cfg.archive_dir.glob("*.zip"):
        if path.stem not in known:
            path.unlink(missing_ok=True)
    for path in cfg.tmp_dir.iterdir():
        try:
            if time.time() - path.stat().st_mtime > _TMP_MAX_AGE:
                path.unlink(missing_ok=True)
        except FileNotFoundError:
            continue

    scans = session.execute(select(ScanJob.id, ScanJob.status).order_by(ScanJob.id)).all()
    running = {i for i, status in scans if status in ("pending", "running")}
    scan_ids = {str(i) for i, _ in scans}
    for path in cfg.cache_dir.iterdir():
        if path.name not in scan_ids:
            shutil.rmtree(path, ignore_errors=True)

    excess = directory_size(cfg.cache_dir) - settings.max_cache_mb * 1024 * 1024
    for scan_id, _status in scans:  # oldest first
        if not force and excess <= 0:
            break
        originals = scan_dir(scan_id) / "originals"
        if scan_id in running or not originals.exists():
            continue
        excess -= directory_size(originals)
        shutil.rmtree(originals, ignore_errors=True)
    invalidate_usage()
    return max(before - storage_usage(0)["total_bytes"], 0)


async def cleanup_loop() -> None:
    while True:
        try:
            enabled = await run_db(lambda s: load_settings(s).auto_cleanup)
            if enabled and (freed := await run_db(cleanup)):
                log.info("Cleanup freed %d bytes", freed)
        except Exception:
            log.exception("Cleanup failed")
        await asyncio.sleep(INTERVAL)
