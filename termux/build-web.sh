#!/usr/bin/env bash
# Rebuilds termux/web, the ready-made interface that phones use, so they need no Node.js.
# Run it after changing frontend/ and commit the result.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/frontend"
[ -d node_modules ] || npm ci
npm run build:static
rm -rf "$ROOT/termux/web"
cp -r out "$ROOT/termux/web"
