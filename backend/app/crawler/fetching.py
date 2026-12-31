"""Polite fetching shared by scans and archive downloads."""

from __future__ import annotations

import asyncio
import hashlib
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit

from app.security.http_client import FetchError, SafeHttpClient
from app.services.storage import new_temp_file

T = TypeVar("T")


class HostThrottle:
    """Minimum spacing between requests to one host, plus server-requested pauses."""

    def __init__(self, delay: float):
        self._delay = delay
        self._next: dict[str, float] = {}

    async def wait(self, url: str, delay: float | None = None) -> None:
        host = urlsplit(url).netloc
        spacing = max(self._delay, delay or 0)
        now = time.monotonic()
        slot = max(now, self._next.get(host, 0))
        self._next[host] = slot + spacing
        if slot > now:
            await asyncio.sleep(slot - now)

    def pause(self, url: str, seconds: float) -> None:
        host = urlsplit(url).netloc
        self._next[host] = max(self._next.get(host, 0), time.monotonic() + seconds)


def retry_after(value: str | None, default: float) -> float:
    if not value:
        return default
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError):
            return default
    return min(max(seconds, 0.5), 60)


def raise_for_status(status: int, headers) -> None:
    if status < 300:
        return
    if status in (429, 503):
        error = FetchError(f"The server is limiting requests (HTTP {status})", status, True)
        error.retry_after = retry_after(headers.get("retry-after"), 3)  # type: ignore[attr-defined]
        raise error
    messages = {
        401: "Login required",
        403: "Access denied by the website",
        404: "Not found",
        410: "Not found",
    }
    text = messages.get(status, "The server returned an error" if status >= 500 else "Failed")
    raise FetchError(f"{text} (HTTP {status})", status, retryable=status >= 500)


async def with_retries(
    url: str,
    throttle: HostThrottle,
    operation: Callable[[], Awaitable[T]],
    attempts: int = 3,
    delay: float | None = None,
) -> T:
    for attempt in range(1, attempts + 1):
        await throttle.wait(url, delay)
        try:
            return await operation()
        except FetchError as exc:
            if not exc.retryable or attempt == attempts:
                raise
            pause = getattr(exc, "retry_after", None)
            if pause:
                throttle.pause(url, pause)
            else:
                await asyncio.sleep(0.5 * 2**attempt * random.uniform(0.7, 1.3))
    raise AssertionError("unreachable")


@dataclass
class DownloadedFile:
    path: Path
    size: int
    sha256: str
    content_type: str


async def download_to_file(
    client: SafeHttpClient, url: str, referer: str, max_bytes: int
) -> DownloadedFile:
    """Stream one image to a temp file, hashing on the way. Caller owns the file."""
    path = await asyncio.to_thread(new_temp_file, "img")
    headers = {
        "Accept": "image/avif,image/webp,image/svg+xml,image/*,*/*;q=0.5",
        "Referer": referer,
    }
    try:
        async with client.stream(url, headers) as (response, _final):
            raise_for_status(response.status_code, response.headers)
            digest, size = hashlib.sha256(), 0
            with path.open("wb") as handle:
                async for chunk in response.aiter_bytes(64 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        raise FetchError(
                            f"Image is larger than the {max_bytes // 1024 // 1024} MB limit"
                        )
                    digest.update(chunk)
                    handle.write(chunk)
            content_type = response.headers.get("content-type", "").split(";")[0].lower()
            return DownloadedFile(path, size, digest.hexdigest(), content_type)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
