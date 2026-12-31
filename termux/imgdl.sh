#!/data/data/com.termux/files/usr/bin/bash
#   imgdl      start the app and open it in the browser
#   imgdl js   add Chromium for JavaScript-only websites (large, optional)
#   imgdl update   install the latest version; scans and ZIP files are kept
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$HERE"
[ -d "$APP/backend" ] || APP="$(dirname "$HERE")"
PORT="${PORT:-8080}"
URL="http://localhost:$PORT"

if [ "${1:-}" = "js" ]; then
  echo "Chromium নামানো হচ্ছে (বড় download, Wi-Fi ভালো)... / Installing Chromium (about 350 MB)..."
  APT="apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
  apt-get update && $APT install x11-repo
  apt-get update && $APT install chromium python-playwright
  echo "হয়ে গেছে। এখন লিখুন: imgdl / Done. Now type: imgdl"
  exit 0
fi

if [ "${1:-}" = "update" ]; then
  # Not exec'd from a file inside the app, because the update replaces this script.
  script="$(curl -fsSL https://raw.githubusercontent.com/spasxz/bulk-image-downloader/main/get.sh)"
  exec bash -c "$script"
fi

PY="$APP/.venv/bin/python"
healthy() { "$PY" -c "import urllib.request as u; u.build_opener(u.ProxyHandler({})).open('http://127.0.0.1:$PORT/api/health', timeout=2)" 2>/dev/null; }
open_app() { command -v termux-open-url >/dev/null && termux-open-url "$URL" || true; }
if healthy; then
  echo "App আগে থেকেই চলছে: $URL / Already running."
  open_app
  exit 0
fi

export DATA_DIR="${DATA_DIR:-$HOME/image-downloader-data}"
# Kinder to a phone's memory than the server defaults
export MAX_CONCURRENT_SCANS="${MAX_CONCURRENT_SCANS:-1}"
export MAX_CONCURRENT_DOWNLOADS="${MAX_CONCURRENT_DOWNLOADS:-1}"
export MAX_CONCURRENT_RENDERS="${MAX_CONCURRENT_RENDERS:-1}"
export RENDERING_ENABLED=false
if command -v chromium-browser >/dev/null && "$PY" -c "import playwright" 2>/dev/null; then
  export RENDERING_ENABLED=true CHROMIUM_EXECUTABLE="$PREFIX/bin/chromium-browser"
fi

# Keeps Android from putting the app to sleep during a scan
command -v termux-wake-lock >/dev/null && (termux-wake-lock || true) &
SERVER=""
finish() {
  [ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null && wait "$SERVER" 2>/dev/null
  command -v termux-wake-unlock >/dev/null && (termux-wake-unlock || true)
  echo "App বন্ধ হয়েছে। / Stopped."
}
trap finish EXIT
trap 'exit 0' INT TERM

mkdir -p "$DATA_DIR"
cd "$APP/backend"
"$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --no-access-log --log-level warning &
SERVER=$!
for _ in $(seq 60); do
  healthy && break
  kill -0 "$SERVER" 2>/dev/null || { echo "App চালু হয়নি, উপরের error দেখুন। / The app did not start; see the error above."; exit 1; }
  sleep 1
done
echo
echo "App চলছে:  $URL / The app is running."
echo "Browser নিজে না খুললে Chrome-এ এই ঠিকানা লিখুন। / If the browser does not open, enter that address in Chrome."
echo "বন্ধ করতে এখানে CTRL ও C চাপুন। Termux বন্ধ করবেন না। / Press CTRL and C here to stop. Keep Termux open."
open_app
wait "$SERVER"
