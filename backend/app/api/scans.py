from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.crawler.engine import ScanOptions
from app.database.session import get_db, load_settings, run_db
from app.models import DiscoveredPage, ImageAsset, ScanJob, Website
from app.models.entities import utcnow
from app.schemas import (
    ImageFacets,
    ImageOut,
    Page,
    PageOut,
    ScanCreate,
    ScanOut,
    ScanProgress,
)
from app.security.urls import UnsafeURLError, assert_public_target, normalize_input_url
from app.services.storage import delete_image_files, delete_scan_files
from app.workers.scan_manager import recount

router = APIRouter(prefix="/api", tags=["scans"])
Db = Annotated[Session, Depends(get_db)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def get_scan_or_404(db: Session, scan_id: int) -> ScanJob:
    scan = db.get(ScanJob, scan_id)
    if scan is None:
        raise HTTPException(404, "Scan not found.")
    return scan


@router.post("/scans", response_model=ScanOut, status_code=201)
async def create_scan(body: ScanCreate, request: Request):
    try:
        url = normalize_input_url(body.url)
        await assert_public_target(url)
    except UnsafeURLError as exc:
        raise HTTPException(422, str(exc)) from exc

    def work(session: Session) -> tuple[ScanJob, ScanOptions]:
        settings = load_settings(session)
        overrides = body.model_dump(exclude={"url"}, exclude_none=True)
        options = ScanOptions(
            **{
                name: overrides.get(name, getattr(settings, name))
                for name in ScanOptions.__dataclass_fields__
            }
        )
        parts = urlsplit(url)
        host = parts.netloc.removeprefix("www.")
        site = session.scalar(select(Website).where(Website.host == host))
        if site is None:
            site = Website(host=host, url=f"{parts.scheme}://{parts.netloc}/")
            session.add(site)
        site.last_scanned_at = utcnow()
        scan = ScanJob(website=site, url=url, options=vars(options).copy(), notes=[])
        session.add(scan)
        session.flush()
        return scan, options

    scan, options = await run_db(work)
    request.app.state.scans.start(scan.id, url, options)
    return scan


@router.get("/scans", response_model=Page[ScanOut])
@router.get("/history", response_model=Page[ScanOut])
def list_scans(
    db: Db,
    limit: Limit = 20,
    offset: Offset = 0,
    q: str = "",
    status: Literal["pending", "running", "completed", "stopped", "failed"] | None = None,
):
    where = []
    if q.strip():
        where.append(ScanJob.url.icontains(q.strip(), autoescape=True))
    if status:
        where.append(ScanJob.status == status)
    total = db.scalar(select(func.count(ScanJob.id)).where(*where)) or 0
    items = db.scalars(
        select(ScanJob).where(*where).order_by(ScanJob.id.desc()).limit(limit).offset(offset)
    ).all()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/scans/{scan_id}", response_model=ScanOut)
def get_scan(scan_id: int, db: Db):
    return get_scan_or_404(db, scan_id)


@router.get("/scans/{scan_id}/progress", response_model=ScanProgress)
def get_progress(scan_id: int, db: Db, request: Request):
    live = request.app.state.scans.live_progress(scan_id)
    scan = get_scan_or_404(db, scan_id)
    if live and scan.status in ("pending", "running"):
        return {"id": scan.id, "status": scan.status, "error": None, **vars(live)}
    return {
        "id": scan.id,
        "status": scan.status,
        "error": scan.error,
        "notes": scan.notes,
        "phase": "queued" if scan.status == "pending" else scan.status,
        "current_url": None,
        "pages_discovered": scan.pages_discovered,
        "pages_scanned": scan.pages_scanned,
        "images_queued": scan.images_found,
        "images_processed": scan.images_found,
        "images_found": scan.images_found,
        "unique_images": scan.unique_images,
        "duplicate_images": scan.duplicate_images,
        "failed_requests": scan.failed_requests,
        "skipped_images": scan.skipped_images,
        "blocked_by_robots": scan.blocked_by_robots,
        "percent": scan.progress,
    }


@router.post("/scans/{scan_id}/stop", response_model=ScanOut)
async def stop_scan(scan_id: int, request: Request):
    """Returns once the scan has stopped and everything found so far is saved."""
    await run_db(lambda s: get_scan_or_404(s, scan_id))
    await request.app.state.scans.stop_and_wait(scan_id)
    return await run_db(lambda s: get_scan_or_404(s, scan_id))


@router.delete("/history/{scan_id}", status_code=204)
async def delete_scan(scan_id: int, request: Request) -> None:
    """Deletes the scan with its images. Finished ZIP archives stay in Downloads."""
    await run_db(lambda s: get_scan_or_404(s, scan_id))
    await request.app.state.scans.stop_and_wait(scan_id)

    def work(session: Session) -> None:
        if scan := session.get(ScanJob, scan_id):
            site = scan.website
            session.delete(scan)
            session.flush()
            left = select(func.count(ScanJob.id)).where(ScanJob.website_id == site.id)
            if not session.scalar(left):
                session.delete(site)
        delete_scan_files(scan_id)

    await run_db(work)


@router.get("/scans/{scan_id}/pages", response_model=Page[PageOut])
def list_pages(scan_id: int, db: Db, limit: Limit = 50, offset: Offset = 0):
    get_scan_or_404(db, scan_id)
    where = DiscoveredPage.scan_id == scan_id
    total = db.scalar(select(func.count(DiscoveredPage.id)).where(where)) or 0
    items = db.scalars(
        select(DiscoveredPage).where(where).order_by(DiscoveredPage.id).limit(limit).offset(offset)
    ).all()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


# ---- images of a scan -----------------------------------------------------------------


def image_filters(
    scan_id: int,
    q: str = "",
    format: Annotated[list[str] | None, Query()] = None,
    category: Annotated[list[str] | None, Query()] = None,
    duplicates: Literal["show", "hide", "only"] = "show",
    status: Literal["available", "failed", "all"] = "available",
) -> list:
    where = [ImageAsset.scan_id == scan_id]
    if q.strip():
        term = q.strip()
        where.append(
            ImageAsset.filename.icontains(term, autoescape=True)
            | ImageAsset.alt.icontains(term, autoescape=True)
            | ImageAsset.source_page.icontains(term, autoescape=True)
        )
    if format:
        where.append(ImageAsset.format.in_(format))
    if category:
        where.append(ImageAsset.category.in_(category))
    if duplicates != "show":
        where.append(ImageAsset.is_duplicate.is_(duplicates == "only"))
    if status == "failed":
        where.append(ImageAsset.status == "failed")
    elif status == "available":
        where.append(ImageAsset.status != "failed")
    return where


Filters = Annotated[list, Depends(image_filters)]
_SORTS = {
    "found": ImageAsset.id,
    "size": ImageAsset.size_bytes,
    "dimensions": ImageAsset.pixels,
    "name": func.lower(ImageAsset.filename),
}


@router.get("/scans/{scan_id}/images", response_model=Page[ImageOut])
def list_images(
    scan_id: int,
    db: Db,
    where: Filters,
    limit: Limit = 60,
    offset: Offset = 0,
    sort: Literal["found", "size", "dimensions", "name"] = "found",
    order: Literal["asc", "desc"] = "asc",
):
    get_scan_or_404(db, scan_id)
    column = _SORTS[sort]
    total = db.scalar(select(func.count(ImageAsset.id)).where(*where)) or 0
    items = db.scalars(
        select(ImageAsset)
        .where(*where)
        .order_by(column.desc() if order == "desc" else column.asc(), ImageAsset.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/scans/{scan_id}/image-ids", response_model=list[int])
def list_image_ids(scan_id: int, db: Db, where: Filters):
    """Every id matching the filters, so "Select all" covers pages not loaded yet."""
    get_scan_or_404(db, scan_id)
    return db.scalars(select(ImageAsset.id).where(*where).order_by(ImageAsset.id)).all()


@router.get("/scans/{scan_id}/facets", response_model=ImageFacets)
def image_facets(scan_id: int, db: Db):
    get_scan_or_404(db, scan_id)
    available = (ImageAsset.scan_id == scan_id, ImageAsset.status != "failed")

    def counts(column) -> dict[str, int]:
        rows = db.execute(select(column, func.count()).where(*available).group_by(column))
        return {name: count for name, count in rows if name}

    total, duplicates, size = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(ImageAsset.is_duplicate), 0),
            func.coalesce(func.sum(ImageAsset.size_bytes), 0),
        ).where(*available)
    ).one()
    failed = db.scalar(
        select(func.count()).where(ImageAsset.scan_id == scan_id, ImageAsset.status == "failed")
    )
    return {
        "total": total,
        "unique": total - duplicates,
        "duplicates": duplicates,
        "failed": failed,
        "total_bytes": size,
        "formats": counts(ImageAsset.format),
        "categories": counts(ImageAsset.category),
    }


@router.delete("/scans/{scan_id}/duplicates")
def remove_duplicates(scan_id: int, db: Db, request: Request) -> dict[str, int]:
    get_scan_or_404(db, scan_id)
    if request.app.state.scans.is_active(scan_id):
        raise HTTPException(409, "Wait for the scan to finish, or stop it first.")
    images = db.scalars(
        select(ImageAsset).where(ImageAsset.scan_id == scan_id, ImageAsset.is_duplicate.is_(True))
    ).all()
    for image in images:
        db.delete(image)
    recount(db, scan_id)
    db.commit()
    delete_image_files(db, images)
    return {"removed": len(images)}
