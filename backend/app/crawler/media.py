"""Identify, measure and fingerprint image files. Runs in worker threads."""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass
from pathlib import Path

from defusedxml import ElementTree
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 300_000_000
warnings.simplefilter("ignore", Image.DecompressionBombWarning)
_MAX_DECODE_PIXELS = 80_000_000
_PILLOW_FORMATS = {
    "JPEG": "jpg",
    "MPO": "jpg",
    "PNG": "png",
    "WEBP": "webp",
    "GIF": "gif",
    "AVIF": "avif",
}
THUMBNAIL_SIZE = 480

MIME = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "gif": "image/gif",
    "svg": "image/svg+xml",
    "avif": "image/avif",
}


class NotAnImageError(ValueError):
    pass


@dataclass
class ImageInfo:
    format: str
    width: int | None
    height: int | None
    dhash: str | None = None
    has_thumbnail: bool = False


def _svg_length(value: str | None) -> float | None:
    match = re.fullmatch(r"\s*([\d.]+)\s*(?:px)?\s*", value or "")
    try:
        return float(match[1]) if match else None
    except ValueError:
        return None


def _inspect_svg(path: Path) -> ImageInfo:
    try:
        root = ElementTree.parse(path).getroot()
    except Exception as exc:
        raise NotAnImageError("Invalid SVG") from exc
    if str(root.tag).rsplit("}", 1)[-1] != "svg":
        raise NotAnImageError("Not an SVG image")
    width, height = _svg_length(root.get("width")), _svg_length(root.get("height"))
    if not (width and height):
        box = re.split(r"[\s,]+", (root.get("viewBox") or "").strip())
        if len(box) == 4:
            width, height = _svg_length(box[2]), _svg_length(box[3])
    return ImageInfo("svg", round(width) if width else None, round(height) if height else None)


def difference_hash(image: Image.Image) -> str | None:
    """64-bit dHash, or None for flat pictures where it carries no information."""
    small = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = small.tobytes()
    if max(pixels) - min(pixels) < 16:
        return None
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = bits << 1 | (pixels[row * 9 + col] > pixels[row * 9 + col + 1])
    return f"{bits:016x}" if 6 <= bits.bit_count() <= 58 else None


def inspect_image(path: Path, thumbnail: Path | None = None) -> ImageInfo:
    with path.open("rb") as handle:
        head = handle.read(4096)
    if not head:
        raise NotAnImageError("Empty response")
    if (
        re.search(rb"<(?:\w+:)?svg[\s>]", head, re.I)
        and head.lstrip(b"\xef\xbb\xbf \r\n\t")[:1] == b"<"
    ):
        return _inspect_svg(path)
    try:
        with Image.open(path) as image:
            fmt = _PILLOW_FORMATS.get(image.format or "")
            if not fmt:
                raise NotAnImageError(f"Unsupported format: {image.format}")
            width, height = image.size
            if image.getexif().get(0x0112) in (5, 6, 7, 8):
                width, height = height, width
            info = ImageInfo(fmt, width, height)
            if width * height > _MAX_DECODE_PIXELS:
                return info
            try:
                image.draft("RGB", (THUMBNAIL_SIZE * 2, THUMBNAIL_SIZE * 2))
                picture = ImageOps.exif_transpose(image)
                has_alpha = picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info
                picture = picture.convert("RGBA" if has_alpha else "RGB")
                flat = picture
                if has_alpha:
                    flat = Image.new("RGB", picture.size, "white")
                    flat.paste(picture, mask=picture.getchannel("A"))
                info.dhash = difference_hash(flat)
                if thumbnail is not None:
                    picture.thumbnail((THUMBNAIL_SIZE, THUMBNAIL_SIZE))
                    thumbnail.parent.mkdir(parents=True, exist_ok=True)
                    picture.save(thumbnail, "WEBP", quality=78, method=2)
                    info.has_thumbnail = True
            except (OSError, ValueError, SyntaxError):
                pass  # truncated file: still downloadable, only the preview is missing
            return info
    except NotAnImageError:
        raise
    except Image.DecompressionBombError as exc:
        raise NotAnImageError("Image dimensions are too large") from exc
    except Exception as exc:
        raise NotAnImageError("The response is not a supported image") from exc


def group_similar(items: list[tuple[int, str, int, float]], threshold: int = 4) -> dict[int, int]:
    """Map image id -> id of the better version it resembles.

    items: (id, dhash, pixels, aspect ratio). Splitting the hash into threshold + 1 bands
    guarantees that any two hashes within the threshold share at least one band, so only
    those pairs are compared.
    """
    bands = threshold + 1
    width = 64 // bands + 1
    buckets: dict[tuple[int, int], list[tuple[int, int, float]]] = {}
    result: dict[int, int] = {}
    for image_id, raw, _pixels, ratio in sorted(items, key=lambda i: (-i[2], i[0])):
        value = int(raw, 16)
        keys = [(b, value >> (b * width) & ((1 << width) - 1)) for b in range(bands)]
        match = next(
            (
                other_id
                for key in keys
                for other_id, other, other_ratio in buckets.get(key, ())
                if (other ^ value).bit_count() <= threshold
                and abs(other_ratio - ratio) <= 0.05 * max(other_ratio, ratio)
            ),
            None,
        )
        if match is not None:
            result[image_id] = match
            continue
        for key in keys:
            buckets.setdefault(key, []).append((image_id, value, ratio))
    return result
