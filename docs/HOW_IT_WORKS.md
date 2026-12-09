# How Corn Feed for FilmCraft works

```
 ┌──────────── Corn Feed panel (browser app window, 127.0.0.1 only) ────────────┐
 │ Browse · Edit · Library · Tools · Settings          ui/app.js                 │
 └───────────────▲───────────────────────────────────────────────────────────────┘
                 │ JSON + per-run token                     server.py
 ┌───────────────┴───────────────────── Corn Feed service ────────────────────────┐
 │ packs.py  catalog          bake.py  frames → fewest exact keys   fcpreset.py   │
 │ formulas.py safe evaluator  easing.py                    compile.py (preset bin)│
 │ fc.py  read / apply / retime / transitions / moves       state.py (clip state)  │
 │ library.py + containers.py + effectcraft.py              updater.py + ed25519   │
 └───────▲───────────────────────────────────────▲─────────────────────────▲──────┘
         │ link.py: agent link (challenge auth)   │ effectcraft-cli          │ HTTPS / files
 ┌───────┴──────────┐                     ┌───────┴────────┐        ┌────────┴────────┐
 │ FilmCraft window │                     │  EffectCraft   │        │ release channel │
 │ (engine.execute) │                     │ importAep/render│       │ signed manifest │
 └──────────────────┘                     └────────────────┘        └─────────────────┘
```

## Applying an animation

1. **Read the clip exactly.** `presets.save` of all the clip's effects → `presets.export` →
   `presets.delete` gives every parameter, keyframe and the clip's frame size.
2. **Bake.** Every contribution on the clip (In, Out, Loop, transition halves) is evaluated once per
   frame of the clip and combined (positions add, scales and opacity multiply, wipes take the
   strongest). Ramer–Douglas–Peucker keeps only the keys needed to stay within a visual tolerance
   (¼ px, 0.08 % scale, 0.05°, 0.2 % opacity) on every frame.
3. **Write.** Motion/Opacity start from the clip's own values (a picture-in-picture stays where you put
   it). Corn Feed's previous standard effects are removed by index, stale keys outside a trimmed clip
   are deleted, then one preset sized to the clip (Scale mode, the clip's own frame size so FilmCraft
   maps it 1:1) is imported from a scratch file that FilmCraft does not copy into its library,
   applied with `presets.apply` (one undo step), and deleted. Re-applying over an earlier animation
   that added blur, wipe or offset effects, or over keys a trim left outside the clip, adds one undo
   step for that clean-up.
4. **Remember.** `clips.json` records, per project and sequence, which items sit on which clip with
   which settings, so Edit can change them and trims can re-bake them.

## Live timing

A watcher polls `sequence.inspect` every second while the panel runs. A managed clip whose length,
source in point or speed changed is re-baked, so In animations stay on the head and Out animations
on the tail.

## Transitions

A transition of length *d* becomes two halves: the last *d*/2 of the outgoing clip and the first *d*/2
of the incoming one, with the formula's `h` telling them apart. Whips use the Offset effect, which
wraps the picture around instead of showing black edges.

## Talking to FilmCraft

`link.py` reads `agent-connection.json` from FilmCraft's data folder (published while
*Let AI agents use this window* is on), reads the owner-only token file, and signs in with the
`auth.challenge` handshake: HMAC-SHA256 proofs over both nonces, FilmCraft proving itself first.
Corn Feed sends nothing to a server that can't. A `--control` port with
`FILMCRAFT_CONTROL_TOKEN` and a headless `filmcraft-cli mcp` session are the fallbacks for scripts and
tests; the panel never falls back to headless on its own, so it can't edit a project you can't see.

## After Effects files

`containers.py` walks standard ZIP containers (`.mogrt` → `.aegraphic` → `.aep`) with limits on entry
count, size, compression ratio and depth, no links and no paths outside the destination, and
refuses encrypted archives. `effectcraft.py` hands the project to `effectcraft-cli`:
`file.importAep {dryRun}` for the compatibility report, `file.importAep {allowLosses}` to convert,
and `render --format prores --prores 4444 --channels rgba` for a movie with alpha. Results are
cached by file, size, time and settings.

## Security of the panel

The service listens on 127.0.0.1 with a fresh random token per run, delivered in the URL fragment
(never in a request line). Requests need the token, a loopback `Host` header (stops DNS rebinding)
and, for POSTs, a loopback `Origin`. The page has a strict Content-Security-Policy, and no pack
content is ever run as code: previews are curves computed by the service.
