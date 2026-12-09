# Handoff log

Newest first. Every assistant (Claude, ChatGPT, Codex) adds an entry when it finishes a session:
date, who, what changed (files), tests run and results, what's unfinished or needs Claude.

## 2026-12-09 (Claude): 0.5.0 prep, Chroma + Light Leak items, one-word name

- New bake channels `chroma`/`chromaAngle`/`chromaMode`, `twirl`/`twirlRadius`, `leak`, `brightness`
  (bake.py, fcpreset.py, fc.py OWN_EFFECTS). FilmCraft effects: rgb_split, twirl, light_leaks, proc_amp.
  A light leak's look is the item's `"leak"` object (`bake.leak_style`), documented in docs/PACKS.md.
- 23 new starter items (pack 1.1.0): categories Chroma and Light Leaks. Checked by rendering in real
  FilmCraft (debug build of 56ef234) and EffectCraft (431d3f0).
- EffectCraft/AE engine (exprgen.js `extraFxOps`): Twirl, 3D Glasses (chroma, linear only), 4-Color
  Gradient in Screen mode (light leak), Brightness & Contrast. ae.jsx `ae_effectParam` takes a group path
  `g` because EffectCraft nests 4-Color Gradient's points/colours. The AE (not EffectCraft) leak mapping
  is untested.
- Renamed "Corn Feed" to "CornFeed" everywhere users see it. cornfeed/migrate.py moves old installs:
  Library + Renders folders, Corn Feed.app -> CornFeed.app, desktop entry, old FilmCraft preset folder.
  The internal macOS data folder (~/Library/Application Support/Corn Feed) keeps its name on purpose.
  AE/EC effect names are now "CornFeed | ..."; the old names are still recognised (LEGACY_FX, AE_HEADERS).
- version.py and CHANGELOG.md not touched: the release workflow bumps both from its inputs.
- Tests: core 40 OK; FilmCraft 7 OK; EffectCraft 3 OK.

## 2026-12-09 (Claude): Mac certificate fix

- `tools/github-setup.sh` downloads the GitHub CLI with curl instead of Python. The python.org Python
  for macOS ships without CA certificates, so Python's HTTPS failed with CERTIFICATE_VERIFY_FAILED.
- `cornfeed/updater.py`: `_ssl_context()` falls back to certifi or the macOS system roots
  (exported with `security`, cached as `macos-roots.pem`) when Python's own store is empty, so
  update checks work on those Macs too.
- Tests: all pass.

## 2026-12-09 · Claude

- 0.4.x: GitHub-based releases and signed self-updates (Mac + Linux), one-line installer, `CornFeed.jsx`
  EffectCraft panel as a release asset, `cornfeed effectcraft` command, update banner + restart in the panel,
  panel/presets refreshed automatically after updates, this handoff setup.
- Files: `.github/workflows/release.yml`, `tools/github-setup.sh`, `tools/publish.sh`, `tools/bump.py`,
  `tools/build.py`, `install.sh`, `cornfeed/updater.py`, `cornfeed/server.py`, `cornfeed/service.py`,
  `cornfeed/ecpanel.py`, `cornfeed/ui/*`, `AGENTS.md`, `HANDOFF.md`, docs.
- Tests: 30 core tests pass; 6 FilmCraft + 3 EffectCraft integration tests pass against real builds
  (FilmCraft 0.21.1, EffectCraft 0.26.0). Python 3.8 and 3.13.
- Next (Claude): make installing into EffectCraft even easier (Adam's priority 2): ideas in
  `docs/ROADMAP.md`. Not yet tested on a real Mac.
