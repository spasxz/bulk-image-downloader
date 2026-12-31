from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.crawler.media import MIME
from app.database.session import get_db
from app.models import ImageAsset
from app.schemas import ImageBulk, ImageBulkCategory, ImageOut, ImageUpdate
from app.services.storage import delete_image_files, original_path, thumbnail_path
from app.workers.scan_manager import recount

router = APIRouter(prefix="/api/images", tags=["images"])
Db = Annotated[Session, Depends(get_db)]

# Files come from arbitrary websites. An SVG opened directly must not run scripts here.
_FILE_HEADERS = {
    "Cache-Control": "private, max-age=86400",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox",
    "X-Content-Type-Options": "nosniff",
}


def _get(db: Session, image_id: int) -> ImageAsset:
    image = db.get(ImageAsset, image_id)
    if image is None:
        raise HTTPException(404, "Image not found.")
    return image


@router.post("/bulk-category")
def bulk_category(body: ImageBulkCategory, db: Db) -> dict[str, int]:
    changed = 0
    for start in range(0, len(body.image_ids), 500):
        result = db.execute(
            update(ImageAsset)
            .where(ImageAsset.id.in_(body.image_ids[start : start + 500]))
            .values(category=body.category, category_locked=True)
        )
        changed += result.rowcount
    db.commit()
    return {"updated": changed}


@router.post("/bulk-delete")
def bulk_delete(body: ImageBulk, db: Db, request: Request) -> dict[str, int]:
    images: list[ImageAsset] = []
    for start in range(0, len(body.image_ids), 500):
        chunk = body.image_ids[start : start + 500]
        images += db.scalars(select(ImageAsset).where(ImageAsset.id.in_(chunk))).all()
    _delete(db, images, request)
    return {"deleted": len(images)}


@router.get("/{image_id}", response_model=ImageOut)
def get_image(image_id: int, db: Db):
    return _get(db, image_id)


@router.patch("/{image_id}", response_model=ImageOut)
def update_image(image_id: int, body: ImageUpdate, db: Db):
    image = _get(db, image_id)
    image.category, image.category_locked = body.category, True
    db.commit()
    return image


@router.delete("/{image_id}", status_code=204)
def delete_image(image_id: int, db: Db, request: Request) -> None:
    _delete(db, [_get(db, image_id)], request)


def _delete(db: Session, images: list[ImageAsset], request: Request) -> None:
    scan_ids = {i.scan_id for i in images}
    if any(request.app.state.scans.is_active(scan_id) for scan_id in scan_ids):
        raise HTTPException(409, "Wait for the scan to finish, or stop it first.")
    doomed = {i.id for i in images}
    for image in images:
        if image.is_duplicate:
            continue
        # Removing an original promotes its first surviving copy to take its place.
        heir = None
        for copy in db.scalars(
            select(ImageAsset).where(ImageAsset.duplicate_of_id == image.id).order_by(ImageAsset.id)
        ).all():
            if copy.id in doomed:
                continue
            if heir is None:
                heir = copy
                copy.is_duplicate, copy.duplicate_type, copy.duplicate_of_id = False, None, None
            else:
                copy.duplicate_of_id = heir.id
    db.flush()
    for image in images:
        db.delete(image)
    for scan_id in scan_ids:
        recount(db, scan_id)
    db.commit()
    delete_image_files(db, images)


@router.get("/{image_id}/thumbnail", response_class=Response)
def thumbnail(image_id: int, db: Db):
    image = _get(db, image_id)
    if image.sha256:
        path = thumbnail_path(image.scan_id, image.sha256)
        if image.has_thumbnail and path.is_file():
            return FileResponse(path, media_type="image/webp", headers=_FILE_HEADERS)
    return content(image_id, db)


@router.get("/{image_id}/content", response_class=Response)
def content(image_id: int, db: Db):
    """The original file as fetched during the scan, while it is still cached."""
    image = _get(db, image_id)
    if image.sha256 and image.format:
        path = original_path(image.scan_id, image.sha256, image.format)
        if path.is_file():
            return FileResponse(path, media_type=MIME[image.format], headers=_FILE_HEADERS)
    raise HTTPException(404, "This original is no longer cached.")
