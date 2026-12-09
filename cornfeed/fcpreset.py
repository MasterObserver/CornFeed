"""FilmCraft effect-preset documents built from baked channels.

Writes ``{"format": "filmcraft.effect-presets", "version": 1, "presets": [...]}`` files that
FilmCraft loads from ``<data dir>/Effect Presets`` (and ``presets.import``). Each preset is a list
of ``EffectInstance`` values exactly as a FilmCraft project stores them.
"""

import json
import math

from . import bake as B

FORMAT = "filmcraft.effect-presets"
TPS = B.TICKS_PER_SECOND

# The FilmCraft effects CornFeed writes, with every parameter and its default (FilmCraft 0.21).
# `kind`: f = Float, v = Vec2 (None = auto), b = Bool, c = Choice.
EFFECTS = {
    "motion": [("position", "v", None), ("scale", "f", 100.0), ("scale_width", "f", 100.0), ("uniform_scale", "b", True),
               ("rotation", "f", 0.0), ("anchor", "v", None), ("anti_flicker", "f", 0.0)],
    "opacity": [("opacity", "f", 100.0), ("blend", "c", 0)],
    "transform": [("anchor", "v", None), ("position", "v", None), ("uniform_scale", "b", True), ("scale_height", "f", 100.0),
                  ("scale_width", "f", 100.0), ("skew", "f", 0.0), ("skew_axis", "f", 0.0), ("rotation", "f", 0.0),
                  ("opacity", "f", 100.0), ("shutter_override", "b", False), ("shutter_angle", "f", 180.0)],
    "gaussian_blur": [("blurriness", "f", 0.0), ("dimensions", "c", 0), ("repeat_edge", "b", True)],
    "directional_blur": [("direction", "f", 0.0), ("length", "f", 0.0)],
    "linear_wipe_legacy": [("completion", "f", 0.0), ("angle", "f", 90.0), ("feather", "f", 0.0)],
    "offset": [("shift", "v", None), ("blend", "f", 0.0)],
    "twirl": [("angle", "f", 0.0), ("radius", "f", 50.0), ("center", "v", None)],
    "rgb_split": [("mode", "c", 0), ("amount", "f", 0.0), ("angle", "f", 0.0), ("center", "v", None), ("blend", "f", 0.0)],
    "light_leaks": [("c1", "col", [1.0, 0.45, 0.1, 1.0]), ("c2", "col", [1.0, 0.15, 0.35, 1.0]), ("intensity", "f", 0.0),
                    ("scale", "f", 100.0), ("direction", "f", 30.0), ("speed", "f", 1.0), ("seed", "f", 0.0), ("mode", "c", 0)],
    "proc_amp": [("brightness", "f", 0.0), ("contrast", "f", 100.0), ("hue", "f", 0.0), ("saturation", "f", 100.0)],
}

INTERP = "Linear"


def pv(kind, v):
    if kind == "f":
        return {"Float": float(v)}
    if kind == "v":
        if v is None:
            return {"Vec2": {"x": None, "y": None}}
        return {"Vec2": {"x": float(v[0]), "y": float(v[1])}}
    if kind == "b":
        return {"Bool": bool(v)}
    if kind == "c":
        return {"Choice": int(v)}
    if kind == "col":
        rgba = [float(x) for x in list(v)[:4]] + [1.0] * (4 - len(list(v)[:4]))
        return {"Color": rgba}
    raise ValueError(kind)


def instance(effect, values=None, keys=None):
    """An EffectInstance with every parameter; ``values`` overrides statics, ``keys`` animates.

    keys: {param: [(ticks, value), ...]} (already in preset-relative ticks).
    """
    values = values or {}
    keys = keys or {}
    params = {}
    for pid, kind, default in EFFECTS[effect]:
        v = values.get(pid, default)
        p = {"value": pv(kind, v)}
        if pid in keys and keys[pid]:
            ks = []
            last = None
            for tick, val in keys[pid]:
                if tick == last:
                    continue
                last = tick
                ks.append({"time": int(tick), "value": pv(kind, val), "interp": INTERP,
                           "out_influence": 1.0 / 3.0, "in_influence": 1.0 / 3.0})
            p["keyframes"] = ks
            p["value"] = ks[0]["value"]
        params[pid] = p
    return {"effect": effect, "enabled": True, "params": params}


def ticks(t):
    return int(round(t * TPS))


def _track(baked, ch, times, neutral, scale=1.0, add=0.0, t_shift=0.0):
    tr = baked.get(ch)
    return [(ticks(t + t_shift), add + scale * B.value_at(tr, t, neutral)) for t in times]


def effects_for(baked, profile, base=None, frame=(1920, 1080), t_shift=0.0, motion_blur=False, keep=None, leak=None):
    """Turn baked channels into EffectInstances.

    base: the clip's current state for the motion profile:
      {"position": [x, y], "scale": %, "scale_width": %, "uniform_scale": bool, "rotation": deg,
       "anchor": [x, y] | None, "anti_flicker": f, "opacity": %, "blend": n}
    keep: {effect: {param: raw Param}} parameters to carry over unchanged (the user's own keyframes)
    leak: the light-leak look (``bake.leak_style``) when the ``leak`` channel is present
    """
    base = dict(base or {})
    cx, cy = frame[0] / 2.0, frame[1] / 2.0
    out = []

    def keys_for(*chs):
        return B.merge_times(*[baked.get(c) for c in chs])

    geo = [c for c in ("px", "py", "sx", "sy", "rot", "op") if c in baked]
    if geo:
        if profile == "motion":
            pos = base.get("position") or [cx, cy]
            sc = float(base.get("scale", 100.0))
            uniform = bool(base.get("uniform_scale", True))
            sw = sc if uniform else float(base.get("scale_width", sc))
            rot = float(base.get("rotation", 0.0))
            vals = {"position": pos, "scale": sc, "scale_width": sw, "uniform_scale": uniform, "rotation": rot,
                    "anchor": base.get("anchor"), "anti_flicker": float(base.get("anti_flicker", 0.0))}
            keys = {}
            if "px" in baked or "py" in baked:
                ts = keys_for("px", "py")
                keys["position"] = [(ticks(t + t_shift), (pos[0] + B.value_at(baked.get("px"), t, 0.0),
                                                          pos[1] + B.value_at(baked.get("py"), t, 0.0))) for t in ts]
            nonuniform = ("sx" in baked or "sy" in baked) and not _same(baked.get("sx"), baked.get("sy"))
            if nonuniform or not uniform:
                vals["uniform_scale"] = False
                if "sy" in baked or "sx" in baked:
                    ts = keys_for("sx", "sy")
                    keys["scale"] = [(ticks(t + t_shift), sc * B.value_at(baked.get("sy"), t, 1.0)) for t in ts]
                    keys["scale_width"] = [(ticks(t + t_shift), sw * B.value_at(baked.get("sx"), t, 1.0)) for t in ts]
            elif "sx" in baked:
                keys["scale"] = _track(baked, "sx", keys_for("sx"), 1.0, scale=sc, t_shift=t_shift)
            if "rot" in baked:
                keys["rotation"] = _track(baked, "rot", keys_for("rot"), 0.0, add=rot, t_shift=t_shift)
            if any(k in keys for k in ("position", "scale", "scale_width", "rotation")):
                inst = instance("motion", vals, keys)
                _carry(inst, (keep or {}).get("motion"), keys)
                out.append(inst)
            if "op" in baked:
                op = float(base.get("opacity", 100.0))
                inst = instance("opacity", {"opacity": op, "blend": int(base.get("blend", 0))},
                                {"opacity": _track(baked, "op", keys_for("op"), 1.0, scale=op, t_shift=t_shift)})
                _carry(inst, (keep or {}).get("opacity"), {"opacity": 1})
                out.append(inst)
        else:  # transform
            vals = {"anchor": [cx, cy], "position": [cx, cy], "shutter_override": bool(motion_blur), "shutter_angle": 180.0}
            keys = {}
            if "px" in baked or "py" in baked:
                ts = keys_for("px", "py")
                keys["position"] = [(ticks(t + t_shift), (cx + B.value_at(baked.get("px"), t, 0.0),
                                                          cy + B.value_at(baked.get("py"), t, 0.0))) for t in ts]
            if "sx" in baked or "sy" in baked:
                if _same(baked.get("sx"), baked.get("sy")):
                    keys["scale_height"] = _track(baked, "sx", keys_for("sx"), 1.0, scale=100.0, t_shift=t_shift)
                else:
                    vals["uniform_scale"] = False
                    ts = keys_for("sx", "sy")
                    keys["scale_height"] = _track(baked, "sy", ts, 1.0, scale=100.0, t_shift=t_shift)
                    keys["scale_width"] = _track(baked, "sx", ts, 1.0, scale=100.0, t_shift=t_shift)
            if "rot" in baked:
                keys["rotation"] = _track(baked, "rot", keys_for("rot"), 0.0, t_shift=t_shift)
            if "op" in baked:
                keys["opacity"] = _track(baked, "op", keys_for("op"), 1.0, scale=100.0, t_shift=t_shift)
            out.append(instance("transform", vals, keys))
    if "ox" in baked or "oy" in baked:
        ts = keys_for("ox", "oy")
        out.append(instance("offset", {"shift": [cx, cy]}, {"shift": [
            (ticks(t + t_shift), (cx + B.value_at(baked.get("ox"), t, 0.0), cy + B.value_at(baked.get("oy"), t, 0.0))) for t in ts]}))
    if "blur" in baked:
        out.append(instance("gaussian_blur", {"repeat_edge": True}, {"blurriness": _track(baked, "blur", keys_for("blur"), 0.0, t_shift=t_shift)}))
    if "dblur" in baked:
        keys = {"length": _track(baked, "dblur", keys_for("dblur"), 0.0, t_shift=t_shift)}
        ang = baked.get("dblurAngle")
        vals = {"direction": ang[0][1] if ang else 0.0}
        if ang and not B.is_constant(ang):
            keys["direction"] = _track(baked, "dblurAngle", keys_for("dblurAngle"), 0.0, t_shift=t_shift)
        out.append(instance("directional_blur", vals, keys))
    if "wipe" in baked:
        keys = {"completion": _track(baked, "wipe", keys_for("wipe"), 0.0, t_shift=t_shift)}
        vals = {}
        for ch, pid in (("wipeAngle", "angle"), ("wipeFeather", "feather")):
            tr = baked.get(ch)
            if tr:
                vals[pid] = tr[0][1]
                if not B.is_constant(tr):
                    keys[pid] = _track(baked, ch, keys_for(ch), 0.0, t_shift=t_shift)
        out.append(instance("linear_wipe_legacy", vals, keys))
    if "twirl" in baked:
        keys = {"angle": _track(baked, "twirl", keys_for("twirl"), 0.0, t_shift=t_shift)}
        vals = {}
        _static_or_keys(baked, "twirlRadius", "radius", keys, vals, keys_for, t_shift)
        out.append(instance("twirl", vals, keys))
    if "chroma" in baked:
        keys = {"amount": _track(baked, "chroma", keys_for("chroma"), 0.0, t_shift=t_shift)}
        vals = {}
        _static_or_keys(baked, "chromaAngle", "angle", keys, vals, keys_for, t_shift)
        mode = baked.get("chromaMode")
        vals["mode"] = 1 if mode and mode[0][1] >= 0.5 else 0
        out.append(instance("rgb_split", vals, keys))
    if "leak" in baked:
        st = leak or {}
        vals = {"c1": list(st.get("color1", [1.0, 0.45, 0.1])) + [1.0], "c2": list(st.get("color2", [1.0, 0.15, 0.35])) + [1.0],
                "scale": float(st.get("scale", 100.0)), "direction": float(st.get("direction", 30.0)),
                "speed": float(st.get("speed", 1.0)), "seed": float(st.get("seed", 0.0)), "mode": int(st.get("mode", 0))}
        out.append(instance("light_leaks", vals, {"intensity": _track(baked, "leak", keys_for("leak"), 0.0, t_shift=t_shift)}))
    if "bright" in baked:
        out.append(instance("proc_amp", {}, {"brightness": _track(baked, "bright", keys_for("bright"), 0.0, t_shift=t_shift)}))
    return out


def _static_or_keys(baked, ch, pid, keys, vals, keys_for, t_shift):
    tr = baked.get(ch)
    if tr:
        vals[pid] = tr[0][1]
        if not B.is_constant(tr):
            keys[pid] = _track(baked, ch, keys_for(ch), 0.0, t_shift=t_shift)


def _same(a, b):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    ts = B.merge_times(a, b)
    return all(abs(B.value_at(a, t, 1.0) - B.value_at(b, t, 1.0)) < 1e-6 for t in ts)


def _carry(inst, old, animated):
    """Keep the user's own params (with their keyframes) that CornFeed does not animate."""
    if not old:
        return
    for pid, raw in old.items():
        if pid in inst["params"] and pid not in animated and isinstance(raw, dict) and raw.get("keyframes"):
            inst["params"][pid] = raw


def preset(name, effects, duration, mode="Scale", size=(1920, 1080), description=""):
    return {"name": name, "description": description, "keyframes": mode, "source_duration": ticks(duration),
            "source_size": [int(size[0]), int(size[1])], "effects": effects}


def document(presets):
    return {"format": FORMAT, "version": 1, "presets": presets}


def dumps(doc):
    return json.dumps(doc, indent=1, ensure_ascii=False, allow_nan=False)


def finite_or_none(x):
    return x if isinstance(x, (int, float)) and math.isfinite(x) else None
