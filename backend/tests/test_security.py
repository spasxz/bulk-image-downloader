import asyncio
import socket

import httpx
import pytest

from app.security import urls
from app.security.http_client import FetchError, SafeHttpClient
from app.security.urls import UnsafeURLError, is_public_ip, normalize_input_url, validate_url
from app.utils.text import csv_safe, sanitize_filename, with_extension, zip_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("example.com", "https://example.com/"),
        ("  http://Example.com:80/a b?q=1#frag ", "http://example.com/a%20b?q=1"),
        ("https://example.com/%E0%A6%95", "https://example.com/%E0%A6%95"),
        ("https://bücher.example/", "https://xn--bcher-kva.example/"),
    ],
)
def test_accepts_and_normalises(config, raw, expected):
    assert normalize_input_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "ftp://example.com",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://",
        "http://localhost",
        "http://LOCALHOST.:80/",
        "http://foo.localhost",
        "http://127.0.0.1",
        "http://10.0.0.1",
        "http://192.168.1.1",
        "http://172.16.0.1",
        "http://169.254.169.254",
        "http://100.64.0.1",
        "http://0.0.0.0",
        "http://[::1]",
        "http://[::ffff:127.0.0.1]",
        "http://[fd00::1]",
        "http://[fe80::1]",
        "http://[64:ff9b::7f00:1]",
        "http://224.0.0.1",
        "http://printer.local",
        "http://intranet",
        "http://user:pw@example.com",
        "http://example.com:22",
        "http://example.com:99999",
        "http://exa mple.com",
        "http://example.com\\@127.0.0.1/",
        "http://2130706433/",
    ],
)
def test_rejects_unsafe_urls(config, raw):
    with pytest.raises(UnsafeURLError):
        normalize_input_url(raw)


def test_public_ip():
    assert is_public_ip("93.184.215.14")
    assert is_public_ip("2606:4700::1111")
    assert not is_public_ip("2002:7f00:1::")  # 6to4 wrapping 127.0.0.1


async def test_blocks_hosts_that_resolve_to_private_addresses(config, monkeypatch):
    async def fake(self, host, port, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", fake)
    async with SafeHttpClient(3) as client:
        with pytest.raises(UnsafeURLError, match="private"):
            await client.get("http://rebind.example/", 1000)


async def test_dns_is_checked_at_connect_time(config, monkeypatch):
    """A name that was public during validation but private on connect is refused."""
    answers = iter(["93.184.215.14", "127.0.0.1"])

    async def fake(self, host, port, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(answers), port))]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", fake)
    await urls.assert_public_target("http://rebind.example/")
    async with SafeHttpClient(3) as client:
        with pytest.raises(UnsafeURLError):
            await client.get("http://rebind.example/", 1000)


async def test_redirect_to_private_address_is_blocked(config, site):
    async with SafeHttpClient(3) as client:
        with pytest.raises(UnsafeURLError):
            await client.get(f"{site.url}/to-metadata", 1000)


async def test_response_size_limit(config, site):
    async with SafeHttpClient(3) as client:
        with pytest.raises(FetchError, match="larger"):
            await client.get(f"{site.url}/img/hero.jpg", 1000)


def test_filenames_are_safe():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("..\\..\\boot.ini") == "boot.ini"
    assert sanitize_filename("a\x00b<c>:d.png") == "ab_c_d.png"
    assert sanitize_filename("CON.jpg") == "_CON.jpg"
    assert sanitize_filename("..") == "image"
    assert sanitize_filename("ছবি.jpg") == "ছবি.jpg"
    assert len(sanitize_filename("ছ" * 300 + ".jpg").encode()) <= 151
    assert with_extension("photo.jpeg", "jpg") == "photo.jpeg"
    assert with_extension("photo.jpg", "webp") == "photo.webp"
    assert with_extension("image", "png") == "image.png"
    assert zip_name("../my photos") == "my photos.zip"
    assert csv_safe("=1+1") == "'=1+1"


def test_api_rejects_unsafe_scan_targets(client):
    for url in ("http://127.0.0.1:1/", "http://169.254.169.254/", "file:///etc/passwd"):
        assert client.post("/api/scans", json={"url": url}).status_code == 422
    assert client.get("/api/scans").json()["total"] == 0


def test_rate_limit(client, config, monkeypatch):
    monkeypatch.setattr(config, "rate_limit_scans_per_minute", 2)
    codes = [client.post("/api/scans", json={"url": "http://10.0.0.1"}).status_code for _ in "abc"]
    assert codes == [422, 422, 429]


def test_validate_url_is_idempotent(config):
    url = validate_url("https://example.com/a%2Fb?x=%20y&z=[1]")
    assert validate_url(url) == url
    assert httpx.URL(url)
