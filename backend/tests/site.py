"""A small real website used by the tests and for local demos.

python -m tests.site 8099     # then scan http://127.0.0.1:8099
"""

from __future__ import annotations

import io
import math
import random
import sys
import threading
import time
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw


@lru_cache
def picture(seed: int, width: int, height: int, fmt: str) -> bytes:
    """A distinct abstract landscape per seed, so perceptual hashes differ."""
    rnd = random.Random(seed)
    w, h = 320, max(1, round(320 * height / width))
    top = [rnd.randint(20, 235) for _ in range(3)]
    low = [rnd.randint(20, 235) for _ in range(3)]
    image = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(image)
    for y in range(h):
        t = y / h
        draw.line(
            (0, y, w, y), tuple(round(a + (b - a) * t) for a, b in zip(top, low, strict=True))
        )
    r = rnd.randint(h // 8, h // 4 + 1)
    x, y = rnd.randint(r, w - r), rnd.randint(r, max(r, h // 2))
    draw.ellipse((x - r, y - r, x + r, y + r), tuple(min(255, c + 90) for c in top))
    for layer in range(3):
        base, amp = h * (0.5 + layer * 0.16), h * rnd.uniform(0.05, 0.16)
        phase, freq = rnd.uniform(0, 6), rnd.uniform(0.01, 0.035)
        points = [(px, base + amp * math.sin(px * freq + phase)) for px in range(0, w + 8, 8)]
        shade = tuple(max(0, c - 45 * (layer + 1)) for c in low)
        draw.polygon([*points, (w, h), (0, h)], shade)
    buffer = io.BytesIO()
    image.resize((width, height), Image.Resampling.BICUBIC).save(buffer, fmt, quality=85)
    return buffer.getvalue()


LOGO = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40"><rect width="120" height="40"'
    b' rx="8" fill="#e4572e"/><circle cx="20" cy="20" r="9" fill="#fff"/></svg>'
)
NAV = '<header><img class="site-logo" src="/img/logo.svg" alt="Company logo"></header>'


def page(title: str, body: str, head: str = "") -> str:
    text = "Plenty of readable text so this page clearly is not an empty app shell. " * 4
    return (
        f"<!doctype html><html><head><title>{title}</title>{head}</head>"
        f"<body>{NAV}<p>{text}</p>{body}</body></html>"
    )


PAGES = {
    "/": page(
        "Home",
        """
        <div class="hero-slider" style="background-image: url('/img/hero.jpg')"></div>
        <img src="/img/small.jpg" alt="Responsive"
             srcset="/img/w400.jpg 400w, /img/w800.jpg 800w, /img/w1600.jpg 1600w">
        <img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" data-src="/img/lazy.jpg" alt="Lazy">
        <div data-bg="/img/lazy-bg.webp"></div>
        <picture><source type="image/avif" srcset="/img/modern.avif 1x"></picture>
        <noscript><img src="/img/noscript.png"></noscript>
        <a href="/products/">Shop</a> <a href="/gallery">Gallery</a>
        <a href="/blog/first-post">Blog</a> <a href="/private/secret">Private</a>
        <a href="/app">App</a> <a href="https://elsewhere.example/">Elsewhere</a>
        <a href="/products/?add-to-cart=5">Add</a> <a href="/files/readme.pdf">PDF</a>
        <a href="/gone">Gone</a> <a href="/to-metadata">Redirect</a>
        """,
        """<meta property="og:image" content="/img/share.png">
        <link rel="stylesheet" href="/css/main.css">
        <link rel="icon" href="/img/favicon.png">""",
    ),
    "/products/": page(
        "Products",
        "".join(
            f'<div class="product-card"><img src="/img/shoe-{i}.jpg" alt="Shoe {i}"></div>'
            for i in range(1, 7)
        )
        + '<img class="product-photo" src="/img/copies/shoe-1.jpg">'
        + '<img src="/img/shoe-1.jpg?utm_source=mail"><img src="/img/broken.jpg">'
        + '<img src="/img/flaky.jpg"><img src="/img/fake.jpg"><img src="/img/pixel.gif">'
        + '<img src="/img/lake.jpg"><img src="/img/lake-small.jpg">'
        + '<a href="/">Home</a><a href="/products/deep/">Deep</a>',
    ),
    "/products/deep/": page("Deep", '<img src="/img/deep.jpg"><a href="/deeper">x</a>'),
    "/deeper": page("Deeper", '<img src="/img/deeper.jpg">'),
    "/gallery": page(
        "Gallery",
        '<div class="gallery">'
        + "".join(
            f'<a href="/img/full-{i}.jpg"><img src="/img/thumb-{i}.jpg"></a>' for i in range(4)
        )
        + '</div><img src="/a/photo.jpg"><img src="/b/photo.jpg">',
    ),
    "/blog/first-post": page(
        "First post",
        '<article><img src="/img/story.webp" alt="=cmd()"></article>',
        '<script type="application/ld+json">{"@type":"Article",'
        '"image":{"@type":"ImageObject","url":"/img/ld.jpg"}}</script>',
    ),
    "/hidden": page("Only in sitemap", '<img src="/img/hidden.jpg">'),
    "/private/secret": page("Secret", '<img src="/img/secret.jpg">'),
    "/app": """<!doctype html><title>App</title><div id="root"></div><script>
        fetch('/api/photos.json').then(r => r.json()).then(list => {
          for (const name of list) {
            const img = document.createElement('img');
            img.src = '/img/' + name; document.getElementById('root').append(img);
          }
          const box = document.createElement('div');
          box.style.cssText = 'height:3000px;background:url(/img/js-bg.jpg)';
          document.body.append(box);
          new IntersectionObserver((e, o) => { if (e[0].isIntersecting) {
            const late = new Image(); late.src = '/img/js-late.jpg';
            document.body.append(late); o.disconnect(); }
          }).observe(document.body.appendChild(document.createElement('footer')));
          fetch('http://127.0.0.1:1/internal'); fetch('http://169.254.169.254/latest');
        });</script>""",
}
CSS = {
    "/css/main.css": """@import url("more.css");
        /* .old { background: url(/img/commented-out.jpg) } */
        @font-face { font-family: x; src: url(/fonts/x.woff2) }
        .page-texture { background: #fff url("../img/texture.png") repeat }""",
    "/css/more.css": ".promo-banner{background-image:url(/img/promo.jpg)}",
}
SITEMAP_INDEX = """<?xml version="1.0"?><sitemapindex
 xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>{base}/sitemap-pages.xml</loc>
</sitemap></sitemapindex>"""
SITEMAP = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
 xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"><url><loc>{base}/hidden</loc>
<image:image><image:loc>{base}/img/from-sitemap.jpg</image:loc></image:image></url></urlset>"""
SIZES = {
    "hero": (1600, 600),
    "w1600": (1600, 1000),
    "w800": (800, 500),
    "w400": (400, 250),
    "promo": (1200, 400),
    "favicon": (32, 32),
    "share": (1200, 630),
    "texture": (300, 300),
}
FORMATS = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "avif": "AVIF", "gif": "GIF"}


class Site:
    def __init__(self, port: int = 0):
        self.requests: list[str] = []
        self.flaky_fails = True
        site = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args) -> None:
                pass

            def do_GET(self) -> None:
                site.requests.append(self.path)
                status, kind, body, extra = site.respond(self.path.split("?")[0])
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", kind)
                    self.send_header("Content-Length", str(len(body)))
                    for name, value in extra.items():
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.url = f"http://{self.host}"

    def start(self) -> Site:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def respond(self, path: str) -> tuple[int, str, bytes, dict[str, str]]:
        html = "text/html; charset=utf-8"
        if path == "/robots.txt":
            text = f"User-agent: *\nDisallow: /private/\nSitemap: {self.url}/sitemap.xml\n"
            return 200, "text/plain", text.encode(), {}
        if path in ("/sitemap.xml", "/sitemap-pages.xml"):
            template = SITEMAP_INDEX if path == "/sitemap.xml" else SITEMAP
            return 200, "application/xml", template.format(base=self.url).encode(), {}
        if path in PAGES:
            return 200, html, PAGES[path].encode(), {}
        if path in CSS:
            return 200, "text/css", CSS[path].encode(), {}
        if path == "/api/photos.json":
            return 200, "application/json", b'["js-1.jpg", "js-2.jpg"]', {}
        if path == "/to-metadata":
            return 302, html, b"", {"Location": "http://169.254.169.254/latest/meta-data/"}
        if path.startswith("/slow/"):
            time.sleep(0.25)
            number = int(path.rsplit("/", 1)[-1])
            body = f'<img src="/img/slow-{number}.jpg">' + "".join(
                f'<a href="/slow/{number * 3 + i}">x</a>' for i in range(1, 4)
            )
            return 200, html, page(f"Slow {number}", body).encode(), {}
        if path == "/img/logo.svg":
            return 200, "image/svg+xml", LOGO, {}
        if path == "/img/broken.jpg" or (path == "/img/flaky.jpg" and self.flaky_fails):
            return 403, html, b"nope", {}
        if path == "/img/fake.jpg":
            return 200, "image/jpeg", b"<html>not an image</html>", {}
        if path == "/img/pixel.gif":
            return 200, "image/gif", picture(1, 1, 1, "GIF"), {}
        if path.endswith("/shoe-1.jpg"):
            return 200, "image/jpeg", picture(101, 800, 800, "JPEG"), {}
        if path in ("/img/lake.jpg", "/img/lake-small.jpg"):
            size = (1200, 800) if path == "/img/lake.jpg" else (600, 400)
            return 200, "image/jpeg", picture(77, *size, "JPEG"), {}
        name, _, ext = path.rsplit("/", 1)[-1].rpartition(".")
        if ext in FORMATS and path.startswith(("/img/", "/a/", "/b/")):
            seed = sum(ord(c) * (i * 31 + 7) for i, c in enumerate(path))
            size = SIZES.get(name, (900, 600))
            return 200, f"image/{ext}", picture(seed, *size, FORMATS[ext]), {}
        return 404, html, b"not found", {}


if __name__ == "__main__":
    demo = Site(int(sys.argv[1]) if len(sys.argv) > 1 else 8099)
    print(f"Demo website on {demo.url}  (Ctrl+C to stop)")
    try:
        demo.server.serve_forever()
    except KeyboardInterrupt:
        pass
