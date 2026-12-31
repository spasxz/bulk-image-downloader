from __future__ import annotations

import time
from collections import deque

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_config


class RateLimitMiddleware:
    """Sliding one-minute window per client address, kept in memory (single process)."""

    def __init__(self, app: ASGIApp):
        self.app = app
        self._hits: dict[tuple[str, str], deque[float]] = {}
        self._swept = 0.0

    def _bucket(self, method: str, path: str) -> tuple[str, int] | None:
        cfg = get_config()
        if method == "POST" and path.rstrip("/") == "/api/scans":
            return "scans", cfg.rate_limit_scans_per_minute
        if method == "POST" and path.startswith("/api/downloads"):
            return "downloads", cfg.rate_limit_downloads_per_minute
        if path.startswith("/api/images/") and method == "GET" or path == "/api/health":
            return None  # galleries legitimately load hundreds of previews
        return "requests", cfg.rate_limit_requests_per_minute

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        bucket = self._bucket(scope["method"], scope["path"]) if scope["type"] == "http" else None
        if bucket is None:
            return await self.app(scope, receive, send)
        name, limit = bucket
        now = time.monotonic()
        if now - self._swept > 60:
            self._swept = now
            self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < 60}
        client = scope["client"][0] if scope.get("client") else "unknown"
        hits = self._hits.setdefault((name, client), deque())
        while hits and now - hits[0] >= 60:
            hits.popleft()
        if len(hits) >= limit:
            wait = int(60 - (now - hits[0])) + 1
            response = JSONResponse(
                {"detail": f"Too many requests. Try again in {wait} seconds."},
                429,
                {"Retry-After": str(wait)},
            )
            return await response(scope, receive, send)
        hits.append(now)
        return await self.app(scope, receive, send)
