#!/data/data/com.termux/files/usr/bin/bash
# Installs or updates the app in Termux:
#   curl -fsSL https://raw.githubusercontent.com/spasxz/bulk-image-downloader/main/get.sh | bash
set -euo pipefail

# In a function so that bash reads the whole file before anything runs.
main() {
  case "${PREFIX:-}" in
    *com.termux*) ;;
    *) echo "এই installer শুধু Termux-এর জন্য। / This installer is for Termux only."; exit 1 ;;
  esac
  local url="${IMGDL_SOURCE:-https://github.com/spasxz/bulk-image-downloader/archive/refs/heads/main.tar.gz}"
  local app="$HOME/image-downloader" new="$HOME/.image-downloader-new"
  echo "App নামানো হচ্ছে... / Downloading the app..."
  rm -rf "$new"
  mkdir -p "$new"
  curl -fL --retry 3 -o "$new/source.tar.gz" "$url"
  tar xzf "$new/source.tar.gz" -C "$new" --strip-components=1
  rm "$new/source.tar.gz"
  # Program files only; scans and ZIP files live in ~/image-downloader-data
  rm -rf "$app"
  mv "$new" "$app"
  bash "$app/termux/install.sh"
}
# apt must not read the rest of a piped script as its input
main </dev/null
