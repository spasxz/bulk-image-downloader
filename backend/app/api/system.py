from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_config
from app.database.session import get_db, load_settings, run_db
from app.models import DownloadJob, ScanJob, Website
from app.schemas import DashboardOut, HealthOut, SettingsOut, SettingsUpdate, StorageOut
from app.services.storage import storage_usage
from app.workers.cleanup import cleanup

router = APIRouter(prefix="/api", tags=["system"])
Db = Annotated[Session, Depends(get_db)]


@router.get("/health", response_model=HealthOut)
def health(db: Db, request: Request):
    try:
        db.execute(text("SELECT 1"))
        database = True
    except SQLAlchemyError:
        database = False
    cfg, scans = get_config(), request.app.state.scans
    error = scans.browsers.error
    rendering = "disabled" if not cfg.rendering_enabled else "unavailable" if error else "ready"
    free = storage_usage()["disk_free_bytes"]
    healthy = database and rendering != "unavailable" and free > cfg.min_free_disk_bytes
    return {
        "status": "ok" if healthy else "degraded",
        "version": cfg.app_version,
        "database": database,
        "rendering": rendering,
        "rendering_error": error if rendering == "unavailable" else None,
        "disk_free_bytes": free,
        "active_scans": scans.active,
        "active_downloads": request.app.state.downloads.active,
    }


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(db: Db):
    scans, pages, images, unique = db.execute(
        select(
            func.count(ScanJob.id),
            *(
                func.coalesce(func.sum(c), 0)
                for c in (ScanJob.pages_discovered, ScanJob.images_found, ScanJob.unique_images)
            ),
        )
    ).one()
    today = datetime.now(UTC).date()
    first = today - timedelta(days=13)
    day = func.date(ScanJob.created_at)
    rows = {
        r[0]: r
        for r in db.execute(
            select(day, func.count(), func.sum(ScanJob.images_found))
            .where(ScanJob.created_at >= datetime(first.year, first.month, first.day, tzinfo=UTC))
            .group_by(day)
        )
    }
    activity = []
    for offset in range(14):
        date = (first + timedelta(days=offset)).isoformat()
        row = rows.get(date)
        activity.append(
            {"date": date, "scans": row[1] if row else 0, "images": row[2] if row else 0}
        )
    return {
        "websites": db.scalar(select(func.count(Website.id))),
        "scans": scans,
        "pages": pages,
        "images": images,
        "unique_images": unique,
        "downloads": db.scalar(select(func.count(DownloadJob.id))),
        "storage_bytes": storage_usage()["total_bytes"],
        "activity": activity,
        "recent_scans": db.scalars(select(ScanJob).order_by(ScanJob.id.desc()).limit(5)).all(),
        "recent_downloads": db.scalars(
            select(DownloadJob).order_by(DownloadJob.id.desc()).limit(5)
        ).all(),
    }


@router.get("/settings", response_model=SettingsOut)
def get_settings(db: Db):
    return load_settings(db)


@router.put("/settings", response_model=SettingsOut)
def put_settings(body: SettingsUpdate, db: Db):
    row = load_settings(db)
    for name, value in body.model_dump(exclude_none=True).items():
        setattr(row, name, value)
    db.commit()
    return row


@router.get("/storage", response_model=StorageOut)
def get_storage():
    return storage_usage()


@router.post("/storage/cleanup")
async def clean_storage() -> dict[str, int]:
    return {"freed_bytes": await run_db(lambda s: cleanup(s, force=True))}
