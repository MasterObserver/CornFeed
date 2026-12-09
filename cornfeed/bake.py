"""Bake CornFeed animations into FilmCraft keyframes.

FilmCraft has no expressions, so an animation is sampled once per frame and turned into the
fewest keyframes that reproduce it within a visual tolerance (``simplify``). Linear keys sampled
on frames are exact on every frame and survive every interchange path, including FCP7 XML, which
keeps only an interpolation flag per key.

Channels are host-neutral; a *target profile* decides which FilmCraft effect and parameter each
channel lands on:

- ``motion``     Motion + Opacity (intrinsic): XML-safe, used by live apply. Base values come from the
                 clip, so the user's own position / scale / rotation are kept.
- ``transform``  a Transform effect per slot: stacks on top of Motion like separate effects in
                 other animation tools, used for the Effects-panel preset bin.

Other channels (blur, directional blur, wipe, whip offset) map to the named FilmCraft effects in
both profiles.
"""

import math

from . import easing
from .formulas import FormulaError, compile_formula

TICKS_PER_SECOND = 254016000000

# channel -> (combine, neutral)
CHANNELS = {
    "px": ("add", 0.0), "py": ("add", 0.0),
    "sx": ("mul", 1.0), "sy": ("mul", 1.0),
    "rot": ("add", 0.0),
    "op": ("mul", 1.0),
    "blur": ("add", 0.0),
    "dblur": ("add", 0.0), "dblurAngle": ("last", 0.0),
    "wipe": ("max", 0.0), "wipeAngle": ("wipe", 90.0), "wipeFeather": ("wipe", 0.0),
    "ox": ("add", 0.0), "oy": ("add", 0.0),
    # RGB split: amount in pixels, angle in degrees, mode 0 = linear / 1 = radial (from the centre)
    "chroma": ("add", 0.0), "chromaAngle": ("last", 0.0), "chromaMode": ("last", 0.0),
    "twirl": ("add", 0.0), "twirlRadius": ("last", 50.0),
    # light leak intensity 0..100 (its look comes from the item's "leak" style)
    "leak": ("add", 0.0),
    # brightness boost -100..100
    "bright": ("add", 0.0),
}

# channels that only matter next to their main channel
COMPANIONS = {"wipeAngle": "wipe", "wipeFeather": "wipe", "dblurAngle": "dblur",
              "chromaAngle": "chroma", "chromaMode": "chroma", "twirlRadius": "twirl"}

# max error per channel before another key is needed
TOLERANCE = {"px": 0.25, "py": 0.25, "ox": 0.25, "oy": 0.25, "sx": 0.0008, "sy": 0.0008, "rot": 0.05,
             "op": 0.002, "blur": 0.15, "dblur": 0.15, "dblurAngle": 0.05, "wipe": 0.1, "wipeAngle": 0.05,
             "wipeFeather": 0.2, "chroma": 0.2, "chromaAngle": 0.05, "chromaMode": 0.5, "twirl": 0.1,
             "twirlRadius": 0.1, "leak": 0.2, "bright": 0.15}


class BakeError(Exception):
    pass


def control_values(item, overrides=None):
    vals = {}
    for c in item.get("controls", []):
        v = c.get("default")
        if overrides and c["key"] in overrides:
            v = overrides[c["key"]]
        if c["type"] == "checkbox":
            v = bool(v)
        elif c["type"] in ("slider", "angle", "dropdown"):
            try:
                v = float(v)
            except (TypeError, ValueError):
                v = float(c.get("default") or 0)
        vals[c["key"]] = v
    return vals


def _vec2(v, neutral):
    if isinstance(v, list):
        x = float(v[0]) if len(v) > 0 and v[0] is not None else neutral
        y = float(v[1]) if len(v) > 1 and v[1] is not None else neutral
        return x, y
    f = float(v) if v is not None and not isinstance(v, str) else neutral
    return f, f


def _finite(x, fallback):
    return x if isinstance(x, float) and math.isfinite(x) else fallback


class Contribution:
    """One applied item: ``slot`` is in / out / loop / tin (transition head) / tout (transition tail)."""

    def __init__(self, item, slot, duration=None, ease=None, controls=None, offset=0.0):
        self.item = item
        self.slot = slot
        self.duration = float(duration if duration is not None else item.get("duration", 0.6))
        self.ease = int(ease if ease is not None else item.get("ease", easing.DEFAULT_EASE))
        self.controls = control_values(item, controls)
        self.offset = float(offset or 0.0)   # loop phase / transition timing offset (seconds)
        self.fx = {k: compile_formula(v) for k, v in item.get("formulas", {}).items()}

    def env(self, t, total, frame):
        env = {"c": self.controls, "t": t, "cw": float(frame[0]), "ch": float(frame[1]),
               "a": 0.0, "dir": 1.0, "k": 0.0, "s": 0.0, "h": 0.0, "time": t, "D": total}
        if self.slot == "in":
            env["a"] = easing.amount_in(self.ease, t, self.duration)
            env["dir"] = 1.0
        elif self.slot == "out":
            env["a"] = easing.amount_out(self.ease, t, self.duration, total)
            env["dir"] = -1.0
        elif self.slot == "loop":
            env["t"] = t + self.offset
        elif self.slot in ("tout", "tin"):
            # the clip carries one half of a transition of length `duration` centred on the cut
            half = self.duration / 2.0
            if self.slot == "tout":
                p = 0.5 * (t - (total - half)) / half if half > 0 else 0.5
                # stay on the outgoing half (h = 0) up to and including the cut
                p = min(max(p, 0.0), 0.5 - 1e-9)
            else:
                p = 0.5 + 0.5 * t / half if half > 0 else 1.0
                if p > 1:
                    p = 1.0
            h, k, s = easing.amount_transition(self.ease, p)
            # outside the transition window the clip is at rest
            if self.slot == "tout" and t < total - half:
                k, s = 0.0, 0.0
            if self.slot == "tin" and t > half:
                k, s = 0.0, 0.0
            env["h"], env["k"], env["s"] = float(h), k, s
        return env

    def active(self, t, total):
        if self.slot == "in":
            return t <= self.duration + 1e-9
        if self.slot == "out":
            return t >= total - self.duration - 1e-9
        if self.slot == "tout":
            return t >= total - self.duration / 2 - 1e-9
        if self.slot == "tin":
            return t <= self.duration / 2 + 1e-9
        return True

    def sample(self, t, total, frame):
        """Channel values this contribution adds at clip time t (seconds)."""
        env = self.env(t, total, frame)
        out = {}
        f = self.fx
        try:
            if "position" in f:
                dx, dy = _vec2(f["position"](env), 0.0)
                key = ("ox", "oy") if self.item.get("motionTile") and self.slot in ("tin", "tout") else ("px", "py")
                out[key[0]], out[key[1]] = dx, dy
            if "positionX" in f:
                out["px"] = out.get("px", 0.0) + _vec2(f["positionX"](env), 0.0)[0]
            if "positionY" in f:
                out["py"] = out.get("py", 0.0) + _vec2(f["positionY"](env), 0.0)[0]
            if "scale" in f:
                out["sx"], out["sy"] = _vec2(f["scale"](env), 1.0)
            if "rotation" in f:
                out["rot"] = _vec2(f["rotation"](env), 0.0)[0]
            if "opacity" in f:
                out["op"] = _vec2(f["opacity"](env), 1.0)[0]
            if "blur" in f:
                out["blur"] = _vec2(f["blur"](env), 0.0)[0]
            if "dblur" in f:
                out["dblur"] = _vec2(f["dblur"](env), 0.0)[0]
                out["dblurAngle"] = _vec2(f["dblurAngle"](env), 0.0)[0] if "dblurAngle" in f else 0.0
            if "wipe" in f:
                out["wipe"] = _vec2(f["wipe"](env), 0.0)[0]
                out["wipeAngle"] = _vec2(f["wipeAngle"](env), 90.0)[0] if "wipeAngle" in f else 90.0
                out["wipeFeather"] = _vec2(f["wipeFeather"](env), 0.0)[0] if "wipeFeather" in f else 0.0
            if "chroma" in f:
                out["chroma"] = _vec2(f["chroma"](env), 0.0)[0]
                out["chromaAngle"] = _vec2(f["chromaAngle"](env), 0.0)[0] if "chromaAngle" in f else 0.0
                out["chromaMode"] = 1.0 if "chromaMode" in f and _vec2(f["chromaMode"](env), 0.0)[0] >= 0.5 else 0.0
            if "twirl" in f:
                out["twirl"] = _vec2(f["twirl"](env), 0.0)[0]
                out["twirlRadius"] = _vec2(f["twirlRadius"](env), 50.0)[0] if "twirlRadius" in f else 50.0
            if "leak" in f:
                out["leak"] = _vec2(f["leak"](env), 0.0)[0]
            if "brightness" in f:
                out["bright"] = _vec2(f["brightness"](env), 0.0)[0]
        except (FormulaError, TypeError, ValueError, ZeroDivisionError) as e:
            raise BakeError("%s: %s" % (self.item.get("name"), e))
        for k, v in list(out.items()):
            out[k] = _finite(float(v), CHANNELS[k][1])
        return out


def combine(contribs, t, total, frame):
    vals = {}
    best_wipe = None
    for c in contribs:
        s = c.sample(t, total, frame)
        for ch, v in s.items():
            mode, neutral = CHANNELS[ch]
            if mode == "add":
                vals[ch] = vals.get(ch, neutral) + v
            elif mode == "mul":
                vals[ch] = vals.get(ch, neutral) * v
            elif mode == "last":
                if c.active(t, total) or ch not in vals:
                    vals[ch] = v
        if "wipe" in s and (best_wipe is None or s["wipe"] > best_wipe[0]):
            best_wipe = (s["wipe"], s.get("wipeAngle", 90.0), s.get("wipeFeather", 0.0))
    if best_wipe is not None:
        vals["wipe"] = max(0.0, min(100.0, best_wipe[0]))
        vals["wipeAngle"], vals["wipeFeather"] = best_wipe[1], max(0.0, best_wipe[2])
    for ch in ("blur", "dblur", "chroma"):
        if ch in vals:
            vals[ch] = max(0.0, vals[ch])
    if "leak" in vals:
        vals["leak"] = max(0.0, min(100.0, vals["leak"]))
    if "bright" in vals:
        vals["bright"] = max(-100.0, min(100.0, vals["bright"]))
    if "twirlRadius" in vals:
        vals["twirlRadius"] = max(0.0, min(100.0, vals["twirlRadius"]))
    if "op" in vals:
        vals["op"] = max(0.0, min(1.0, vals["op"]))
    return vals


def frame_times(total, fps):
    """Clip-relative sample times: every frame start plus the exact end."""
    n = int(math.floor(total * fps + 1e-6))
    times = [i / fps for i in range(n + 1)]
    if total - times[-1] > 1e-6:
        times.append(total)
    return times


def simplify(times, values, tol):
    """Ramer-Douglas-Peucker on (time, value): indices to keep (always the first and last)."""
    n = len(values)
    if n <= 2:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        ta, tb, va, vb = times[a], times[b], values[a], values[b]
        worst, wi = -1.0, -1
        for i in range(a + 1, b):
            u = (times[i] - ta) / (tb - ta) if tb > ta else 0.0
            err = abs(values[i] - (va + (vb - va) * u))
            if err > worst:
                worst, wi = err, i
        if worst > tol:
            keep[wi] = True
            stack.append((a, wi))
            stack.append((wi, b))
    return [i for i in range(n) if keep[i]]


def bake(contribs, total, fps, frame=(1920, 1080)):
    """Sample every frame of a clip of ``total`` seconds.

    Returns ``{channel: [(t, value), ...]}`` with only the channels that move or differ from neutral,
    simplified to the keys needed. Every animated channel gets keys at the clip's first and last frame
    so applying it replaces whatever keys were there before.
    """
    if total <= 0:
        raise BakeError("the clip has no length")
    times = frame_times(total, fps)
    if len(times) > 200000:
        raise BakeError("the clip is too long to bake")
    series = {}
    for i, t in enumerate(times):
        v = combine(contribs, t, total, frame)
        for ch, x in v.items():
            series.setdefault(ch, [CHANNELS[ch][1]] * i).append(x)
        for ch in series:
            if len(series[ch]) < i + 1:
                series[ch].append(CHANNELS[ch][1])
    out = {}
    for ch, vals in series.items():
        neutral = CHANNELS[ch][1]
        if all(abs(v - neutral) < 1e-9 for v in vals) and ch not in COMPANIONS:
            continue
        keep = simplify(times, vals, TOLERANCE.get(ch, 0.01))
        out[ch] = [(times[i], vals[i]) for i in keep]
    # companions only matter when their main channel exists
    for ch, main in COMPANIONS.items():
        if main not in out:
            out.pop(ch, None)
    return out


# The look of a light leak (FilmCraft's Light Leaks effect). Items set any of these under "leak";
# numbers may also be formulas of the item's controls (``"c.direction"``).
LEAK_DEFAULTS = {"color1": [1.0, 0.45, 0.1], "color2": [1.0, 0.15, 0.35], "scale": 100.0, "direction": 30.0,
                 "speed": 1.0, "seed": 0.0, "mode": 0}
LEAK_MODES = {"screen": 0, "add": 1, "overlay": 2}


def leak_style(contribs, frame=(1920, 1080)):
    """The leak look of the first contribution that has one (None when nothing leaks)."""
    for c in contribs:
        if "leak" not in c.fx:
            continue
        style = dict(LEAK_DEFAULTS)
        raw = c.item.get("leak") or {}
        env = c.env(0.0, max(c.duration, 0.001), frame)
        for k in LEAK_DEFAULTS:
            v = raw.get(k)
            if v is None:
                continue
            try:
                if k == "mode":
                    v = LEAK_MODES.get(str(v).lower(), v)
                    style[k] = int(max(0, min(2, float(v))))
                elif k in ("color1", "color2"):
                    rgb = [max(0.0, min(1.0, float(x))) for x in list(v)[:3]]
                    if len(rgb) == 3:
                        style[k] = rgb
                elif isinstance(v, str):
                    style[k] = float(compile_formula(v)(env))
                else:
                    style[k] = float(v)
            except (FormulaError, TypeError, ValueError, ZeroDivisionError):
                pass
        return style
    return None


def merge_times(*tracks):
    ts = sorted({round(t, 9) for tr in tracks if tr for t, _ in tr})
    return ts


def value_at(track, t, neutral):
    """Linear value of a simplified track at time t."""
    if not track:
        return neutral
    if t <= track[0][0]:
        return track[0][1]
    for (t0, v0), (t1, v1) in zip(track, track[1:]):
        if t0 <= t <= t1:
            return v0 if t1 == t0 else v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return track[-1][1]


def is_constant(track):
    return not track or all(abs(v - track[0][1]) < 1e-9 for _, v in track)
