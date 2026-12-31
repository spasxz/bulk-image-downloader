import gzip
import io

from PIL import Image, ImageFilter

from app.crawler.categorize import categorize
from app.crawler.extractor import (
    extract_css,
    extract_page,
    needs_rendering,
    parse_srcset,
    unwrap_optimizer,
)
from app.crawler.media import group_similar, inspect_image
from app.crawler.sitemap import parse_sitemap
from tests.site import CSS, LOGO, PAGES, picture

BASE = "https://shop.example/"


def names(images):
    return {i.url.rsplit("/", 1)[-1] for i in images}


def test_home_page_images(config):
    page = extract_page(PAGES["/"], BASE)
    assert names(page.images) == {
        "logo.svg",
        "hero.jpg",
        "w1600.jpg",
        "lazy.jpg",
        "lazy-bg.webp",
        "modern.avif",
        "noscript.png",
        "share.png",
        "favicon.png",
    }
    via = {i.url.rsplit("/", 1)[-1]: i.via for i in page.images}
    assert via["lazy.jpg"] == "lazy"
    assert via["hero.jpg"] == via["lazy-bg.webp"] == "css"
    assert via["share.png"] == "og"
    assert page.stylesheets == [BASE + "css/main.css"]


def test_all_srcset_sizes_on_request(config):
    found = names(extract_page(PAGES["/"], BASE, "all").images)
    assert {"small.jpg", "w400.jpg", "w800.jpg", "w1600.jpg"} <= found


def test_links_skip_files_and_state_changing_urls(config):
    links = extract_page(PAGES["/"], BASE).links
    assert BASE + "products/" in links
    assert not [u for u in links if "add-to-cart" in u or u.endswith(".pdf")]


def test_srcset_parsing():
    assert parse_srcset("a.jpg 1x,b.jpg 2x") == [("a.jpg", 1), ("b.jpg", 2)]
    assert parse_srcset(
        "https://c.dn/w_300,h_200/a.jpg 300w, https://c.dn/w_600,h_400/a.jpg 600w"
    ) == [("https://c.dn/w_300,h_200/a.jpg", 300), ("https://c.dn/w_600,h_400/a.jpg", 600)]
    assert parse_srcset("only.jpg") == [("only.jpg", 1)]


def test_css(config):
    images, imports = extract_css(CSS["/css/main.css"], BASE + "css/main.css")
    assert [i.url for i in images] == [BASE + "img/texture.png"]
    assert images[0].context == ".page-texture"
    assert imports == [BASE + "css/more.css"]


def test_scripts_json_and_wrapped_images(config):
    html = r"""<div data-product_variations='[{"src":"https:\/\/cdn.example\/v1.jpg"}]'></div>
      <script>var x = {"i": "https:\/\/cdn.example\/v2.png?w=1"}</script>
      <img src="/_next/image?url=%2Fuploads%2Freal.jpg&w=640&q=75"> <img src="{{ item.src }}">"""
    urls = {i.url for i in extract_page(html, BASE).images}
    assert urls == {
        "https://cdn.example/v1.jpg",
        "https://cdn.example/v2.png?w=1",
        BASE + "uploads/real.jpg",
    }
    assert unwrap_optimizer(BASE + "a.jpg") == BASE + "a.jpg"


def test_rendering_heuristic(config):
    assert needs_rendering(extract_page(PAGES["/app"], BASE))
    assert not needs_rendering(extract_page(PAGES["/gallery"], BASE))


def test_sitemaps(config):
    xml = b"<urlset><url><loc>https://a.example/x</loc></url><url><loc>file:///etc</loc></url></urlset>"
    assert parse_sitemap(gzip.compress(xml), BASE)[1].pages == ["https://a.example/x"]
    assert parse_sitemap(b"https://a.example/1\nhttps://a.example/2", BASE)[1].pages == [
        "https://a.example/1",
        "https://a.example/2",
    ]
    bomb = b'<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><urlset><url><loc>&b;</loc></url></urlset>'
    assert parse_sitemap(bomb, BASE)[1].pages == []


def test_metadata(tmp_path):
    for fmt, ext in (
        ("JPEG", "jpg"),
        ("PNG", "png"),
        ("WEBP", "webp"),
        ("GIF", "gif"),
        ("AVIF", "avif"),
    ):
        path = tmp_path / "file"
        path.write_bytes(picture(5, 640, 400, fmt))
        info = inspect_image(path, tmp_path / f"{ext}.webp")
        assert (info.format, info.width, info.height) == (ext, 640, 400)
        assert info.has_thumbnail and Image.open(tmp_path / f"{ext}.webp").width == 480
    path.write_bytes(LOGO)
    assert (inspect_image(path).format, inspect_image(path).width) == ("svg", 120)


def test_similar_images_are_grouped(tmp_path):
    original = Image.open(io.BytesIO(picture(9, 1200, 800, "JPEG")))
    variants = [
        original,
        original.resize((600, 400)),
        original.filter(ImageFilter.GaussianBlur(2)),
        Image.open(io.BytesIO(picture(10, 1200, 800, "JPEG"))),
    ]
    items = []
    for number, image in enumerate(variants, 1):
        path = tmp_path / f"{number}.png"
        image.save(path)
        info = inspect_image(path)
        items.append((number, info.dhash, info.width * info.height, info.width / info.height))
    assert group_similar(items) == {2: 1, 3: 1}


def test_categories():
    def cat(url, **kw):
        return categorize(url=url, via=kw.pop("via", "img"), **kw)

    assert cat("https://x.example/a/site-logo.png") == "logo"
    assert cat("https://x.example/1.jpg", context="div product-card") == "product"
    assert cat("https://x.example/1.jpg", context="div production-team") == "other"
    assert cat("https://x.example/1.jpg", via="css", context=".heroBanner") == "banner"
    assert cat("https://x.example/1.jpg", via="css", context=".wrap") == "background"
    assert cat("https://x.example/1.jpg", source_page="https://x.example/blog/hi") == "blog"
    assert cat("https://x.example/1.jpg", context="ul lightbox") == "gallery"
    assert cat("https://x.example/1.jpg", width=1600, height=500) == "banner"
