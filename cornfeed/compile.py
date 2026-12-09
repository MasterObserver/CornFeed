"""Compile packs into FilmCraft's native preset library (no CornFeed process needed to use them).

Each pack becomes ``<data dir>/Effect Presets/CornFeed/<pack id>.json``. FilmCraft loads that folder
at start-up and on ``presets.scan``, and the presets show in the Effects panel like any others:

- ``CF In · Slide Up``   Anchor to In Point, a Transform effect that eases into place
- ``CF Out · Slide Up``  Anchor to Out Point, a second Transform effect that eases away
- ``CF Loop · Float``    Anchor to In Point, baked for ``LOOP_SECONDS``
- ``CF Cut · Whip Left (A out)`` / ``(B in)``  the two halves of a cut transition

Each one adds its own Transform effect, so In, Out and Loop stack on any clip the way separate
effects do in other tools, and nothing replaces the clip's own Motion settings.
"""

import os

from . import bake as B
from . import fcpreset as F

LOOP_SECONDS = 20.0
PREFIX = "CF"
SLOT_LABEL = {"in": "In", "out": "Out", "loop": "Loop"}


def preset_name(item, slot):
    if slot in ("tout", "tin"):
        return "%s Cut · %s (%s)" % (PREFIX, item["name"], "A out" if slot == "tout" else "B in")
    return "%s %s · %s" % (PREFIX, SLOT_LABEL[slot], item["name"])


def item_presets(item, fps=30.0, frame=(1920, 1080), motion_blur=True):
    """Standalone presets for one pack item (Transform profile)."""
    out = []
    if not item.get("supported") or item["type"] not in ("animation", "transition"):
        return out
    if item["type"] == "animation":
        for slot in item.get("slots", []):
            if slot == "loop":
                total = LOOP_SECONDS
                c = B.Contribution(item, "loop")
                mode = "AnchorToIn"
            else:
                d = max(item.get("duration", 0.6), 1.0 / fps)
                c = B.Contribution(item, slot, duration=d)
                total = d
                mode = "AnchorToIn" if slot == "in" else "AnchorToOut"
            baked = B.bake([c], total, fps, frame)
            fx = F.effects_for(baked, "transform", frame=frame, motion_blur=motion_blur and slot != "loop", leak=B.leak_style([c], frame))
            if fx:
                desc = "CornFeed %s animation from %s." % (SLOT_LABEL[slot], item["pack"])
                out.append(F.preset(preset_name(item, slot), fx, total, mode, frame, desc))
    else:
        d = max(item.get("duration", 0.6), 2.0 / fps)
        half = d / 2.0
        for slot, mode in (("tout", "AnchorToOut"), ("tin", "AnchorToIn")):
            c = B.Contribution(item, slot, duration=d)
            baked = B.bake([c], half, fps, frame)
            fx = F.effects_for(baked, "transform", frame=frame, motion_blur=False, leak=B.leak_style([c], frame))
            if fx:
                out.append(F.preset(preset_name(item, slot), fx, half, mode, frame,
                                    "CornFeed transition half: put (A out) on the clip before the cut and (B in) on the clip after it."))
    return out


def compile_pack(pack, fps=30.0, frame=(1920, 1080)):
    presets, problems = [], []
    for item in pack["items"]:
        try:
            presets.extend(item_presets(item, fps, frame))
        except B.BakeError as e:
            problems.append("%s: %s" % (item["uid"], e))
    return F.document(presets), problems


def write_library(packs, presets_dir, fps=30.0, frame=(1920, 1080)):
    """Write one preset file per pack into ``<data dir>/Effect Presets/CornFeed``.

    Removes CornFeed files of packs that are gone, never anything else.
    """
    target = os.path.join(presets_dir, "CornFeed")
    os.makedirs(target, exist_ok=True)
    written, problems = [], []
    keep = set()
    for p in packs:
        doc, probs = compile_pack(p, fps, frame)
        problems.extend(probs)
        if not doc["presets"]:
            continue
        name = "%s.json" % p["id"]
        keep.add(name)
        path = os.path.join(target, name)
        data = F.dumps(doc)
        old = None
        try:
            with open(path, "r", encoding="utf-8") as f:
                old = f.read()
        except OSError:
            pass
        if old != data:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(tmp, path)
        written.append({"pack": p["id"], "file": path, "presets": len(doc["presets"])})
    for n in os.listdir(target):
        if n.endswith(".json") and n not in keep:
            try:
                os.remove(os.path.join(target, n))
            except OSError:
                pass
    return written, problems
