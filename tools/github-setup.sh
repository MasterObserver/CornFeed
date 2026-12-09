#!/bin/sh
# One-time setup: puts Corn Feed on your GitHub account and publishes the first signed release.
#
#   cd cornfeed && ./tools/github-setup.sh            (macOS or Linux, including Steam Deck)
#
# What it does, step by step (it explains each one as it goes):
#   1. makes sure git and the GitHub CLI (gh) are available (downloads gh into ~/.local/bin if needed)
#   2. signs you in to GitHub in your browser (once)
#   3. creates the public repository <you>/cornfeed and uploads the code
#   4. creates the update-signing key (kept on this computer) and gives the private half to GitHub
#      as a secret so the release workflow can sign updates
#   5. runs the release workflow, which builds and publishes Corn Feed on GitHub Releases
#   6. prints the one line that installs Corn Feed on any Mac or Linux machine
#
# Safe to run again: every step checks what's already done.
set -eu

REPO_NAME="${CORNFEED_REPO_NAME:-cornfeed}"
FIRST_VERSION="${CORNFEED_FIRST_VERSION:-}"
KEY="${CORNFEED_SIGNING_KEY_FILE:-$HOME/.config/cornfeed-release/signing.key}"
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
export PATH="$HOME/.local/bin:$PATH"

step() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }
say() { printf '    %s\n' "$*"; }
die() { printf '\n\033[1;31mStopped: %s\033[0m\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1; }

PY=""
for c in python3 python; do
  if need "$c" && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
[ -n "$PY" ] || die "Python 3.8+ is needed (macOS: run 'xcode-select --install')."

# ------------------------------------------------------------------ 1. tools
step "Checking git and the GitHub CLI"
need git || die "git is missing. macOS: run 'xcode-select --install'. Linux: install git with your package manager."
say "git: $(git --version)"
if ! need gh; then
  say "GitHub CLI not found; downloading it into ~/.local/bin (no admin rights needed)…"
  mkdir -p "$HOME/.local/bin"
  # curl (not Python) does the downloading: it uses the system's certificates, which the
  # python.org installer for macOS doesn't set up by default.
  ghtmp="$(mktemp -d)"
  curl -fsSL "https://api.github.com/repos/cli/cli/releases/latest" -o "$ghtmp/rel.json" \
    || die "couldn't reach GitHub to download its command-line tool. Check your internet connection."
  ghurl="$("$PY" - "$ghtmp/rel.json" <<'PYEOF'
import json, platform, sys
rel = json.load(open(sys.argv[1]))
system, machine = platform.system(), platform.machine().lower()
arch = "arm64" if machine in ("arm64", "aarch64") else "amd64"
want = ("macOS_universal.zip", "macOS_%s.zip" % arch) if system == "Darwin" else ("linux_%s.tar.gz" % arch,)
asset = next((a for w in want for a in rel["assets"] if a["name"].endswith(w)), None)
if not asset:
    sys.exit("no GitHub CLI download for %s/%s" % (system, machine))
print(asset["browser_download_url"])
PYEOF
)" || die "couldn't find a GitHub CLI download for this computer. Install it from https://cli.github.com and run this again."
  curl -fsSL "$ghurl" -o "$ghtmp/gh.pkg" || die "the GitHub CLI download failed. Run this again."
  "$PY" - "$ghtmp/gh.pkg" "$HOME/.local/bin" <<'PYEOF'
import os, sys, tarfile, zipfile
src, dest = sys.argv[1], sys.argv[2]
if zipfile.is_zipfile(src):
    z = zipfile.ZipFile(src)
    blob = z.read(next(n for n in z.namelist() if n.endswith("/bin/gh")))
else:
    t = tarfile.open(src)
    blob = t.extractfile(next(m for m in t.getmembers() if m.name.endswith("/bin/gh"))).read()
path = os.path.join(dest, "gh")
with open(path, "wb") as f:
    f.write(blob)
os.chmod(path, 0o755)
print("    installed the GitHub CLI")
PYEOF
  rm -rf "$ghtmp"
fi
need gh || die "the GitHub CLI didn't install. Install it from https://cli.github.com and run this again."
say "gh: $(gh --version | head -n 1)"

# ------------------------------------------------------------------ 2. sign in
step "Signing in to GitHub"
if gh auth status >/dev/null 2>&1; then
  say "already signed in"
else
  say "Your browser will open. Copy the one-time code gh shows here, paste it on the GitHub page, approve."
  gh auth login --hostname github.com --git-protocol https --web --scopes "repo,workflow"
fi
gh auth setup-git >/dev/null 2>&1 || true
OWNER=$(gh api user --jq .login)
UID_=$(gh api user --jq .id)
say "signed in as $OWNER"
SLUG="$OWNER/$REPO_NAME"

# ------------------------------------------------------------------ 3. repository
step "Putting the code in github.com/$SLUG"
if [ ! -d .git ]; then
  git init -q -b main 2>/dev/null || { git init -q && git checkout -q -b main; }
  say "started a git repository here"
fi
if [ -z "$(git config user.email || true)" ]; then
  git config user.name "$OWNER"
  git config user.email "$UID_+$OWNER@users.noreply.github.com"
  say "commits will be signed as $OWNER (your private GitHub no-reply address)"
fi
git add -A
if ! git diff --cached --quiet 2>/dev/null || ! git rev-parse -q --verify HEAD >/dev/null; then
  git commit -q -m "Corn Feed $("$PY" -c 'import cornfeed.version as v; print(v.VERSION)')" && say "saved the current code as a commit"
fi
if gh repo view "$SLUG" >/dev/null 2>&1; then
  say "repository already exists"
  git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$SLUG.git"
  git push -q -u origin HEAD:main
else
  gh repo create "$SLUG" --public --source . --remote origin --push \
    --description "Corn Feed: an animation library for ArtCraft FilmCraft and EffectCraft" >/dev/null
  say "created https://github.com/$SLUG and uploaded the code"
fi

# ------------------------------------------------------------------ 4. signing key
step "Update-signing key"
if [ -f "$KEY" ]; then
  say "using your existing key: $KEY"
else
  "$PY" tools/keygen.py "$KEY" | sed 's/^/    /'
fi
gh secret set CORNFEED_SIGNING_KEY --repo "$SLUG" < "$KEY"
say "GitHub now has the key as the secret CORNFEED_SIGNING_KEY (only the release workflow can read it)"
say "Back up $KEY (a password manager is perfect). Without it you can't sign updates for existing installs."

# ------------------------------------------------------------------ 5. first release
CUR=$("$PY" -c 'import cornfeed.version as v; print(v.VERSION)')
if gh release view --repo "$SLUG" >/dev/null 2>&1; then
  step "A release already exists; skipping the first release"
else
  if [ -z "$FIRST_VERSION" ]; then
    FIRST_VERSION=$("$PY" -c "v='$CUR'.split('.'); v[2]=str(int(v[2])+1); print('.'.join(v))")
  fi
  step "Publishing Corn Feed $FIRST_VERSION (GitHub builds and signs it; takes 2-4 minutes)"
  tries=0
  until gh workflow run release.yml --repo "$SLUG" -f version="$FIRST_VERSION" -f notes="First release from GitHub: signed automatic updates, one-line installer, CornFeed.jsx for EffectCraft." >/dev/null 2>&1; do
    tries=$((tries + 1)); [ $tries -lt 12 ] || die "GitHub didn't start the release workflow. Open https://github.com/$SLUG/actions and run 'release' by hand."
    sleep 5
  done
  sleep 8
  RUN=$(gh run list --repo "$SLUG" --workflow release.yml --limit 1 --json databaseId --jq '.[0].databaseId')
  gh run watch "$RUN" --repo "$SLUG" --exit-status >/dev/null 2>&1 || die "the release workflow failed. See https://github.com/$SLUG/actions (send the log to Claude)."
  git pull -q --ff-only origin main 2>/dev/null || true
  say "published https://github.com/$SLUG/releases/latest"
fi

# ------------------------------------------------------------------ 6. done
LINE="curl -fsSL https://github.com/$SLUG/releases/latest/download/install.sh | sh"
step "All set"
say "Install or reinstall Corn Feed on any Mac or Linux machine (Steam Deck included) with:"
printf '\n    %s\n\n' "$LINE"
say "From then on Corn Feed updates itself: it checks GitHub when it starts and offers the update."
say "To publish an update later:  ./tools/publish.sh 0.4.3 \"What changed\""
say "or on github.com/$SLUG: Actions > release > Run workflow."
printf '%s\n' "$LINE" > "$ROOT/.install-command"
if [ -t 0 ]; then
  printf '\n    Install the GitHub build on this computer now? [Y/n] '
  read -r ans || ans=n
  case "$ans" in n|N|no|No) ;; *) sh -c "$LINE" ;; esac
fi
