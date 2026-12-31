"""FastAPI application.

Run with exactly one worker process: background jobs and live progress live in memory.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import downloads, images, scans, system
from app.config import get_config
from app.database.session import init_db
from app.security.rate_limit import RateLimitMiddleware
from app.workers.cleanup import cleanup_loop
from app.workers.download_manager import DownloadManager
from app.workers.scan_manager import ScanManager


class WebFiles(StaticFiles):
    """The exported frontend: hashed assets are cached for good, pages never go stale."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        hashed = path.startswith("_next/static/")
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if hashed else "no-cache"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(
        level=get_config().log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    await asyncio.to_thread(init_db)
    app.state.scans = ScanManager()
    app.state.downloads = DownloadManager()
    await app.state.scans.recover()
    await app.state.downloads.recover()
    background = [
        asyncio.create_task(cleanup_loop()),
        # Start Chromium early so /api/health reports whether rendering really works.
        asyncio.create_task(app.state.scans.browsers.browser()),
    ]
    yield
    for task in background:
        task.cancel()
    await asyncio.gather(*background, return_exceptions=True)
    await app.state.downloads.close()
    await app.state.scans.close()


def create_app() -> FastAPI:
    cfg = get_config()
    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.add_middleware(RateLimitMiddleware)
    origins = [o.strip() for o in cfg.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"]
        )
    for module in (scans, images, downloads, system):
        app.include_router(module.router)
    if cfg.web_dir.is_dir():
        app.mount("/", WebFiles(directory=cfg.web_dir, html=True))
    return app


app = create_app()
