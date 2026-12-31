from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_config
from app.models import ImageAsset


def scan_dir(scan_id: int) -> Path:
    return get_config().cache_dir / str(int(scan_id))


def original_path(scan_id: int, sha256: str, fmt: str) -> Path:
    return scan_dir(scan_id) / "originals" / sha256[:2] / f"{sha256}.{fmt}"


def thumbnail_path(scan_id: int, sha256: str) -> Path:
    return scan_dir(scan_id) / "thumbs" / sha256[:2] / f"{sha256}.webp"


def archive_path(download_id: int) -> Path:
    return get_config().archive_dir / f"{int(download_id)}.zip"


def new_temp_file(prefix: str) -> Path:
    """Unpredictable name, owner-only permissions."""
    handle, name = tempfile.mkstemp(prefix=f"{prefix}-", dir=get_config().tmp_dir)
    os.close(handle)
    return Path(name)


def directory_size(path: Path) -> int:
    total = 0
    stack = [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except FileNotFoundError:
                        continue
        except FileNotFoundError:
            continue
    return total


_usage: tuple[float, dict[str, int]] | None = None


def storage_usage(max_age: float = 15) -> dict[str, int]:
    global _usage
    if _usage and time.monotonic() - _usage[0] < max_age:
        return _usage[1]
    cfg = get_config()
    cache, archives, tmp = (
        directory_size(p) for p in (cfg.cache_dir, cfg.archive_dir, cfg.tmp_dir)
    )
    result = {
        "cache_bytes": cache,
        "archive_bytes": archives,
        "tmp_bytes": tmp,
        "total_bytes": cache + archives + tmp,
        "disk_free_bytes": shutil.disk_usage(cfg.data_dir).free,
    }
    _usage = (time.monotonic(), result)
    return result


def invalidate_usage() -> None:
    global _usage
    _usage = None


def delete_scan_files(scan_id: int) -> None:
    shutil.rmtree(scan_dir(scan_id), ignore_errors=True)
    invalidate_usage()


def delete_image_files(session: Session, images: list[ImageAsset]) -> None:
    """Remove files no remaining image in the scan refers to. Call after the DB delete."""
    for scan_id, sha, fmt in {(i.scan_id, i.sha256, i.format) for i in images if i.sha256}:
        in_use = session.scalar(
            select(ImageAsset.id)
            .where(ImageAsset.scan_id == scan_id, ImageAsset.sha256 == sha)
            .limit(1)
        )
        if in_use is None:
            original_path(scan_id, sha, fmt or "bin").unlink(missing_ok=True)
            thumbnail_path(scan_id, sha).unlink(missing_ok=True)
    invalidate_usage()
