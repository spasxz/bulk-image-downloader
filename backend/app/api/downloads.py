from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.scans import get_scan_or_404
from app.config import get_config
from app.database.session import get_db, load_settings, run_db
from app.models import DownloadItem, DownloadJob, ImageAsset
from app.schemas import DownloadCreate, DownloadDetail, DownloadOut, Page
from app.services.storage import archive_path, invalidate_usage, original_path
from app.utils.text import zip_name

router = APIRouter(prefix="/api/downloads", tags=["downloads"])
Db = Annotated[Session, Depends(get_db)]


def _get(db: Session, download_id: int) -> DownloadJob:
    job = db.get(DownloadJob, download_id)
    if job is None:
        raise HTTPException(404, "Download not found.")
    return job


def _choose_images(session: Session, body: DownloadCreate, include_duplicates: bool):
    where = [ImageAsset.scan_id == body.scan_id, ImageAsset.status != "failed"]
    if body.mode == "category":
        where.append(ImageAsset.category.in_(body.categories))
    elif body.mode == "format":
        where.append(ImageAsset.format.in_(body.formats))
    images = session.scalars(select(ImageAsset).where(*where).order_by(ImageAsset.id)).all()
    if body.mode == "selected":
        wanted = set(body.image_ids)
        images = [i for i in images if i.id in wanted]
    if include_duplicates:
        return images
    # Keep one per group *within this choice*: picking only a copy still yields the picture.
    parents = dict(
        session.execute(
            select(ImageAsset.id, ImageAsset.duplicate_of_id).where(
                ImageAsset.scan_id == body.scan_id, ImageAsset.duplicate_of_id.is_not(None)
            )
        ).all()
    )
    chosen: dict[int, ImageAsset] = {}
    for image in images:
        root = image.id
        while root in parents:
            root = parents[root]
        if root not in chosen or not image.is_duplicate:
            chosen[root] = image
    return list(chosen.values())


@router.post("", response_model=DownloadOut, status_code=201)
async def create_download(body: DownloadCreate, request: Request):
    data_dir = get_config().data_dir

    def work(session: Session) -> DownloadJob:
        scan = get_scan_or_404(session, body.scan_id)
        settings = load_settings(session)
        include = body.include_duplicates
        include = settings.include_duplicates if include is None else include
        organize = body.organize_by_category
        organize = settings.organize_by_category if organize is None else organize
        images = _choose_images(session, body, include)
        if not images:
            raise HTTPException(422, "No images match this choice.")
        job = DownloadJob(
            scan_id=scan.id,
            website_url=scan.url,
            total_images=len(images),
            filename=zip_name(body.filename or settings.zip_filename),
            options={
                "mode": body.mode,
                "categories": body.categories,
                "formats": body.formats,
                "include_duplicates": include,
                "organize_by_category": organize,
            },
        )
        session.add(job)
        session.flush()
        for i in images:
            cached = None
            if i.sha256 and i.format:
                cached = str(original_path(i.scan_id, i.sha256, i.format).relative_to(data_dir))
            session.add(
                DownloadItem(
                    download_id=job.id,
                    url=i.url,
                    source_page=i.source_page,
                    filename=i.filename,
                    category=i.category,
                    alt=i.alt,
                    format=i.format,
                    width=i.width,
                    height=i.height,
                    size_bytes=i.size_bytes,
                    sha256=i.sha256,
                    is_duplicate=i.is_duplicate,
                    cache_path=cached,
                )
            )
        return job

    job = await run_db(work)
    request.app.state.downloads.start(job.id)
    return job


@router.get("", response_model=Page[DownloadOut])
def list_downloads(
    db: Db,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: Literal["pending", "processing", "completed", "failed"] | None = None,
):
    where = [DownloadJob.status == status] if status else []
    total = db.scalar(select(func.count(DownloadJob.id)).where(*where)) or 0
    items = db.scalars(
        select(DownloadJob)
        .where(*where)
        .order_by(DownloadJob.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{download_id}", response_model=DownloadDetail)
def get_download(download_id: int, db: Db):
    job = _get(db, download_id)
    failed = db.scalars(
        select(DownloadItem)
        .where(DownloadItem.download_id == download_id, DownloadItem.status == "failed")
        .limit(200)
    ).all()
    return {**DownloadOut.model_validate(job).model_dump(), "failed_items": failed}


@router.api_route("/{download_id}/file", methods=["GET", "HEAD"], response_class=FileResponse)
def download_file(download_id: int, db: Db):
    """Streams from disk and supports Range, so interrupted downloads can resume."""
    job = _get(db, download_id)
    path = archive_path(download_id)
    if not job.file_available or not path.is_file():
        raise HTTPException(
            410 if job.status == "completed" else 409,
            "This archive has expired. Retry it to build a new one."
            if job.status == "completed"
            else "This archive is not ready yet.",
        )
    return FileResponse(
        path,
        media_type="application/zip",
        filename=job.filename,
        headers={"Cache-Control": "private, no-store"},
    )


@router.post("/{download_id}/retry", response_model=DownloadOut)
async def retry_download(download_id: int, request: Request):
    """Fetch failed images again; rebuild everything if the archive is gone."""
    manager = request.app.state.downloads
    if manager.is_active(download_id):
        raise HTTPException(409, "This download is already running.")

    def work(session: Session) -> DownloadJob:
        job = _get(session, download_id)
        if job.file_available and archive_path(job.id).is_file() and not job.failed_images:
            raise HTTPException(409, "There are no failed images to retry.")
        job.status, job.error = "pending", None
        return job

    job = await run_db(work)
    manager.start(download_id)
    return job


@router.delete("/{download_id}", status_code=204)
async def delete_download(download_id: int, request: Request) -> None:
    await run_db(lambda s: _get(s, download_id))
    await request.app.state.downloads.cancel(download_id)

    def work(session: Session) -> None:
        if job := session.get(DownloadJob, download_id):
            session.delete(job)
        archive_path(download_id).unlink(missing_ok=True)
        invalidate_usage()

    await run_db(work)
