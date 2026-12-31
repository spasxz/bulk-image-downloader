from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

CATEGORIES = ("product", "banner", "gallery", "logo", "background", "blog", "other")

FOLDERS = {
    "product": "Product",
    "banner": "Banners",
    "gallery": "Gallery",
    "logo": "Logos",
    "background": "Backgrounds",
    "blog": "Blog",
    "other": "Other",
}


def _pattern(words: str) -> re.Pattern[str]:
    # Whole words only ("product", not "production"), after camelCase was split.
    return re.compile(rf"(?:^|[^a-z])(?:{words})(?:$|[^a-z])")


_LOGO = _pattern(r"logos?|logotype|brandmark|favicon|icons?|sprite|badge")
_PRODUCT = _pattern(
    r"products?|shop|store|item|sku|woocommerce|cart|price|collections?|catalog(?:ue)?"
)
_BANNER = _pattern(
    r"banners?|hero|jumbotron|masthead|cover|slider|slideshow|slides?|carousel|promo"
)
_GALLERY = _pattern(r"galler(?:y|ies)|lightbox|portfolio|albums?|photos?|masonry|fancybox|showcase")
_BLOG = _pattern(r"blogs?|posts?|articles?|news|stories|story|entry|magazine|journal")
_BACKGROUND = _pattern(r"bg|backgrounds?|backdrop|texture|pattern|wallpaper")


def _words(text: str) -> str:
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()


def categorize(
    *,
    url: str,
    via: str,
    alt: str = "",
    context: str = "",
    source_page: str = "",
    is_article: bool = False,
    width: int | None = None,
    height: int | None = None,
) -> str:
    """Best guess from strongest to weakest evidence; users can override it."""
    name = _words(unquote(urlsplit(url).path).rsplit("/", 1)[-1])
    folder = _words(unquote(urlsplit(url).path).rsplit("/", 1)[0])
    context, alt = _words(context), _words(alt)
    page = _words(unquote(urlsplit(source_page).path))
    w, h = width or 0, height or 0
    wide = bool(h) and w >= 900 and w / h >= 2.2
    small = 0 < max(w, h) <= 64

    if context == "site icon" or _LOGO.search(name) or (_LOGO.search(context) and max(w, h) < 800):
        return "logo"
    if small and via != "og":
        return "logo"
    if via == "css":
        if _BANNER.search(context) or _BANNER.search(name):
            return "banner"
        return "background"
    if _BANNER.search(name):
        return "banner"
    if _PRODUCT.search(name) or _PRODUCT.search(folder):
        return "product"
    if _BACKGROUND.search(name):
        return "background"
    # The surrounding markup, nearest meaning first
    if _PRODUCT.search(context):
        return "product"
    if _GALLERY.search(context) or _GALLERY.search(folder) or _GALLERY.search(name):
        return "gallery"
    if _BANNER.search(context) or wide:
        return "banner"
    if _LOGO.search(alt) and max(w, h) < 800:
        return "logo"
    # The page itself
    if _PRODUCT.search(page):
        return "product"
    if _GALLERY.search(page):
        return "gallery"
    if _BLOG.search(page) or _BLOG.search(folder) or _BLOG.search(context) or is_article:
        return "blog"
    return "other"
