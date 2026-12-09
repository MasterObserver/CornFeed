#!/bin/sh
# Corn Feed (FilmCraft + EffectCraft) - installer for macOS and Linux.
#
#   ./install.sh                     install the cornfeed-*.pyz next to this script
#   ./install.sh https://…/releases/latest/download/          download, verify (SHA256SUMS), install
#   curl -fsSL <release>/install.sh | sh                        same, from the release this script came with
#
# Installs for the current user only (no sudo): ~/.local/share/cornfeed, ~/.local/bin/cornfeed, an app
# menu entry, and Corn Feed's presets into FilmCraft's Effect Presets folder.
set -eu

need() { command -v "$1" >/dev/null 2>&1; }
say() { printf '%s\n' "$*"; }

PY="${CORNFEED_PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3 python; do
    if need "$c" && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then PY="$c"; break; fi
  done
fi
if [ -z "$PY" ]; then
  if [ "$(uname -s)" = "Darwin" ]; then say "Corn Feed needs Python 3. Run: xcode-select --install   (then run this again)";
  else say "Corn Feed needs Python 3.8 or newer (python3). Install it with your package manager first."; fi
  exit 1
fi

HERE=$(cd "$(dirname "$0")" 2>/dev/null && pwd || pwd)
RELEASE_BASE="@@RELEASE_BASE@@"
case "$RELEASE_BASE" in @@*) RELEASE_BASE="";; esac
BASE="${1:-${CORNFEED_URL:-}}"
# piped from the web (no build next to us): use the release this script was published with
if [ -z "$BASE" ] && ! ls "$HERE"/cornfeed-*.pyz >/dev/null 2>&1; then BASE="$RELEASE_BASE"; fi
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

if [ -z "$BASE" ]; then
  PYZ=$(ls "$HERE"/cornfeed-*.pyz 2>/dev/null | sort | tail -n 1 || true)
  [ -n "$PYZ" ] || { say "No cornfeed-*.pyz next to this script. Pass the release URL instead: ./install.sh https://…/download/"; exit 1; }
  if [ -f "$HERE/SHA256SUMS" ]; then
    if need sha256sum; then SUM="sha256sum"; elif need shasum; then SUM="shasum -a 256"; else SUM=""; fi
    if [ -n "$SUM" ]; then
      (cd "$HERE" && grep " $(basename "$PYZ")\$" SHA256SUMS | $SUM -c - >/dev/null) || { say "Checksum mismatch for $(basename "$PYZ"); not installing."; exit 1; }
    fi
  fi
else
  case "$BASE" in https://*) ;; *) say "Use an https:// URL."; exit 1;; esac
  BASE="${BASE%/}/"
  if need curl; then GET="curl -fsSL -o"; elif need wget; then GET="wget -qO"; else say "Need curl or wget."; exit 1; fi
  $GET "$TMP/SHA256SUMS" "${BASE}SHA256SUMS"
  NAME=$(grep -o 'cornfeed-[^ ]*\.pyz' "$TMP/SHA256SUMS" | sort -V 2>/dev/null | tail -n 1)
  [ -n "$NAME" ] || NAME=$(grep -o 'cornfeed-[^ ]*\.pyz' "$TMP/SHA256SUMS" | tail -n 1)
  [ -n "$NAME" ] || { say "The release lists no cornfeed .pyz"; exit 1; }
  $GET "$TMP/$NAME" "${BASE}${NAME}"
  if need sha256sum; then
    (cd "$TMP" && grep " $NAME\$" SHA256SUMS | sha256sum -c - >/dev/null) || { say "Checksum mismatch; not installing."; exit 1; }
  elif need shasum; then
    (cd "$TMP" && grep " $NAME\$" SHA256SUMS | shasum -a 256 -c - >/dev/null) || { say "Checksum mismatch; not installing."; exit 1; }
  else
    say "No sha256 tool found; skipping the checksum (the app's own updates are still signed)."
  fi
  PYZ="$TMP/$NAME"
fi

say "Installing $(basename "$PYZ")…"
"$PY" "$PYZ" install --from "$PYZ"
say ""
say "Done. Start Corn Feed from your app menu or run: cornfeed"
say "FilmCraft: turn on Settings › AI Integrations › Let AI agents use this window so the panel can drive it."
say "EffectCraft: Window › CornFeed.jsx (restart EffectCraft if it was open)."
