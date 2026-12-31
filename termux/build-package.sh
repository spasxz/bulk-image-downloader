#!/usr/bin/env bash
# Maintainers only: builds image-downloader-phone.zip (needs Node.js, pip and Python).
#   bash termux/build-package.sh [output folder]
# termux/wheels holds pydantic-core compiled for Android, which PyPI does not publish. It was
# cross-compiled in Termux with: maturin build --release --target aarch64-linux-android
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mkdir -p "${1:-$ROOT/dist}" && cd "${1:-$ROOT/dist}" && pwd)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
APP="$STAGE/image-downloader"
mkdir -p "$APP/backend" "$APP/wheels"

(cd "$ROOT/frontend" && { [ -d node_modules ] || npm ci; } && npm run build:static)
cp -r "$ROOT/frontend/out" "$APP/backend/web"
cp -r "$ROOT/backend/app" "$ROOT/backend/migrations" "$APP/backend/"
cp "$ROOT"/termux/{install.sh,imgdl.sh,requirements.txt,README.md} "$APP/"
cp "$ROOT"/termux/wheels/*.whl "$APP/wheels/"
python3 -m pip download -q --only-binary=:all: --python-version 3.14 --implementation cp \
  --abi cp314 --platform android_24_arm64_v8a --platform any \
  --find-links "$ROOT/termux/wheels" -r "$ROOT/termux/requirements.txt" -d "$APP/wheels"
find "$APP" -name __pycache__ -prune -exec rm -rf {} +
rm -f "$OUT/image-downloader-phone.zip"
python3 -m zipfile -c "$OUT/image-downloader-phone.zip" "$APP"
echo "$OUT/image-downloader-phone.zip"
