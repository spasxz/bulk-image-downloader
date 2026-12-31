from __future__ import annotations

import re
import unicodedata
from urllib.parse import unquote, urlsplit

_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10))} | {
    f"LPT{i}" for i in range(1, 10)
}


def sanitize_filename(name: str, fallback: str = "image", max_length: int = 150) -> str:
    """Return a single safe path component valid on Windows, macOS, Linux and Android."""
    name = unicodedata.normalize("NFC", name)
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if unicodedata.category(c) not in ("Cc", "Cf", "Cs"))
    name = re.sub(r'[<>:"|?*%]+', "_", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name:
        return fallback
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    if stem.split(".")[0].upper() in _RESERVED:
        stem = f"_{stem}"
    ext = ext[:10]
    # Filesystems limit *bytes*, which matters for Bangla and other non-Latin names.
    budget = max_length - len(ext.encode()) - 1
    stem = stem.encode()[:budget].decode(errors="ignore").rstrip(" .") or fallback
    return f"{stem}.{ext}" if ext else stem


def filename_from_url(url: str) -> str:
    return sanitize_filename(unquote(urlsplit(url).path).rstrip("/").rsplit("/", 1)[-1])


def with_extension(filename: str, fmt: str | None) -> str:
    """Make the extension agree with the real format, keeping equivalent spellings."""
    if not fmt:
        return filename
    known = {"jpg", "jpeg", "png", "webp", "gif", "svg", "avif"}
    stem, dot, ext = filename.rpartition(".")
    if dot and ext.lower() in known:
        same = ext.lower() == fmt or {ext.lower(), fmt} == {"jpg", "jpeg"}
        return filename if same else f"{stem}.{fmt}"
    return f"{filename}.{fmt}"


def zip_name(name: str) -> str:
    base = sanitize_filename(name, "website-images", 110)
    return base if base.lower().endswith(".zip") else f"{base}.zip"


def csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value
