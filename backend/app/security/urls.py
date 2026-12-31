"""URL and address validation: the SSRF boundary.

Two layers:
1. `validate_url` rejects bad schemes, credentials, ports and local names up front.
2. `resolve_public` runs inside the socket layer for every connection, including every
   redirect hop, and the socket is opened to the exact address that was checked. This
   closes the DNS-rebinding gap between "validate" and "connect".
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

import idna

from app.config import get_config


class UnsafeURLError(ValueError):
    """The URL is malformed or points somewhere we refuse to connect."""


_LOCAL_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".intranet",
    ".lan",
    ".home",
    ".corp",
    ".home.arpa",
)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def is_public_ip(value: str) -> bool:
    ip = ipaddress.ip_address(value.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is None and ip in _NAT64:
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if embedded is not None:
            return is_public_ip(str(embedded))
        if ip.teredo:
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def _is_allowlisted(host: str, port: int) -> bool:
    return f"{host}:{port}" in get_config().allowlist


def validate_url(url: str) -> str:
    """Return a normalised absolute http(s) URL or raise UnsafeURLError."""
    url = url.strip()
    if not url or len(url) > 4096:
        raise UnsafeURLError("Enter a website URL.")
    if re.search(r"[\x00-\x20\x7f\\]", url):
        url = re.sub(r"[\t\r\n]", "", url).replace(" ", "%20")
        if re.search(r"[\x00-\x20\x7f\\]", url):
            raise UnsafeURLError("The URL contains invalid characters.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise UnsafeURLError("The URL is not valid.") from exc
    if parts.scheme.lower() not in ("http", "https"):
        raise UnsafeURLError("Only http:// and https:// URLs are supported.")
    if parts.username is not None or parts.password is not None:
        raise UnsafeURLError("URLs containing a username or password are not allowed.")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise UnsafeURLError("The URL has no host name.")

    is_ip = True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        is_ip = False
        if not host.isascii():
            try:
                host = idna.encode(host, uts46=True).decode()
            except idna.IDNAError as exc:
                raise UnsafeURLError("The host name is not valid.") from exc
        if not re.fullmatch(r"[a-z0-9_]([a-z0-9_.-]*[a-z0-9_])?", host) or len(host) > 253:
            raise UnsafeURLError("The host name is not valid.") from None

    scheme = parts.scheme.lower()
    effective_port = port or (443 if scheme == "https" else 80)
    if not _is_allowlisted(host, effective_port):
        if is_ip and not is_public_ip(host):
            raise UnsafeURLError("Private and local network addresses are blocked.")
        if host == "localhost" or host.endswith(_LOCAL_SUFFIXES):
            raise UnsafeURLError("Private and local network addresses are blocked.")
        if not is_ip and "." not in host:
            raise UnsafeURLError("Enter a full domain name, for example https://example.com.")
        if effective_port not in get_config().port_set:
            raise UnsafeURLError(f"Port {effective_port} is not allowed.")

    netloc = f"[{host}]" if ":" in host else host
    if port and port != (443 if scheme == "https" else 80):
        netloc += f":{port}"
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
    query = quote(parts.query, safe="/%:@!$&'()*+,;=~-._?[]|")
    return urlunsplit((scheme, netloc, path, query, ""))


def normalize_input_url(url: str) -> str:
    """Accept what people type ("example.com") in the scanner box."""
    url = url.strip()
    if url and "://" not in url and not re.match(r"^(javascript|data|file|mailto):", url, re.I):
        url = f"https://{url}"
    return validate_url(url)


async def resolve_public(host: str, port: int) -> list[str]:
    """Resolve a host and return its addresses, refusing if any is non-public."""
    host = host.strip("[]").rstrip(".").lower()
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise UnsafeURLError(f"Could not find the server for {host}.") from exc
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not addresses:
        raise UnsafeURLError(f"Could not find the server for {host}.")
    if not _is_allowlisted(host, port) and not all(is_public_ip(a) for a in addresses):
        raise UnsafeURLError("This host resolves to a private or local network address.")
    return addresses


async def assert_public_target(url: str) -> None:
    parts = urlsplit(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        await resolve_public(parts.hostname or "", port)
    except UnsafeURLError as exc:
        # Behind an egress proxy the local resolver may legitimately know nothing.
        if get_config().outbound_proxy and "Could not find" in str(exc):
            return
        raise


def join_url(base: str, link: str) -> str | None:
    """Resolve a link found in a page; None when it is not a fetchable http(s) URL."""
    link = link.strip()
    if not link or link.startswith("#"):
        return None
    try:
        return validate_url(urljoin(base, link))
    except (UnsafeURLError, ValueError):
        return None
