# Working on Corn Feed (for ChatGPT / Codex and other AI helpers)

Corn Feed is Adam's personal animation library for ArtCraft's **FilmCraft** (video editor) and
**EffectCraft** (motion graphics), on macOS and Linux (Steam Deck included). Claude does the main
builds; other assistants help with **small, contained tasks**. Read this whole file first.

## Ground rules

1. **Small changes only**: a bug fix, a new animation in a pack, wording, a UI tweak, docs. Anything
   that touches the areas marked "Claude only" below: stop, describe the change in `HANDOFF.md`, and
   leave it for Claude.
2. **Run the tests before you hand anything back**: `python3 -m unittest discover tests`. All must pass.
   Never delete, skip or weaken a test to make it pass.
3. **Python 3.8+ standard library only.** No pip packages, no new dependencies, no build steps.
4. **No secrets in the repo.** The update-signing key lives only on Adam's computer
   (`~/.config/cornfeed-release/signing.key`) and as the GitHub secret `CORNFEED_SIGNING_KEY`. Never print,
   move, regenerate or commit it.
5. **Don't publish.** Releasing is Adam's call: he runs `./tools/publish.sh <version> "<notes>"` or the
   "release" workflow button on GitHub. You may prepare the change and the notes.
6. **Write down what you did** in `HANDOFF.md` (newest entry on top): date, what changed, which files,
   test result, anything unfinished. This is how Claude picks up where you left off.
7. Adam's style: direct, a little humor is fine, no em dashes, no corporate AI-speak. He's an expert
   video editor, not a programmer: explain git/GitHub steps plainly and do the legwork for him.

## Map

| Path | What it is | Who |
|---|---|---|
| `cornfeed/packs/*/manifest.json` | the animation packs (`cornfeed.pack/1`, see `docs/PACKS.md`) | anyone |
| `cornfeed/ui/` | the panel web UI (`index.html`, `app.js`, `app.css`), no frameworks | anyone, carefully |
| `docs/`, `README.md`, `QUICKSTART.txt`, `CHANGELOG.md` | documentation | anyone |
| `cornfeed/formulas.py`, `easing.py`, `bake.py`, `fcpreset.py`, `compile.py` | animation math and FilmCraft keyframe baking | Claude only |
| `cornfeed/link.py`, `fc.py`, `service.py`, `server.py` | talking to FilmCraft (agent link handshake), the panel service and its API | Claude only |
| `cornfeed/updater.py`, `ed25519.py`, `install.py`, `install.sh`, `tools/*`, `.github/workflows/*` | installer, signed updates, releases | Claude only |
| `cornfeed/hosts/ae/*` | the After Effects engine (also runs inside EffectCraft) | Claude only |
| `cornfeed/hosts/effectcraft/panel.jsx`, `ecpanel.py` | the EffectCraft Window-menu panel (ScriptUI) | Claude only (small text tweaks OK) |
| `cornfeed/library.py`, `containers.py`, `effectcraft.py` | the user's own files: .aep/.mogrt/.aegraphic via EffectCraft | Claude only |
| `tests/` | `test_core.py` runs everywhere; `test_filmcraft.py` / `test_effectcraft.py` need the real apps' CLIs | add tests, don't weaken them |

How it fits together: `docs/HOW_IT_WORKS.md`. Publishing: `docs/PUBLISHING.md`.

## Commands

```sh
python3 -m unittest discover tests           # must pass
python3 -m cornfeed list                     # the catalog (checks packs load)
python3 -m cornfeed panel --no-window        # run the panel from source; prints its URL
python3 tools/build.py                       # dist/ (local build, no update key)
python3 -m cornfeed doctor                   # what's installed where
```

## Good small tasks (examples)

- **Add an animation**: copy an item in `cornfeed/packs/starter/manifest.json`, give it a new `id`,
  name, category and formulas. Formula variables: `a` (1 = away, 0 = at rest), `dir` (+1 in, -1 out),
  `t`, `c.<control>`, `cw`/`ch`. Then `python3 -m cornfeed list <name>` and the tests. Bump the pack's
  `version` (e.g. 1.0.0 to 1.1.0) so installs pick it up.
- **Fix wording** in the UI (`cornfeed/ui/app.js`) or docs.
- **Write release notes** for Adam to paste into the release workflow.

## Known quirks (don't "fix" these)

- EffectCraft numbers some effect match names by position and counts text-selector popups from 0;
  `hosts/ae/ae.jsx` works around both (`ae_effectParam`, `ae_popupBase`).
- FilmCraft has no plug-in API yet (its Preferences > Plugins page is a placeholder). FilmCraft support is
  a companion panel plus native presets; that's on purpose.
- Flatpak apps (Steam Deck) keep data under `~/.var/app/ai.storyteller.<app>/`; `cornfeed/paths.py`
  handles it.
