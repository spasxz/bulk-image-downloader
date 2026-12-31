from __future__ import annotations

import asyncio

from protego import Protego

from app.config import get_config
from app.security.http_client import FetchError, SafeHttpClient, origin_of
from app.security.urls import UnsafeURLError

_ALLOW_ALL = ""
_DENY_ALL = "User-agent: *\nDisallow: /"


class RobotsCache:
    """robots.txt per origin, following RFC 9309 for missing and failing files."""

    def __init__(self, client: SafeHttpClient):
        self._client = client
        self._agent = get_config().robots_agent
        self._parsers: dict[str, asyncio.Task[Protego]] = {}

    async def _load(self, origin: str) -> Protego:
        text = _ALLOW_ALL
        for attempt in range(2):
            try:
                result = await self._client.get(f"{origin}/robots.txt", 512 * 1024, truncate=True)
            except FetchError as exc:
                if exc.retryable and attempt == 0:
                    continue
                # The host is unreachable; the real request will report that itself.
                break
            except UnsafeURLError:
                break
            if result.status < 300:
                text = result.body.decode("utf-8", errors="replace")
            elif result.status >= 500:
                text = _DENY_ALL
            break
        try:
            return Protego.parse(text)
        except Exception:
            return Protego.parse(_ALLOW_ALL)

    async def _get(self, url: str) -> Protego:
        origin = origin_of(url)
        task = self._parsers.get(origin)
        if task is None:
            task = self._parsers[origin] = asyncio.create_task(self._load(origin))
        return await asyncio.shield(task)

    async def allowed(self, url: str) -> bool:
        return (await self._get(url)).can_fetch(url, self._agent)

    async def crawl_delay(self, url: str) -> float:
        return float((await self._get(url)).crawl_delay(self._agent) or 0)

    async def sitemaps(self, url: str) -> list[str]:
        return list((await self._get(url)).sitemaps)

    async def close(self) -> None:
        for task in self._parsers.values():
            task.cancel()
        await asyncio.gather(*self._parsers.values(), return_exceptions=True)
