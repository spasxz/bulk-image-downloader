from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.config import get_config
from app.database.session import reset_engine
from tests.site import Site


@pytest.fixture
def site():
    server = Site().start()
    yield server
    server.close()


@pytest.fixture
def config(tmp_path, site, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SSRF_ALLOWLIST", site.host)
    monkeypatch.setenv("MAX_CONCURRENT_SCANS", "2")
    for name in ("OUTBOUND_PROXY", "DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    get_config.cache_clear()
    reset_engine()
    cfg = get_config()
    cfg.ensure_dirs()
    yield cfg
    reset_engine()
    get_config.cache_clear()


@pytest.fixture
def client(config):
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        test_client.put("/api/settings", json={"crawl_delay": 0, "render_mode": "never"})
        yield test_client


def wait_for(client: TestClient, path: str, busy: tuple[str, ...], timeout: float = 60) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = client.get(path).json()
        if data["status"] not in busy:
            return data
        time.sleep(0.05)
    raise AssertionError(f"{path} did not finish: {data}")


@pytest.fixture
def scan(client):
    def run(url: str, **options) -> dict:
        response = client.post("/api/scans", json={"url": url, **options})
        assert response.status_code == 201, response.text
        return wait_for(client, f"/api/scans/{response.json()['id']}", ("pending", "running"))

    return run


@pytest.fixture
def download(client):
    def run(scan_id: int, **options) -> dict:
        response = client.post("/api/downloads", json={"scan_id": scan_id, **options})
        assert response.status_code == 201, response.text
        return wait_for(
            client, f"/api/downloads/{response.json()['id']}", ("pending", "processing")
        )

    return run
