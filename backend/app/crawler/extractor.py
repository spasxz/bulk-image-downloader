"""Find image URLs, links and stylesheets in HTML and CSS."""

from __future__ import annotations

import html as html_lib
import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag

from app.security.urls import join_url

IMAGE_EXT = r"(?:jpe?g|png|webp|gif|svg|avif)"
_IMAGE_URL = re.compile(rf"\.{IMAGE_EXT}(?:$|[?#&!:@/])", re.I)
_ANY_IMAGE_EXT = re.compile(rf"\.{IMAGE_EXT}", re.I)
_IMAGE_PATH = re.compile(rf"\.{IMAGE_EXT}$", re.I)
_EMBEDDED = re.compile(
    rf"""["'(]((?:https?:)?(?:\\?/)+[^"'()\s<>]+?\.{IMAGE_EXT}(?:\?[^"'()\s<>]*)?)["')\\]""", re.I
)
_CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)"']*))\s*\)""", re.I)
_CSS_IMPORT = re.compile(r"""@import\s+(?:url\(\s*)?["']?([^"')\s;]+)""", re.I)
_SRCSET = re.compile(r"\s*([^\s,]\S*[^\s,]|[^\s,])(?:\s+([\d.]+)([wxh]))?[^,]*(?:,|$)")
_NON_IMAGE_EXT = re.compile(
    r"\.(?:woff2?|ttf|otf|eot|css|js|mjs|json|xml|ico|cur|bmp|tiff?|mp4|webm|mp3|wav|pdf|zip|php"
    r"|html?)$",
    re.I,
)
_NON_PAGE_EXT = re.compile(
    r"\.(?:jpe?g|png|webp|gif|svg|avif|ico|bmp|tiff?|css|js|mjs|json|xml|rss|atom|txt|pdf|docx?"
    r"|xlsx?|pptx?|zip|rar|7z|gz|tar|exe|dmg|apk|iso|mp[34]|m4[av]|webm|ogg|wav|avi|mov|mkv|woff2?"
    r"|ttf|otf|eot|csv|ics)$",
    re.I,
)
# GET links that change state on many platforms
_UNSAFE_LINK = re.compile(
    r"(?:add-to-cart|remove_item|add_to_wishlist|action=logout|/log-?out|/sign-?out|/wp-admin"
    r"|/wp-login)",
    re.I,
)
_TRACKING = re.compile(r"^(?:utm_\w+|fbclid|gclid|msclkid|mc_[ce]id|_ga|replytocom)$", re.I)

LAZY_ATTRS = (
    "data-src",
    "data-lazy-src",
    "data-original",
    "data-lazy",
    "data-actualsrc",
    "data-image",
    "data-img",
    "data-full",
    "data-full-src",
    "data-large",
    "data-large_image",
    "data-zoom-image",
    "data-hi-res-src",
    "data-echo",
    "data-url",
    "data-thumb",
    "data-src-retina",
)
LAZY_SRCSET_ATTRS = ("data-srcset", "data-lazy-srcset", "data-sizes-srcset", "data-responsive")
BACKGROUND_ATTRS = (
    "data-bg",
    "data-background",
    "data-background-image",
    "data-bg-src",
    "data-lazy-background",
    "data-bgset",
    "data-image-src",
    "data-parallax-image",
    "background",
)


@dataclass
class ImageCandidate:
    url: str
    via: str
    alt: str = ""
    context: str = ""


@dataclass
class PageContent:
    title: str = ""
    images: list[ImageCandidate] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    stylesheets: list[str] = field(default_factory=list)
    is_article: bool = False
    text_length: int = 0
    script_count: int = 0
    unresolved_images: int = 0
    app_root_empty: bool = False


def _strip_tracking(url: str) -> str:
    parts = urlsplit(url)
    if not parts.query:
        return url
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in pairs if not _TRACKING.match(k)]
    if len(kept) == len(pairs):
        return url
    return urlunsplit(parts._replace(query=urlencode(kept)))


def normalize_page_url(url: str) -> str:
    return _strip_tracking(url)


def image_key(url: str) -> str:
    """Identity of an image URL: scheme and tracking parameters do not matter."""
    return _strip_tracking(url).split("://", 1)[-1]


def unwrap_optimizer(url: str) -> str:
    """/_next/image?url=/photo.jpg&w=640 -> /photo.jpg, i.e. the original upload."""
    parts = urlsplit(url)
    if parts.path.endswith("/_next/image"):
        original = parse_qs(parts.query).get("url", [""])[0]
        return join_url(url, original) or url
    return url


def image_url(base: str, raw: str | None) -> str | None:
    if not raw:
        return None
    raw = html_lib.unescape(raw).strip().strip("\"'")
    if not raw or raw.lower().startswith(("data:", "blob:", "about:", "javascript:")):
        return None
    if "{{" in raw or "${" in raw:
        return None
    url = join_url(base, raw)
    if not url:
        return None
    path = unquote(urlsplit(url).path)
    if _NON_IMAGE_EXT.search(path):
        return None
    if path in ("", "/") and not urlsplit(url).query:
        return None
    return unwrap_optimizer(url)


def parse_srcset(value: str) -> list[tuple[str, float]]:
    """[(url, weight)], tolerating commas inside CDN URLs."""
    result = []
    for match in _SRCSET.finditer(html_lib.unescape(value)):
        url, number, _unit = match.groups()
        try:
            weight = float(number) if number else 1.0
        except ValueError:
            weight = 1.0
        result.append((url, weight))
    return result


def pick_srcset(value: str, mode: str) -> list[str]:
    entries = [e for e in parse_srcset(value) if not e[0].startswith("data:")]
    if not entries:
        return []
    if mode == "all":
        return [url for url, _ in entries]
    return [max(entries, key=lambda e: e[1])[0]]


def extract_css(css: str, base_url: str) -> tuple[list[ImageCandidate], list[str]]:
    """Background images (with their selector as context) and @import targets."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"@font-face\s*\{[^}]*\}", "", css, flags=re.I)
    imports = [u for u in (join_url(base_url, m) for m in _CSS_IMPORT.findall(css)) if u]
    css = re.sub(r"@import[^;]*;", "", css, flags=re.I)
    images = []
    for match in _CSS_URL.finditer(css):
        url = image_url(base_url, next((g for g in match.groups() if g), ""))
        if not url:
            continue
        brace = css.rfind("{", 0, match.start())
        selector = ""
        if brace >= 0:
            start = max(css.rfind(c, 0, brace) for c in "{};")
            selector = " ".join(css[start + 1 : brace].split())[-200:]
        images.append(ImageCandidate(url, "css", context=selector))
    return images, imports


def _context(tag: Tag) -> str:
    """Class names, ids and element names around an image, nearest first."""
    words: list[str] = []
    node: Tag | None = tag
    for _ in range(6):
        if node is None or node.name in ("body", "html", "[document]"):
            break
        words.append(node.name)
        words.extend(node.get_attribute_list("class"))
        words.append(str(node.get("id") or ""))
        node = node.parent
    return " ".join(str(w) for w in words if w)[:600]


def _json_images(node: object, out: list[str], key: str = "") -> None:
    if isinstance(node, dict):
        for name, value in node.items():
            _json_images(value, out, name)
        if key in ("image", "logo", "photo") and isinstance(node.get("url"), str):
            out.append(node["url"])
    elif isinstance(node, list):
        for value in node:
            _json_images(value, out, key)
    elif isinstance(node, str) and key in (
        "image",
        "logo",
        "photo",
        "thumbnailUrl",
        "contentUrl",
        "primaryImageOfPage",
    ):
        out.append(node)


def extract_page(html: str | bytes, url: str, srcset_mode: str = "largest") -> PageContent:
    soup = BeautifulSoup(html, "lxml")
    page = PageContent()
    if soup.title:
        page.title = soup.title.get_text(strip=True)[:300]
    base = url
    base_tag = soup.find("base", href=True)
    if isinstance(base_tag, Tag):
        base = join_url(url, str(base_tag["href"])) or url

    seen: set[str] = set()

    def add(raw: str | None, via: str, alt: str = "", context: str = "") -> bool:
        found = image_url(base, raw)
        if not found:
            return False
        if image_key(found) not in seen:
            seen.add(image_key(found))
            page.images.append(ImageCandidate(found, via, alt[:500], context))
        return True

    def add_css(css: str, context: str) -> None:
        for item in extract_css(css, base)[0]:
            add(item.url, "css", context=f"{item.context} {context}")

    # Metadata
    for meta in soup.find_all("meta", content=True):
        name = str(meta.get("property") or meta.get("name") or meta.get("itemprop") or "").lower()
        content = str(meta["content"])
        if name in (
            "og:image",
            "og:image:url",
            "og:image:secure_url",
            "twitter:image",
            "twitter:image:src",
            "image",
            "msapplication-tileimage",
        ):
            add(content, "og", context="meta")
        elif name == "og:type" and content.lower() == "article":
            page.is_article = True

    for link in soup.find_all("link", href=True):
        rel = {str(r).lower() for r in link.get_attribute_list("rel")}
        href = str(link["href"])
        if "stylesheet" in rel or (link.get("as") == "style" and "preload" in rel):
            if css_url := join_url(base, href):
                page.stylesheets.append(css_url)
        elif rel & {"icon", "apple-touch-icon", "apple-touch-icon-precomposed", "mask-icon"}:
            add(href, "link", context="site icon")
        elif "image_src" in rel:
            add(href, "link")
        elif "preload" in rel and link.get("as") == "image":
            for item in pick_srcset(str(link.get("imagesrcset") or ""), srcset_mode) or [href]:
                add(item, "link")
        elif "next" in rel and (target := join_url(base, href)):
            page.links.append(target)

    # Elements
    for tag in soup.find_all(True):
        name = tag.name
        attrs = tag.attrs
        if name in ("script", "style", "meta", "link"):
            continue
        is_image = name in ("img", "source", "amp-img", "image") or (
            name == "input" and str(attrs.get("type", "")).lower() == "image"
        )
        if name == "source" and tag.find_parent(["video", "audio"]):
            continue
        interesting = is_image or any(
            a == "style" or a == "background" or a == "poster" or a.startswith("data-")
            for a in attrs
        )
        if not interesting:
            continue
        context = _context(tag)
        alt = str(attrs.get("alt") or attrs.get("title") or "")
        got = False
        if is_image:
            srcsets = [("srcset", "srcset")] + [(a, "lazy") for a in LAZY_SRCSET_ATTRS]
            for attr, via in srcsets:
                if attrs.get(attr):
                    for item in pick_srcset(str(attrs[attr]), srcset_mode):
                        got |= add(item, via, alt, context)
            for attr in LAZY_ATTRS:
                if attrs.get(attr):
                    got |= add(str(attrs[attr]), "lazy", alt, context)
            # With a usable srcset, src is just a smaller rendition of the same picture.
            if not got or srcset_mode == "all":
                source = attrs.get("src") or attrs.get("href") or attrs.get("xlink:href")
                got |= add(str(source or ""), "img", alt, context)
            if not got and name == "img":
                page.unresolved_images += 1
        else:
            for attr in LAZY_ATTRS:
                value = str(attrs.get(attr) or "")
                if value and _IMAGE_URL.search(value):
                    add(value, "lazy", alt, context)
        if attrs.get("poster"):
            add(str(attrs["poster"]), "img", alt, context)
        for attr in BACKGROUND_ATTRS:
            value = str(attrs.get(attr) or "")
            if "url(" in value:
                add_css(value, context)
            elif value and _IMAGE_URL.search(value):
                for item in pick_srcset(value, srcset_mode):
                    add(item, "css", alt, context)
        style = str(attrs.get("style") or "")
        if "url(" in style:
            add_css(html_lib.unescape(style), context)
        # Any other data-* attribute that carries image URLs (sliders, variation JSON, ...)
        for attr, value in attrs.items():
            if (
                attr.startswith("data-")
                and isinstance(value, str)
                and attr not in LAZY_ATTRS + LAZY_SRCSET_ATTRS + BACKGROUND_ATTRS
                and _ANY_IMAGE_EXT.search(value)
            ):
                if value.lstrip()[:1] in ("[", "{"):
                    for item in _EMBEDDED.findall(value):
                        add(item.replace("\\/", "/"), "lazy", alt, context)
                elif _IMAGE_URL.search(value) and not re.search(r"\s", value.strip()):
                    add(value, "lazy", alt, context)

    for style_tag in soup.find_all("style"):
        css = style_tag.get_text()
        for item in extract_css(css, base)[0]:
            add(item.url, "css", context=item.context)
        page.stylesheets.extend(extract_css(css, base)[1])

    # Scripts: structured data first, then plain URLs inside inline code
    scripts = soup.find_all("script")
    page.script_count = len(scripts)
    for script in scripts:
        text = script.string or ""
        if not text:
            continue
        if "ld+json" in str(script.get("type", "")):
            try:
                data = json.loads(text)
            except (ValueError, RecursionError):
                continue
            found: list[str] = []
            _json_images(data, found)
            for item in found:
                add(item, "script", context="structured-data")
        elif len(text) < 2_000_000:
            for item in _EMBEDDED.findall(text.replace("\\u002F", "/")):
                add(item.replace("\\/", "/"), "script")

    # Links
    for anchor in soup.find_all(["a", "area", "iframe"]):
        raw = anchor.get("src" if anchor.name == "iframe" else "href")
        target = join_url(base, str(raw)) if raw else None
        if not target:
            continue
        path = unquote(urlsplit(target).path)
        if _IMAGE_PATH.search(path):
            # Wiki-style /File:Photo.jpg pages look like images; sniffing sorts them out.
            add(target, "link", str(anchor.get("title") or ""), _context(anchor))
            if ":" in path.rsplit("/", 1)[-1]:
                page.links.append(normalize_page_url(target))
        elif not _NON_PAGE_EXT.search(path) and not _UNSAFE_LINK.search(target):
            page.links.append(normalize_page_url(target))

    page.is_article = page.is_article or soup.find("article") is not None
    root = soup.find(id=re.compile(r"^(?:root|app|__next|__nuxt|___gatsby|svelte)$"))
    page.app_root_empty = (
        isinstance(root, Tag) and not root.get_text(strip=True) and not root.find("img")
    )
    for junk in soup(["script", "style", "noscript", "template"]):
        junk.decompose()
    page.text_length = len(soup.get_text(" ", strip=True))
    return page


def needs_rendering(page: PageContent) -> bool:
    """Would a real browser probably find images that static HTML does not show?"""
    if page.script_count == 0:
        return False
    if page.app_root_empty or page.unresolved_images > 0:
        return True
    visible = [i for i in page.images if i.via not in ("og", "link", "script")]
    return page.text_length < 200 or not visible
