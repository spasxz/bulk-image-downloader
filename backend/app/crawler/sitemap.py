from __future__ import annotations

import io
import zlib
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from defusedxml import ElementTree

from app.security.http_client import Fetched
from app.security.urls import join_url

MAX_SITEMAP_BYTES = 50 * 1024 * 1024
MAX_SITEMAP_FILES = 50


@dataclass
class SitemapResult:
    pages: list[str] = field(default_factory=list)
    # (image URL, page it belongs to)
    images: list[tuple[str, str]] = field(default_factory=list)
    files_read: int = 0


def _local(tag: object) -> str:
    return str(tag).rsplit("}", 1)[-1].lower()


def _gunzip(data: bytes) -> bytes:
    """Bounded decompression so a tiny .gz cannot expand without limit."""
    return zlib.decompressobj(zlib.MAX_WBITS | 16).decompress(data, MAX_SITEMAP_BYTES)


def parse_sitemap(data: bytes, base_url: str) -> tuple[list[str], SitemapResult]:
    """Return (nested sitemap URLs, pages and images)."""
    result = SitemapResult()
    nested: list[str] = []
    if data[:2] == b"\x1f\x8b":
        try:
            data = _gunzip(data)
        except zlib.error:
            return nested, result
    if b"<" not in data[:200]:  # plain-text sitemap: one URL per line
        for line in data.decode("utf-8", errors="replace").splitlines():
            if line.strip().startswith("http") and (url := join_url(base_url, line)):
                result.pages.append(url)
        return nested, result
    try:
        for _event, node in ElementTree.iterparse(io.BytesIO(data.lstrip()), events=("end",)):
            kind = _local(node.tag)
            if kind not in ("sitemap", "url"):
                continue
            page: str | None = None
            images: list[str] = []
            for child in node.iter():
                if _local(child.tag) != "loc" or not child.text:
                    continue
                url = join_url(base_url, child.text)
                if not url:
                    continue
                if "image" in str(child.tag).lower():
                    images.append(url)
                elif page is None:
                    page = url
            if kind == "sitemap" and page:
                nested.append(page)
            elif page:
                result.pages.append(page)
                result.images.extend((image, page) for image in images)
            node.clear()
    except Exception:  # malformed XML: keep what was readable
        pass
    return nested, result


async def discover_sitemaps(
    start_url: str,
    declared: list[str],
    fetch: Callable[[str, int], Awaitable[Fetched | None]],
    max_pages: int,
) -> SitemapResult:
    candidates = [u for u in (join_url(start_url, s) for s in declared) if u]
    guesses = ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")
    if not candidates:
        candidates = [u for u in (join_url(start_url, g) for g in guesses) if u]
    queue, seen, total = deque(candidates), set(candidates), SitemapResult()
    guessed = not declared
    while queue and len(seen) <= MAX_SITEMAP_FILES * 4 and total.files_read < MAX_SITEMAP_FILES:
        if len(total.pages) >= max_pages:
            break
        url = queue.popleft()
        response = await fetch(url, MAX_SITEMAP_BYTES)
        if response is None or response.status != 200:
            continue
        nested, found = parse_sitemap(response.body, response.url)
        if not nested and not found.pages:
            continue
        total.files_read += 1
        total.pages.extend(found.pages)
        total.images.extend(found.images)
        if guessed and url in candidates:
            queue.clear()  # one conventional location worked; skip the other guesses
        for item in nested:
            if item not in seen:
                seen.add(item)
                queue.append(item)
    total.pages = total.pages[:max_pages]
    return total
