# CornFeed for FilmCraft

An animation library for [FilmCraft](https://github.com/storytold/filmcraft): browse animated
previews, click **In**, **Out**, **Loop** or **Apply to cut**, and the clips selected in FilmCraft
animate. Tweak timing, easing and settings in the **Edit** tab and FilmCraft updates as you drag.
Trim a clip and its animations stay glued to its edges.

![CornFeed next to a running FilmCraft](docs/images/corn-feed-with-filmcraft.png)

*The CornFeed panel driving a real FilmCraft 0.21.1 window over its agent link: the card is mid
"Spin" In, the Properties panel shows CornFeed's keyframes, and the whip transition sits on the cut.*

![CornFeed animations rendered by FilmCraft](docs/images/rendered-in-filmcraft.png)

*Frames rendered by FilmCraft itself, not by CornFeed.*

![CornFeed docked in EffectCraft](docs/images/corn-feed-in-effectcraft.png)

*CornFeed as a docked panel in EffectCraft 0.26 (Window › CornFeed.jsx): note the CF IN / CF OUT markers on the layer.*

**Built in:** about 70 animations and transitions, including Chroma Split (as a loop and as In / Out),
Chroma Zoom, Chroma Twirl, Chroma Glitch, Zoom & Twirl Chroma Split In / Out (with and without
Shake), Chroma Whips, Chroma Flash and nine Light Leak transitions (Warm, Golden, Rose, Cool, Film Burn,
Prism, Sunflare, Sweep, Soft) plus a Light Leak Drift loop. They use FilmCraft's own RGB Split, Twirl,
Light Leaks and ProcAmp effects, so they look the same in FilmCraft's viewer and export.

| | |
|---|---|
| **Works with** | FilmCraft 0.21+ on Linux (macOS and Windows paths are handled too); EffectCraft for After Effects files |
| **Needs** | Python 3.8+ (already on every Linux desktop). No other dependencies. |
| **Installs** | per user, no sudo, in about two seconds |

## Install

On any Mac or Linux machine (Steam Deck included), once:

```sh
curl -fsSL https://github.com/<you>/cornfeed/releases/latest/download/install.sh | sh
```

(`<you>` is the GitHub account `tools/github-setup.sh` published to; it prints the exact line.)
From an unzipped release folder, `./install.sh` does the same offline.

It installs per user, no sudo: the app in `~/.local/share/cornfeed`, `cornfeed` in `~/.local/bin`, an
app-menu entry (Linux) or `~/Applications/CornFeed.app` (Mac), CornFeed's presets in FilmCraft, and the
panel in EffectCraft (Window › CornFeed.jsx). Updates arrive by themselves: see docs/PUBLISHING.md.

Then, once, in FilmCraft: **Settings › AI Integrations › Let AI agents use this window**.

## How it plugs into FilmCraft

FilmCraft has no plug-in API yet (it's on its roadmap), so CornFeed uses everything FilmCraft
*does* open up, in two layers:

1. **Native presets, no panel needed.** Every animation is also a regular FilmCraft effect preset
   (Effects panel › Presets › CornFeed): `CF In · Slide Up`, `CF Out · Pop`, `CF Loop · Float`,
   `CF Cut · Whip Left (A out)` / `(B in)`. Each adds its own Transform effect, so In, Out and Loop
   stack on one clip and never touch the clip's own Motion settings.
2. **The CornFeed panel** (a small app window next to FilmCraft). It talks to the open FilmCraft
   window and does what presets can't: one combined animation baked exactly to each clip's
   length, live editing, trim-following, cut transitions on both clips at once, your own library.

Everything the panel does is a normal FilmCraft command, so **Ctrl+Z in FilmCraft undoes it**.

**Tools tab:** *Transition Shifter* (shift, stagger top→bottom or bottom→top, align to playhead,
butt clips one after another) and *Keyframe Wingman* (Easy Ease / Ease In / Ease Out / Auto Bezier /
Linear / Hold with an influence slider, applied to your own keyframes on the selected clips).

## CornFeed in EffectCraft (Window menu)

EffectCraft runs After Effects–style ScriptUI panels, so there CornFeed is a real docked panel:
**Window › CornFeed.jsx**. The installer puts it in EffectCraft's `Scripts/ScriptUI Panels` folder
(and refreshes it whenever packs change). It uses the same engine as the After Effects edition:

- animations are **live expressions**, timed by **CF IN / CF OUT layer markers**: drag a marker and
  the animation follows, no re-applying;
- settings sit in **Effect Controls** (`In | Slide Up | Distance`), so they keyframe like anything else;
- **Browse** with search, categories and a preview you scrub by moving the pointer across it;
  **In / Out / Loop**, per-letter **text animations**, and **transitions** (an adjustment layer at the
  current time);
- **Layer** tab: what's on the selected layers, set In/Out durations, remove, **bake to keyframes**;
- **Tools**: Keyframe Wingman, anchor point 3×3, sequence layers.

## Platforms

| | Linux (incl. Steam Deck) | macOS |
|---|---|---|
| FilmCraft panel + presets | yes (native or Flatpak) | yes |
| EffectCraft Window-menu panel | yes (native or Flatpak) | yes |
| Install | `./install.sh` (adds an app-menu entry) | `./install.sh` in Terminal (adds ~/Applications/CornFeed.app) |
| Needs | Python 3.8+ (built in) | Python 3 (`xcode-select --install` if `python3` asks) |

FilmCraft's own **Settings › Plugins** page is a placeholder in 0.21 (nothing reads "developer mode" yet;
plug-in hosting is gap G11 on FilmCraft's roadmap), so the FilmCraft side stays a companion panel plus
native presets until FilmCraft grows a plug-in API.

## Premiere → XML → FilmCraft (and back)

The panel writes animations into **Motion** and **Opacity** keyframes (plus named effects such as
Gaussian Blur), the parts of a clip that FilmCraft's Final Cut Pro 7 XML import and export carry.
CornFeed bakes the eased curve into linear keyframes on frames, so the motion is identical after
a round trip even though FCP7 XML can't store bezier handles. Items marked **XML ✓** in the browser
survive the round trip completely; the test suite checks it against a real FilmCraft build
(`tests/test_filmcraft.py`). Not XML-safe: non-uniform scale (FCP7 Basic Motion has one scale),
wipes and whip transitions (they use Linear Wipe / Offset), and the Chroma, Twirl and Light Leak
items (FCP7 XML has no equivalent of those effects).

## Your own stuff: After Effects projects, templates, Lottie, media

Drop files into `~/Documents/CornFeed Library` (or add folders in the Library tab):

| File | What CornFeed does |
|---|---|
| `.aep` `.aepx` | EffectCraft imports the project (with an exact report of anything it can't bring over), renders it to ProRes 4444 with alpha, CornFeed places it above the playhead |
| `.mogrt` `.aegraphic` `.aeproject` | unpacks the standard ZIP container, finds the After Effects project inside, then as above. Shows the template's name, thumbnail, preview movie and its editable fields |
| `.ectemplate` `.ecproj` | rendered by EffectCraft |
| Lottie `.json` `.lottie` | imported by EffectCraft, rendered |
| `.fcgt` | installed as a FilmCraft graphics template and added |
| `.prfpset`, FilmCraft preset `.json` | added to FilmCraft's presets |
| video, stills, audio | imported and placed |

**Check compatibility** runs EffectCraft's import as a dry run first, so you know before you wait.
Renders are cached; the second use is instant. Verified end to end with EffectCraft 0.26: an After
Effects project inside a `.mogrt` → `.aegraphic` → EffectCraft → ProRes 4444 with alpha → composited
on the FilmCraft timeline.

Template fields (the names and text a `.mogrt` exposes) are listed in the Library; editing them
before the render is the next feature on the list, since EffectCraft doesn't import After Effects'
Essential Graphics wiring yet.

About `.aegraphic` / Mister Horse–style template files: CornFeed opens them when they are plain
ZIP containers holding an After Effects project, which is how Adobe packs them. It refuses
encrypted or protected archives and never scans other apps' install folders. Use it with files
you made or are licensed to use.

## Updates

CornFeed updates itself and its packs from a **signed release channel** you control:

- each release publishes `channel-stable.json` plus an Ed25519 signature;
- every install has your public key built in and refuses anything not signed by you, then checks
  each file's size and SHA-256, then runs the new version's self-test **before** switching;
- versions install side by side with an atomic switch, so **Settings › Updates › Roll back**
  (or `cornfeed rollback`) is instant;
- packs update independently of the app, and the FilmCraft presets are rebuilt automatically.

Publishing is one command or one `git tag`: see [docs/PUBLISHING.md](docs/PUBLISHING.md).

## Command line

```sh
cornfeed                          # open the panel
cornfeed list slide               # find items
cornfeed apply slide-up --slot in --duration 0.4 --set distance=300
cornfeed transition whip-left --duration 0.5
cornfeed apply pop --project edit.fcproj --save      # edit a saved project without the GUI
cornfeed presets                  # rebuild the FilmCraft preset library
cornfeed library scan | check <name> | render <name> --out clip.mov
cornfeed pack install my-pack.zip | build my-pack/ | list
cornfeed update [--check] | rollback | doctor | uninstall [--purge]
```

## Make your own animations

A pack is a folder with a `manifest.json`. An animation is a few lines of math evaluated per frame;
the same pack works in CornFeed for After Effects/Premiere and for FilmCraft. See
[docs/PACKS.md](docs/PACKS.md) and the bundled `example-pack`.

## Honest limits

- FilmCraft can't host plug-ins yet, so the panel is its own window rather than a docked panel.
  When FilmCraft gains a plug-in API, the panel's service layer is ready to sit behind it.
- Per-character text animations (Typewriter, Fade by Letter…) need After Effects or EffectCraft;
  they are shown greyed out with that reason.
- After Effects files need EffectCraft installed. Anything EffectCraft's importer can't bring over
  is listed by the compatibility check and in its report, never silently dropped.
- CornFeed reads a clip's effects through FilmCraft's own preset commands. While it works, a
  scratch preset named "CornFeed (reading clip)" exists for a moment and is removed again.

## Development

```sh
python3 -m unittest discover tests                                  # 26 unit tests
FILMCRAFT_CLI=/path/to/filmcraft-cli python3 -m unittest tests.test_filmcraft      # 6 on a real FilmCraft
EFFECTCRAFT_CLI=/path/to/effectcraft-cli python3 -m unittest tests.test_effectcraft # 2 on a real EffectCraft
python3 -m cornfeed panel --headless --project demo.fcproj         # the panel on a windowless FilmCraft
python3 tools/build.py                                              # dist/cornfeed-<v>.pyz
```

Architecture notes: [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).
