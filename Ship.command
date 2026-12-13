#!/bin/sh
# ============================================================================
# CornFeed Ship
# Double-click this file to push your changes to GitHub and publish a release.
# It handles everything: installs tools if needed, authenticates, commits,
# pushes, builds, signs, and publishes. Safe to run repeatedly.
# ============================================================================
set -eu

cd "$HOME/cornfeed"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

RED='\033[1;31m'  GRN='\033[1;32m'  YEL='\033[1;33m'  RST='\033[0m'
step() { printf "\n${YEL}==> %s${RST}\n" "$*"; }
die()  { printf "\n${RED}Error: %s${RST}\n" "$*" >&2; printf "\nPress Enter to close."; read -r _; exit 1; }

# ---- 1. make sure gh is installed ----
if ! command -v gh >/dev/null 2>&1; then
    step "Installing GitHub CLI (one-time setup)"
    mkdir -p "$HOME/.local/bin"
    tmp=$(mktemp -d)
    curl -fsSL "https://api.github.com/repos/cli/cli/releases/latest" -o "$tmp/rel.json" \
        || die "Can't reach GitHub. Check your internet."
    url=$(python3 - "$tmp/rel.json" <<'PY'
import json, platform, sys
rel = json.load(open(sys.argv[1]))
want = "macOS_universal.zip"
asset = next((a for a in rel["assets"] if a["name"].endswith(want)), None)
if not asset: sys.exit("No macOS download found")
print(asset["browser_download_url"])
PY
    ) || die "Couldn't find a download for this Mac."
    curl -fsSL "$url" -o "$tmp/gh.zip" || die "Download failed."
    python3 -c "
import zipfile, os, sys
z = zipfile.ZipFile(sys.argv[1])
blob = z.read(next(n for n in z.namelist() if n.endswith('/bin/gh')))
path = os.path.join(sys.argv[2], 'gh')
open(path, 'wb').write(blob)
os.chmod(path, 0o755)
" "$tmp/gh.zip" "$HOME/.local/bin"
    rm -rf "$tmp"
    command -v gh >/dev/null 2>&1 || die "gh install failed. Install it from https://cli.github.com"
    printf "    ${GRN}Installed.${RST}\n"
fi

# ---- 2. make sure we're logged in ----
if ! gh auth status >/dev/null 2>&1; then
    step "Signing in to GitHub (one-time setup)"
    echo "    Your browser will open. Copy the code shown here, paste it on GitHub, and approve."
    gh auth login --hostname github.com --git-protocol https --web --scopes "repo,workflow"
    gh auth setup-git >/dev/null 2>&1 || true
fi

# ---- 3. figure out the version ----
CUR=$(python3 -c 'import cornfeed.version as v; print(v.VERSION)')
# auto-bump: increment the minor version
NEXT=$(python3 -c "
parts = '$CUR'.split('.')
parts[1] = str(int(parts[1]) + 1)
parts[2] = '0'
print('.'.join(parts))
")

step "Current version: $CUR"
printf "    Next version will be: ${GRN}$NEXT${RST}\n"
printf "\n    Release notes (one line, or press Enter for default):\n    > "
read -r NOTES
[ -z "$NOTES" ] && NOTES="Bug fixes and improvements."

# ---- 4. run tests ----
step "Running tests"
python3 -m unittest discover tests >/dev/null 2>&1 || {
    python3 -m unittest discover tests
    die "Tests failed. Fix them first."
}
printf "    ${GRN}All tests pass.${RST}\n"

# ---- 5. commit and push ----
step "Pushing to GitHub"
git add -A
git diff --cached --quiet 2>/dev/null || git commit -q -m "Prepare $NEXT: $NOTES"
git pull -q --rebase origin main 2>/dev/null || true
git push -q origin HEAD:main || die "Push failed. Check your internet and GitHub access."
printf "    ${GRN}Code is on GitHub.${RST}\n"

# ---- 6. trigger the release ----
step "Publishing CornFeed $NEXT"
echo "    GitHub is building, signing, and publishing. This takes 2-4 minutes..."
SLUG=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
gh workflow run release.yml --repo "$SLUG" -f version="$NEXT" -f notes="$NOTES" >/dev/null \
    || die "Couldn't start the release. Run it manually: github.com/$SLUG/actions"
sleep 8
RUN=$(gh run list --repo "$SLUG" --workflow release.yml --limit 1 --json databaseId --jq '.[0].databaseId')
if gh run watch "$RUN" --repo "$SLUG" --exit-status >/dev/null 2>&1; then
    git pull -q --ff-only origin main 2>/dev/null || true
    printf "\n${GRN}==> CornFeed $NEXT is live!${RST}\n"
    echo "    https://github.com/$SLUG/releases/tag/v$NEXT"
    echo ""
    echo "    Every running CornFeed will pick it up on next launch."
else
    printf "\n${RED}Release failed.${RST} Check: https://github.com/$SLUG/actions/runs/$RUN\n"
fi

printf "\nPress Enter to close."
read -r _
