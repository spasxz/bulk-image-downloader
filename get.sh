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
  local url="${IMGDL_PACKAGE:-https://github.com/spasxz/bulk-image-downloader/releases/latest/download/image-downloader-phone.zip}"
  local zip="$HOME/.image-downloader-phone.zip"
  echo "App নামানো হচ্ছে... / Downloading the app..."
  curl -fL --retry 3 -o "$zip" "$url"
  command -v unzip >/dev/null || { apt-get update; apt-get install -y unzip; }
  cd "$HOME"
  unzip -qo "$zip"
  rm -f "$zip"
  bash "$HOME/image-downloader/install.sh"
}
# apt must not read the rest of a piped script as its input
main </dev/null
