"""ZIP writing helpers. Everything streams through disk; nothing is held in memory."""

from __future__ import annotations

import csv
import shutil
import zipfile
from collections.abc import Iterable
from pathlib import Path

from app.crawler.categorize import FOLDERS
from app.utils.text import csv_safe, sanitize_filename

ROOT = "website-images"
MANIFEST = f"{ROOT}/manifest.csv"
_COPY_CHUNK = 1024 * 1024
MANIFEST_COLUMNS = (
    "archive_path",
    "original_filename",
    "source_url",
    "source_page",
    "alt_text",
    "category",
    "format",
    "width",
    "height",
    "size_bytes",
    "sha256",
    "is_duplicate",
    "download_status",
    "error",
)


class NameAllocator:
    """Unique archive paths, compared case-insensitively for Windows and macOS."""

    def __init__(self, organize: bool, taken: Iterable[str] = ()):
        self._organize = organize
        self._taken = {path.lower() for path in taken}
        self._next: dict[str, int] = {}

    def allocate(self, category: str, filename: str) -> str:
        folder = f"{ROOT}/{FOLDERS.get(category, 'Other')}" if self._organize else ROOT
        safe = sanitize_filename(filename)
        path = f"{folder}/{safe}"
        stem, dot, ext = safe.rpartition(".")
        if not dot:
            stem, ext = safe, ""
        number = self._next.get(path.lower(), 2)
        candidate = path
        while candidate.lower() in self._taken or candidate == MANIFEST:
            candidate = f"{folder}/{stem} ({number}){dot}{ext}"
            number += 1
        self._next[path.lower()] = number
        self._taken.add(candidate.lower())
        return candidate


def open_archive(path: Path) -> zipfile.ZipFile:
    return zipfile.ZipFile(path, "w", zipfile.ZIP_STORED, allowZip64=True)


def copy_entries(old: Path, archive: zipfile.ZipFile) -> set[str]:
    """Carry finished images over from a previous archive, leaving its manifest behind."""
    copied = set()
    with zipfile.ZipFile(old) as source:
        for info in source.infolist():
            if info.filename == MANIFEST:
                continue
            target = zipfile.ZipInfo(info.filename, info.date_time)
            target.compress_type = info.compress_type
            target.external_attr = info.external_attr
            target.file_size = info.file_size
            with source.open(info) as reader, archive.open(target, "w") as writer:
                shutil.copyfileobj(reader, writer, _COPY_CHUNK)
            copied.add(info.filename)
    return copied


def add_file(archive: zipfile.ZipFile, path: Path, name: str) -> None:
    # Photos are already compressed; only SVG and CSV text benefits from deflate.
    text = name.lower().endswith((".svg", ".csv"))
    archive.write(path, name, zipfile.ZIP_DEFLATED if text else zipfile.ZIP_STORED)


def write_manifest(archive: zipfile.ZipFile, rows: Iterable[dict], scratch: Path) -> None:
    with scratch.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, MANIFEST_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: csv_safe(v) for k, v in row.items()})
    add_file(archive, scratch, MANIFEST)
