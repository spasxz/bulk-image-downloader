#!/data/data/com.termux/files/usr/bin/bash
# Installs the app in Termux. Safe to run again: scans and ZIP files are kept.
set -euo pipefail
say() { printf '\n\033[1;33m%s\033[0m\n' "$*"; }
fail() { printf '\n\033[1;31m%s\033[0m\n' "$*"; exit 1; }

case "${PREFIX:-}" in
  *com.termux*) ;;
  *) fail "এই script শুধু Termux app-এর ভেতরে চলে।
This script only runs inside Termux." ;;
esac
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$HERE"
[ -d "$APP/backend" ] || APP="$(dirname "$HERE")"
FILES="$HERE"
[ -f "$FILES/requirements.txt" ] || FILES="$HERE/termux"
cd "$APP"

say "ধাপ ১/৩: Termux package নামানো হচ্ছে...
Installing Termux packages..."
export DEBIAN_FRONTEND=noninteractive
APT="apt-get -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
apt-get update || fail "Internet সংযোগ দেখুন। তারপর termux-change-repo দিয়ে অন্য mirror বেছে আবার চেষ্টা করুন।
Check your internet, pick another mirror with termux-change-repo, and try again."
# Partial upgrades break Termux libraries, so upgrade everything first.
$APT full-upgrade
$APT install python python-pip python-pillow python-lxml

say "ধাপ ২/৩: App-এর Python অংশ বসানো হচ্ছে...
Installing Python packages..."
rm -rf .venv
python -m venv --system-site-packages .venv
PIP=".venv/bin/python -m pip --disable-pip-version-check"
if ! $PIP install --only-binary=:all: --find-links "$FILES/wheels" -r "$FILES/requirements.txt"; then
  say "এই ফোনের জন্য তৈরি package নেই, তাই ফোনেই build হচ্ছে। ১০ থেকে ৪০ মিনিট লাগতে পারে...
No ready-made package for this phone; building it now (10 to 40 minutes)..."
  $APT install rust binutils clang maturin
  ANDROID_API_LEVEL="$(getprop ro.build.version.sdk)"
  export ANDROID_API_LEVEL
  $PIP install --find-links "$FILES/wheels" -r "$FILES/requirements.txt"
fi

say "ধাপ ৩/৩: যাচাই ও shortcut...
Checking..."
(cd backend && "$APP/.venv/bin/python" -c "import app.main") || fail "Install সম্পূর্ণ হয়নি। উপরের error-সহ GitHub-এ issue খুলুন।
The install did not finish. Please open a GitHub issue with the error above."
cat > "$PREFIX/bin/imgdl" <<EOF
#!$PREFIX/bin/bash
exec bash "$FILES/imgdl.sh" "\$@"
EOF
chmod 700 "$PREFIX/bin/imgdl"

say "Install শেষ! App চালাতে লিখুন:  imgdl
Installed! To start the app, type:  imgdl"
