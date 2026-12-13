# Changelog

## 0.8.0

- Bug fixes and improvements.

## 0.6.0

- Bug fixes and improvements.

## 0.5.0

- Chroma Split effects, Zoom & Twirl Chroma Split transitions, nine light leak transitions, one-word CornFeed name

## 0.4.1

- First release from GitHub: signed automatic updates, one-line installer, CornFeed.jsx for EffectCraft.

## 0.4.0 "Cob"

- **Corn Feed inside EffectCraft**: a dockable panel in EffectCraft's Window menu (Window > Corn Feed.jsx),
  installed automatically. Browse with a scrubbable preview, In / Out / Loop / text animations and
  transitions as live expressions timed by CF IN / CF OUT markers, a Layer tab (durations, remove, bake to
  keyframes) and Tools (Keyframe Wingman, anchor point, sequence layers). Same engine as the After Effects
  edition, tested in EffectCraft 0.26.
- Works around two EffectCraft scripting differences (Transform parameter match names, 0-based text
  selector popups) so the AE engine behaves the same there.
- macOS: `install.sh` also makes ~/Applications/Corn Feed.app; the panel opens as a Chrome/Edge/Brave app
  window when one is installed; EffectCraft and FilmCraft paths and their bundled CLIs are found.
- Flatpak installs of FilmCraft and EffectCraft (Steam Deck): data folders and `flatpak run --command=…`
  CLIs are found; renders go to ~/Videos/Corn Feed Renders, which sandboxed EffectCraft can write.
- One panel service per user: launching again reopens the running one; it quits by itself two minutes
  after its window closes.

## 0.3.0 "Kernel" (FilmCraft edition)

First release for FilmCraft on Linux.

- Panel with Browse (live previews of the exact curves FilmCraft receives), Edit (duration, easing and
  settings per In / Out / Loop, applied live), Library, Tools and Settings.
- Applies through FilmCraft's agent link with challenge sign-in; every change is a regular FilmCraft command (Ctrl+Z undoes it).
- Bakes animations into the fewest frame-exact keyframes; keeps a clip's own position and scale.
- Follows trims: animations re-bake when a managed clip changes length.
- Cut transitions on both clips at once; whips wrap with Offset instead of showing black edges.
- Transition Shifter: shift, stagger, align to playhead, sequence.
- Keyframe Wingman: Easy Ease / Ease In / Ease Out / Auto Bezier / Linear / Hold with influence, on your own keys.
- Every animation also installed as native FilmCraft presets (CF In / Out / Loop / Cut).
- XML-safe by design: Motion/Opacity keyframes survive FCP7 XML export and import (tested on FilmCraft 0.21.1).
- Library: `.aep`, `.mogrt`, `.aegraphic`, `.ectemplate`, `.ecproj`, Lottie through EffectCraft;
  `.fcgt`, `.prfpset` and media directly. Compatibility check before rendering; renders cached.
- Signed updates (Ed25519) for the app and packs, side-by-side versions, self-test before switching,
  one-click rollback. Release tooling and GitHub workflow included.
- Command line for everything, including headless edits of saved projects.
