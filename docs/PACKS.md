# Packs (`cornfeed.pack/1`)

A pack is a folder with a `manifest.json`. Put it in `~/.local/share/cornfeed/packs/` (or install a
zip with `cornfeed pack install`). The same manifest is read by CornFeed for After Effects /
Premiere and for FilmCraft.

```json
{
  "schema": "cornfeed.pack/1",
  "id": "me.moves",
  "name": "My Moves",
  "version": "1.0.0",
  "author": "Me",
  "minAppVersion": "0.3.0",
  "hosts": ["aeft", "ppro", "filmcraft"],
  "categories": [{ "id": "moves", "name": "Moves" }],
  "items": [
    {
      "id": "hop",
      "type": "animation",
      "name": "Hop",
      "category": "moves",
      "slots": ["in", "out"],
      "duration": 0.7,
      "easing": "back",
      "controls": [
        { "key": "height", "name": "Hop Height", "type": "slider", "default": 120, "min": 0, "max": 2000 },
        { "key": "squash", "name": "Squash", "type": "checkbox", "default": true }
      ],
      "formulas": {
        "position": "[0, c.height * a * dir]",
        "scale": "c.squash ? [1 + 0.25*a, 1 - 0.25*a] : 1",
        "opacity": "a > 0.95 ? 0 : 1"
      }
    }
  ]
}
```

## Item types

| type | in FilmCraft |
|---|---|
| `animation` | In / Out / Loop, baked into keyframes |
| `transition` | both sides of a cut |
| `text-animation` | shown, but needs After Effects or EffectCraft |
| `audio` `video` `image` `sequence` | imported and placed (`"file": "relative/path"`) |
| `ae-comp` `mogrt` `aegraphic` `ectemplate` `ecproj` `lottie` | rendered through EffectCraft, then placed |
| `fcgt` | installed as a FilmCraft graphics template |
| `prfpset` | added to FilmCraft's presets |

A preview image or movie can be given as `"preview"` or dropped in `previews/<item id>.<png|jpg|mp4…>`.

## Formulas

Formulas are small JavaScript-style expressions evaluated every frame (numbers, arrays, `+ - * / %`,
comparisons, `&& || !`, `?:`, `Math.*`). They are parsed by a safe evaluator, never executed as code.

| name | meaning |
|---|---|
| `a` | In/Out amount: 1 = fully "away", 0 = at rest (eased) |
| `dir` | +1 for In, −1 for Out |
| `t` | seconds since the clip started (Loop) |
| `k`, `s`, `h` | transitions: amount, signed amount, half (0 = outgoing clip, 1 = incoming) |
| `c.<key>` | control values |
| `cw`, `ch` | sequence width / height |
| `nz(x)` | smooth noise in −1…1 |

| formula key | combines | lands on (panel / preset bin) |
|---|---|---|
| `position` `[x, y]` | added, pixels | Motion Position / Transform Position |
| `scale` `n` or `[x, y]` | multiplied | Motion Scale / Transform Scale |
| `rotation` | added, degrees | Rotation |
| `opacity` 0…1 | multiplied | Opacity |
| `blur` | added, pixels | Gaussian Blur |
| `dblur`, `dblurAngle` | added | Directional Blur |
| `wipe` 0…100, `wipeAngle`, `wipeFeather` | strongest wins | Linear Wipe |
| `position` on a `motionTile` transition | added | Offset (wraps around, no black edges) |
| `chroma` (px), `chromaAngle`, `chromaMode` (0 linear, 1 radial) | added | RGB Split (EffectCraft: 3D Glasses, linear only) |
| `twirl` (degrees), `twirlRadius` 0…100 | added | Twirl |
| `leak` 0…100 | added | Light Leaks (EffectCraft: 4-Color Gradient, Screen) |
| `brightness` −100…100 | added | ProcAmp Brightness (EffectCraft: Brightness & Contrast) |

A light leak's look comes from the item's `"leak"` object; any value may be a formula of the controls:

```json
"leak": { "color1": [1, 0.48, 0.12], "color2": [1, 0.2, 0.32], "direction": "c.direction",
          "scale": 180, "speed": 4, "seed": 3, "mode": "screen" }
```

`direction` is the angle the light comes from (0 = left, 90 = top), `mode` is `screen`, `add` or
`overlay`.

In FilmCraft, keep `scale` at 100 % or more on transitions: FilmCraft has no motion tile, so a clip
scaled below 100 % shows black around it.

Easings: `linear`, `sine`, `cubic`, `quint`, `expo`, `back`, `elastic`, `bounce`.

`cornfeed pack build my-pack/` validates the pack and writes a deterministic zip with its SHA-256.
