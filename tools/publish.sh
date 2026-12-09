#!/bin/sh
# Publish a Corn Feed update:   ./tools/publish.sh 0.4.3 "What changed"
#
# Uploads your local changes to GitHub, then runs the release workflow, which bumps the version,
# adds the changelog entry, builds, signs and publishes. Every installed Corn Feed offers the update
# the next time it starts (or right away from Settings > Updates > Check now).
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
export PATH="$HOME/.local/bin:$PATH"
[ $# -ge 1 ] || { echo "usage: ./tools/publish.sh <new version, e.g. 0.4.3> \"what changed\""; exit 2; }
VERSION="${1#v}"
NOTES="${2:-Fixes and improvements.}"
command -v gh >/dev/null 2>&1 || { echo "Run ./tools/github-setup.sh first."; exit 1; }
SLUG=$(gh repo view --json nameWithOwner --jq .nameWithOwner)

echo "==> Running the tests"
python3 -m unittest discover tests >/dev/null 2>&1 || { python3 -m unittest discover tests; echo "Tests failed; nothing was published."; exit 1; }

echo "==> Uploading your changes"
git add -A
git diff --cached --quiet || git commit -q -m "Prepare $VERSION: $NOTES"
git pull -q --rebase origin main
git push -q origin HEAD:main

echo "==> Publishing $VERSION (GitHub builds and signs it; 2-4 minutes)"
gh workflow run release.yml --repo "$SLUG" -f version="$VERSION" -f notes="$NOTES" >/dev/null
sleep 8
RUN=$(gh run list --repo "$SLUG" --workflow release.yml --limit 1 --json databaseId --jq '.[0].databaseId')
if gh run watch "$RUN" --repo "$SLUG" --exit-status >/dev/null 2>&1; then
  git pull -q --ff-only origin main || true
  echo "==> Published: https://github.com/$SLUG/releases/tag/v$VERSION"
else
  echo "The release failed: https://github.com/$SLUG/actions/runs/$RUN"
  exit 1
fi
