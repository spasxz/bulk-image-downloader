"""Headless Chromium for JavaScript-rendered pages.

Chromium never opens a network connection itself. Every request is intercepted and
served through SafeHttpClient, so the SSRF rules, size limits and robots.txt apply to
scripts exactly as they do to the crawler. Launch flags point any traffic that might
escape interception at a dead proxy.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app.config import get_config
from app.security.http_client import Fetched

try:
    from playwright.async_api import Browser, Error, Playwright, Route, async_playwright
except ImportError:  # optional on phones; scans then read static HTML only
    async_playwright = None
    Error = RuntimeError

log = logging.getLogger(__name__)

_ARGS = [
    "--proxy-bypass-list=<-loopback>",
    "--host-resolver-rules=MAP * ~NOTFOUND",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--disable-background-networking",
    "--disable-dev-shm-usage",
]
_PIXEL = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b"
)
_TRACKERS = re.compile(
    r"//(?:[\w-]+\.)*(?:google-analytics|googletagmanager|doubleclick|googlesyndication|hotjar"
    r"|clarity|segment|mixpanel|connect\.facebook)\.\w+",
    re.I,
)
_SCROLL = """async () => {
  for (let i = 0; i < 25; i++) {
    window.scrollBy(0, window.innerHeight);
    await new Promise(r => setTimeout(r, 120));
    if (window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2) break;
  }
}"""
_COLLECT = """() => {
  const images = [], backgrounds = [];
  const context = el => {
    const words = [];
    for (let n = el, i = 0; n && n.nodeType === 1 && i < 6; n = n.parentElement, i++)
      words.push(n.localName, n.getAttribute('class') || '', n.id || '');
    return words.join(' ').slice(0, 600);
  };
  const walk = root => {
    for (const el of root.querySelectorAll('*')) {
      if (el.shadowRoot) walk(el.shadowRoot);
      if (root !== document && el.localName === 'img' && el.src)
        images.push([el.src, el.alt || '', context(el)]);
      for (const pseudo of [null, '::before', '::after']) {
        const bg = getComputedStyle(el, pseudo).backgroundImage;
        if (bg && bg.includes('url(')) backgrounds.push([bg, context(el)]);
      }
    }
  };
  walk(document);
  return {images, backgrounds};
}"""

Fetcher = Callable[[str], Awaitable[Fetched | None]]


@dataclass
class Rendered:
    url: str
    html: str
    requested_images: list[str] = field(default_factory=list)
    images: list[tuple[str, str, str]] = field(default_factory=list)
    backgrounds: list[tuple[str, str]] = field(default_factory=list)


class BrowserPool:
    """One shared browser, started on first use."""

    def __init__(self) -> None:
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._lock = asyncio.Lock()
        self._slots = asyncio.Semaphore(get_config().max_concurrent_renders)
        self.error: str | None = None

    async def browser(self) -> Browser | None:
        cfg = get_config()
        if not cfg.rendering_enabled:
            self.error = "Rendering is disabled by configuration."
            return None
        if async_playwright is None:
            self.error = "Playwright is not installed."
            return None
        async with self._lock:
            if self._browser and self._browser.is_connected():
                return self._browser
            try:
                if self._playwright is None:
                    self._playwright = await async_playwright().start()
                # Prefer Chromium's own sandbox; containers often cannot provide it.
                for sandbox in (True, False):
                    try:
                        self._browser = await self._playwright.chromium.launch(
                            executable_path=cfg.chromium_executable,
                            chromium_sandbox=sandbox,
                            args=_ARGS,
                            proxy={"server": "http://127.0.0.1:9"},
                        )
                        break
                    except Error:
                        if not sandbox:
                            raise
                        log.warning("Chromium sandbox unavailable; relying on container isolation")
                self.error = None
            except Exception as exc:
                self._browser = None
                self.error = str(exc).strip().splitlines()[0][:300]
                log.warning("Chromium could not start: %s", self.error)
            return self._browser

    async def close(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._browser = self._playwright = None

    async def render(self, document: Fetched, fetch: Fetcher, timeout: float) -> Rendered | None:
        browser = await self.browser()
        if browser is None:
            return None
        async with self._slots:
            context = await browser.new_context(
                user_agent=get_config().user_agent,
                viewport={"width": 1366, "height": 900},
                service_workers="block",
                accept_downloads=False,
            )
            try:
                return await asyncio.wait_for(
                    self._render(context, document, fetch, timeout), timeout * 2 + 20
                )
            except (Error, TimeoutError) as exc:
                log.info("Rendering %s failed: %s", document.url, str(exc)[:200])
                return None
            finally:
                await asyncio.shield(context.close())

    async def _render(self, context, document: Fetched, fetch: Fetcher, timeout: float) -> Rendered:
        requested: list[str] = []
        served_document = False
        page = await context.new_page()

        async def handle(route: Route) -> None:
            nonlocal served_document
            request = route.request
            kind = request.resource_type
            try:
                if kind == "image":
                    requested.append(request.url)
                    await route.fulfill(status=200, content_type="image/gif", body=_PIXEL)
                    return
                if (
                    request.method != "GET"
                    or kind not in ("document", "script", "stylesheet", "xhr", "fetch")
                    or (kind == "document" and request.frame != page.main_frame)
                    or _TRACKERS.search(request.url)
                ):
                    await route.abort()
                    return
                if kind == "document" and not served_document:
                    served_document = True
                    response: Fetched | None = document
                else:
                    response = await fetch(request.url)
                if response is None:
                    await route.abort()
                    return
                headers = {
                    k: v
                    for k, v in response.headers.items()
                    if k.lower() == "content-type" or k.lower().startswith("access-control-")
                }
                await route.fulfill(status=response.status, headers=headers, body=response.body)
            except Error:
                pass  # the page was closed while this request was in flight

        await context.route("**/*", handle)
        await context.route_web_socket("**/*", lambda ws: ws.close())
        page.on("dialog", lambda d: asyncio.ensure_future(d.dismiss()))
        limit = timeout * 1000
        await page.goto(document.url, wait_until="domcontentloaded", timeout=limit)
        for step in (
            lambda: page.wait_for_load_state("networkidle", timeout=min(limit, 8000)),
            lambda: page.evaluate(_SCROLL),
            lambda: page.wait_for_load_state("networkidle", timeout=min(limit, 4000)),
        ):
            try:
                await step()
            except Error:
                pass  # chatty pages never go idle; use what is there
        collected = await page.evaluate(_COLLECT)
        return Rendered(
            url=page.url,
            html=await page.content(),
            requested_images=requested,
            images=[tuple(i) for i in collected["images"]],
            backgrounds=[tuple(b) for b in collected["backgrounds"]],
        )
