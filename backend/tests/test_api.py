from __future__ import annotations

import csv
import io
import time
import zipfile

import pytest

from app.database.session import new_session, reset_engine
from app.models import ImageAsset, ScanJob
from tests.conftest import wait_for


def images(client, scan_id, **params) -> dict[str, dict]:
    data = client.get(f"/api/scans/{scan_id}/images", params={"limit": 200, **params}).json()
    return {i["url"].split("/", 3)[-1]: i for i in data["items"]}


def read_zip(client, download_id) -> tuple[zipfile.ZipFile, list[dict]]:
    response = client.get(f"/api/downloads/{download_id}/file")
    assert response.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert archive.testzip() is None
    text = archive.read("website-images/manifest.csv").decode("utf-8-sig")
    return archive, list(csv.DictReader(io.StringIO(text)))


def test_full_workflow(client, site, scan, download):
    result = scan(site.url)
    assert result["status"] == "completed" and result["progress"] == 100
    found = images(client, result["id"])
    # Every discovery route contributed
    for path in (
        "img/w1600.jpg",
        "img/lazy.jpg",
        "img/hero.jpg",
        "img/texture.png",
        "img/promo.jpg",
        "img/share.png",
        "img/hidden.jpg",
        "img/from-sitemap.jpg",
        "img/ld.jpg",
        "img/deeper.jpg",
        "img/full-1.jpg",
        "img/modern.avif",
    ):
        assert path in found, path
    # robots.txt, pixels, fakes, comments and failures stayed out
    for path in (
        "img/secret.jpg",
        "img/pixel.gif",
        "img/fake.jpg",
        "img/commented-out.jpg",
        "img/broken.jpg",
    ):
        assert path not in found, path
    assert "/private/secret" not in site.requests
    assert result["blocked_by_robots"] == 1
    assert set(images(client, result["id"], status="failed")) == {"img/broken.jpg", "img/flaky.jpg"}

    hero = found["img/hero.jpg"]
    assert (hero["width"], hero["height"], hero["format"]) == (1600, 600, "jpg")
    assert hero["category"] == "banner" and hero["size_bytes"] > 1000
    assert found["img/texture.png"]["category"] == "background"
    assert found["img/shoe-2.jpg"]["category"] == "product"
    assert found["img/logo.svg"]["category"] == "logo"
    assert found["img/story.webp"]["category"] == "blog"

    # URL repeats are merged, identical content is flagged
    assert "img/shoe-1.jpg?utm_source=mail" not in found
    copies = [i for p, i in found.items() if p.endswith("shoe-1.jpg")]
    assert sorted(i["is_duplicate"] for i in copies) == [False, True]
    assert (result["images_found"], result["duplicate_images"]) == (len(found), 1)
    assert result["unique_images"] == len(found) - 1

    job = download(result["id"])
    assert job["status"] == "completed" and job["total_images"] == len(found) - 1
    archive, manifest = read_zip(client, job["id"])
    members = set(archive.namelist())
    assert "website-images/Banners/hero.jpg" in members
    assert {"website-images/Gallery/photo.jpg", "website-images/Gallery/photo (2).jpg"} <= members
    assert len(members) == len(found)  # images + manifest
    assert {r["download_status"] for r in manifest} == {"downloaded"}
    assert (
        next(r for r in manifest if r["source_url"].endswith("story.webp"))["alt_text"] == "'=cmd()"
    )
    ranged = client.get(f"/api/downloads/{job['id']}/file", headers={"Range": "bytes=0-1"})
    assert ranged.status_code == 206 and ranged.content == b"PK"


def test_javascript_rendering(client, site, scan):
    # The heuristic, not a forced mode, must notice that this page needs a browser.
    client.get("/api/health")
    result = scan(f"{site.url}/app", render_mode="auto", max_depth=0)
    if any("rendering is unavailable" in note for note in result["notes"]):
        pytest.skip("Chromium is not installed")
    found = images(client, result["id"])
    assert set(found) == {"img/js-1.jpg", "img/js-2.jpg", "img/js-bg.jpg", "img/js-late.jpg"}
    page = client.get(f"/api/scans/{result['id']}/pages").json()["items"][0]
    assert page["rendered"] is True


def test_limits(client, site, scan):
    assert scan(site.url, max_pages=2)["pages_scanned"] == 2
    shallow = scan(site.url, max_depth=1)
    assert "img/deep.jpg" not in images(client, shallow["id"])


def test_perceptual_duplicates_keep_the_largest(client, site, scan):
    result = scan(f"{site.url}/products/", max_depth=0, perceptual_detection=True)
    found = images(client, result["id"])
    assert found["img/lake-small.jpg"]["duplicate_type"] == "similar"
    assert found["img/lake-small.jpg"]["duplicate_of_id"] == found["img/lake.jpg"]["id"]


def test_stop_keeps_results(client, site, scan):
    scan_id = client.post("/api/scans", json={"url": f"{site.url}/slow/1"}).json()["id"]
    while client.get(f"/api/scans/{scan_id}/progress").json()["pages_scanned"] < 3:
        time.sleep(0.05)
    started = time.monotonic()
    stopped = client.post(f"/api/scans/{scan_id}/stop").json()
    assert time.monotonic() - started < 3
    assert stopped["status"] == "stopped" and stopped["images_found"] > 0
    assert stopped["finished_at"]
    count = len(site.requests)
    time.sleep(0.6)
    assert len(site.requests) == count  # nothing kept running
    assert client.get(f"/api/scans/{scan_id}/images").json()["total"] == stopped["images_found"]


def test_scan_errors_are_explained(client, site, scan):
    assert "404" in scan(f"{site.url}/gone", max_depth=0)["error"]
    partial = scan(f"{site.url}/gone")  # the sitemap still leads somewhere
    assert partial["status"] == "completed" and "404" in partial["notes"][0]
    assert "robots.txt" in scan(f"{site.url}/private/secret")["error"]


def test_failed_images_and_retry(client, site, scan, download, config):
    result = scan(f"{site.url}/products/", max_depth=0)
    # Lose the cached originals, then make one of them fail: a ZIP must fetch again.
    client.post("/api/storage/cleanup")
    with new_session() as session, session.begin():
        failed = session.query(ImageAsset).filter(ImageAsset.url.endswith("flaky.jpg")).one()
        failed.status = "ok"
    job = download(result["id"], include_duplicates=True)
    assert job["status"] == "completed" and job["failed_images"] == 1
    assert "403" in job["failed_items"][0]["error"]
    _archive, manifest = read_zip(client, job["id"])
    row = next(r for r in manifest if r["source_url"].endswith("flaky.jpg"))
    assert row["download_status"] == "failed" and row["archive_path"] == ""

    site.flaky_fails = False
    site.requests.clear()
    assert client.post(f"/api/downloads/{job['id']}/retry").status_code == 200
    job = wait_for(client, f"/api/downloads/{job['id']}", ("pending", "processing"))
    assert job["failed_images"] == 0
    assert [r for r in site.requests if r.startswith("/img")] == ["/img/flaky.jpg"]
    archive, manifest = read_zip(client, job["id"])
    assert "website-images/Product/flaky.jpg" in archive.namelist()
    assert len(archive.namelist()) == job["total_images"] + 1
    assert client.post(f"/api/downloads/{job['id']}/retry").status_code == 409


def test_download_with_every_image_failing(client, site, scan, download):
    result = scan(f"{site.url}/products/", max_depth=0)
    client.post("/api/storage/cleanup")
    with new_session() as session, session.begin():
        for image in session.query(ImageAsset):
            image.url = f"{site.url}/nothing/{image.id}.jpg"
    job = download(result["id"])
    assert job["status"] == "failed" and "404" in job["error"]
    assert client.get(f"/api/downloads/{job['id']}/file").status_code == 409


def test_archive_size_limit(client, site, scan, download, monkeypatch):
    result = scan(site.url)
    with new_session() as session, session.begin():
        from app.database.session import load_settings

        load_settings(session).max_archive_mb = 0
    job = download(result["id"])
    assert job["status"] == "failed" and "size limit" in job["error"]


def test_download_choices(client, site, scan, download):
    result = scan(site.url)
    found = images(client, result["id"])
    job = download(result["id"], mode="category", categories=["product"], filename="../shoes")
    archive, _ = read_zip(client, job["id"])
    assert job["filename"] == "shoes.zip"
    assert all(
        n.startswith(("website-images/Product/", "website-images/manifest"))
        for n in archive.namelist()
    )
    job = download(result["id"], mode="format", formats=["svg"], organize_by_category=False)
    archive, _ = read_zip(client, job["id"])
    assert set(archive.namelist()) == {"website-images/logo.svg", "website-images/manifest.csv"}
    # Choosing only the copy of a duplicated picture still delivers that picture
    copy = next(i for i in found.values() if i["is_duplicate"])
    job = download(result["id"], mode="selected", image_ids=[copy["id"]])
    assert job["total_images"] == 1
    empty = client.post("/api/downloads", json={"scan_id": result["id"], "mode": "selected"})
    assert empty.status_code == 422


def test_gallery_queries_and_edits(client, site, scan):
    result = scan(site.url)
    sid = result["id"]
    url = f"/api/scans/{sid}/images"
    sizes = [
        i["size_bytes"]
        for i in client.get(url, params={"sort": "size", "order": "desc"}).json()["items"]
    ]
    assert sizes == sorted(sizes, reverse=True)
    assert set(images(client, sid, q="shoe-3")) == {"img/shoe-3.jpg"}
    assert {i["format"] for i in images(client, sid, format=["png", "svg"]).values()} == {
        "png",
        "svg",
    }
    first = client.get(url, params={"limit": 5}).json()
    second = client.get(url, params={"limit": 5, "offset": 5}).json()
    assert first["total"] == second["total"] == result["images_found"]
    assert not {i["id"] for i in first["items"]} & {i["id"] for i in second["items"]}
    assert len(client.get(f"/api/scans/{sid}/image-ids").json()) == result["images_found"]

    found = images(client, sid)
    lazy = found["img/lazy.jpg"]["id"]
    assert (
        client.patch(f"/api/images/{lazy}", json={"category": "gallery"}).json()["category"]
        == "gallery"
    )
    assert client.patch(f"/api/images/{lazy}", json={"category": "nope"}).status_code == 422
    svg = client.get(f"/api/images/{found['img/logo.svg']['id']}/content")
    assert "sandbox" in svg.headers["content-security-policy"]
    assert client.get(f"/api/images/{lazy}/thumbnail").headers["content-type"] == "image/webp"

    # Deleting an original promotes its copy, whose shared file must survive
    original = next(
        i for i in found.values() if i["url"].endswith("shoe-1.jpg") and not i["is_duplicate"]
    )
    copy = next(i for i in found.values() if i["is_duplicate"])
    assert client.delete(f"/api/images/{original['id']}").status_code == 204
    assert client.get(f"/api/images/{copy['id']}").json()["is_duplicate"] is False
    assert client.get(f"/api/images/{copy['id']}/content").status_code == 200
    after = client.get(f"/api/scans/{sid}").json()
    assert (after["images_found"], after["duplicate_images"]) == (len(found) - 1, 0)


def test_remove_duplicates(client, site, scan):
    result = scan(site.url)
    assert client.delete(f"/api/scans/{result['id']}/duplicates").json() == {"removed": 1}
    facets = client.get(f"/api/scans/{result['id']}/facets").json()
    assert facets["duplicates"] == 0 and facets["total"] == facets["unique"]


def test_history_delete(client, site, scan, download, config):
    result = scan(f"{site.url}/gallery", max_depth=0)
    job = download(result["id"])
    assert client.get("/api/history", params={"q": "gallery"}).json()["total"] == 1
    assert client.delete(f"/api/history/{result['id']}").status_code == 204
    assert client.get(f"/api/scans/{result['id']}").status_code == 404
    assert not (config.cache_dir / str(result["id"])).exists()
    assert client.get(f"/api/downloads/{job['id']}/file").status_code == 200
    assert client.delete(f"/api/downloads/{job['id']}").status_code == 204
    assert not list(config.archive_dir.iterdir()) and not list(config.tmp_dir.iterdir())


def test_settings(client):
    saved = client.put(
        "/api/settings", json={"max_pages": 42, "zip_filename": "a/b", "theme": "light"}
    )
    assert saved.json()["zip_filename"] == "b.zip"
    assert client.get("/api/settings").json()["max_pages"] == 42
    assert client.put("/api/settings", json={"max_pages": 0}).status_code == 422


def test_dashboard_and_health(client, site, scan, download):
    result = scan(site.url)
    download(result["id"])
    data = client.get("/api/dashboard").json()
    assert (data["websites"], data["downloads"]) == (1, 1)
    assert data["images"] == result["images_found"] == data["activity"][-1]["images"]
    assert data["storage_bytes"] > 0
    assert client.get("/api/health").json()["database"] is True


def test_data_survives_restart(client, site, scan, config):
    from fastapi.testclient import TestClient

    from app.main import create_app

    result = scan(f"{site.url}/gallery", max_depth=0)
    with new_session() as session, session.begin():
        session.add(ScanJob(website_id=1, url="http://x.example/", status="running"))
    reset_engine()
    with TestClient(create_app()) as fresh:
        assert (
            fresh.get(f"/api/scans/{result['id']}").json()["images_found"] == result["images_found"]
        )
        orphan = fresh.get("/api/scans").json()["items"][0]
        assert orphan["status"] == "stopped" and "restart" in orphan["error"]
