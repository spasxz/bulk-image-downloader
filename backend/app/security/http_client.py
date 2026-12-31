"""The only way this application talks to the outside world."""

from __future__ import annotations

import asyncio
import ssl
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import certifi
import httpcore
import httpx

from app.config import get_config
from app.security.urls import (
    UnsafeURLError,
    assert_public_target,
    resolve_public,
    validate_url,
)


class FetchError(Exception):
    def __init__(self, message: str, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


class PinnedBackend(httpcore.AsyncNetworkBackend):
    """Resolves, checks and connects in one step so DNS cannot change in between.

    httpcore still performs TLS with the original host name, so certificate
    verification and SNI are unaffected.
    """

    def __init__(self) -> None:
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        error: Exception | None = None
        for address in (await resolve_public(host, port))[:4]:
            try:
                return await self._inner.connect_tcp(
                    address, port, timeout, local_address, socket_options
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                error = exc
        raise error or httpcore.ConnectError("No address to connect to")

    async def connect_unix_socket(self, *args, **kwargs):
        raise UnsafeURLError("Unix sockets are not allowed.")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


@dataclass
class Fetched:
    url: str
    status: int
    headers: httpx.Headers
    body: bytes

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()


class SafeHttpClient:
    def __init__(self, timeout: float = 20, concurrency: int = 10):
        cfg = get_config()
        self.timeout = timeout
        self.total_timeout = max(60.0, timeout * 6)
        context = ssl.create_default_context()
        context.load_verify_locations(certifi.where())
        limits = httpx.Limits(
            max_connections=concurrency + 5, max_keepalive_connections=concurrency
        )
        transport = httpx.AsyncHTTPTransport(
            verify=context, limits=limits, proxy=cfg.outbound_proxy, trust_env=False
        )
        if not cfg.outbound_proxy:
            transport._pool = httpcore.AsyncConnectionPool(
                ssl_context=context,
                max_connections=limits.max_connections,
                max_keepalive_connections=limits.max_keepalive_connections,
                keepalive_expiry=limits.keepalive_expiry,
                network_backend=PinnedBackend(),
            )
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(timeout),
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": cfg.user_agent, "Accept-Language": "en;q=0.9,*;q=0.5"},
        )

    async def __aenter__(self) -> SafeHttpClient:
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.close()

    async def close(self) -> None:
        await self._client.aclose()

    @asynccontextmanager
    async def stream(
        self, url: str, headers: dict[str, str] | None = None
    ) -> AsyncIterator[tuple[httpx.Response, str]]:
        """Open a GET, following redirects by hand and re-validating every hop."""
        cfg = get_config()
        current = url
        try:
            async with asyncio.timeout(self.total_timeout):
                for _hop in range(cfg.max_redirects + 1):
                    current = validate_url(current)
                    if cfg.outbound_proxy:
                        await assert_public_target(current)
                    request = self._client.build_request("GET", current, headers=headers)
                    response = await self._client.send(request, stream=True)
                    try:
                        location = response.headers.get("location")
                        if response.status_code in (301, 302, 303, 307, 308) and location:
                            current = urljoin(current, location)
                            continue
                        yield response, current
                        return
                    finally:
                        await response.aclose()
                raise FetchError("Too many redirects")
        except TimeoutError as exc:
            raise FetchError("Timed out", retryable=True) from exc
        except httpx.TimeoutException as exc:
            raise FetchError("Timed out", retryable=True) from exc
        except httpx.InvalidURL as exc:
            raise FetchError("Invalid URL") from exc
        except httpx.HTTPError as exc:
            detail = str(exc) or type(exc).__name__
            raise FetchError(f"Connection failed: {detail[:200]}", retryable=True) from exc

    async def get(
        self,
        url: str,
        max_bytes: int,
        headers: dict[str, str] | None = None,
        truncate: bool = False,
    ) -> Fetched:
        async with self.stream(url, headers) as (response, final_url):
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > max_bytes:
                    if truncate:
                        del body[max_bytes:]
                        break
                    raise FetchError("Response is larger than the allowed size")
            return Fetched(final_url, response.status_code, response.headers, bytes(body))


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"
