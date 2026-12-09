"""Pack discovery, validation and the catalog.

A pack is a folder with a ``manifest.json`` (schema ``cornfeed.pack/1``), the same format the
After Effects / Premiere edition reads, so one pack serves every host. Bad content never raises:
each problem becomes an issue in the report and everything else loads.
"""

import json
import os
import re

from . import easing, semver
from .formulas import FormulaError, compile_formula
from .version import VERSION

SCHEMA = "cornfeed.pack/1"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$", re.I)
HOST = "filmcraft"

# item type -> (needs a payload file, allowed extensions or None, works in FilmCraft)
TYPES = {
    "animation": (False, None, True),
    "transition": (False, None, True),
    "text-animation": (False, None, False),
    "ae-comp": (True, (".aep", ".aepx"), True),          # through EffectCraft
    "mogrt": (True, (".mogrt",), True),                   # through EffectCraft
    "aegraphic": (True, (".aegraphic",), True),           # through EffectCraft
    "ectemplate": (True, (".ectemplate",), True),         # EffectCraft template
    "ecproj": (True, (".ecproj",), True),                 # EffectCraft project
    "lottie": (True, (".json", ".lottie"), True),         # through EffectCraft
    "fcgt": (True, (".fcgt",), True),                     # FilmCraft graphics template
    "prfpset": (True, (".prfpset",), True),               # effect preset file
    "audio": (True, None, True),
    "video": (True, None, True),
    "image": (True, None, True),
    "sequence": (True, None, True),
    "ae-preset": (True, (".ffx",), False),
}
ANIM_SLOTS = {"animation": ["in", "out", "loop"], "text-animation": ["in", "out"]}
PREVIEW_EXT = ["mp4", "webm", "mov", "gif", "png", "jpg", "jpeg", "webp"]
CONTROL_TYPES = {"slider", "checkbox", "dropdown", "angle", "color", "point"}

# Formula keys CornFeed can bake for FilmCraft (see bake.py).
FILMCRAFT_KEYS = {"position", "positionX", "positionY", "scale", "rotation", "opacity", "blur", "dblur",
                  "dblurAngle", "wipe", "wipeAngle", "wipeFeather", "chroma", "chromaAngle", "chromaMode",
                  "twirl", "twirlRadius", "leak", "brightness"}


def _issue(report, level, pack, item, message):
    report.append({"level": level, "pack": pack, "item": item, "message": message})


def _norm_control(c, report, pack_id, item_id):
    if not isinstance(c, dict) or not c.get("key"):
        _issue(report, "warn", pack_id, item_id, "a control without a key was skipped")
        return None
    t = c.get("type", "slider")
    if t not in CONTROL_TYPES:
        _issue(report, "warn", pack_id, item_id, "control %s: unknown type %r, shown as a slider" % (c["key"], t))
        t = "slider"
    out = {"key": str(c["key"]), "name": str(c.get("name") or c["key"]), "type": t}
    d = c.get("default")
    if t == "checkbox":
        out["default"] = bool(d) if d is not None else False
    elif t == "dropdown":
        opts = c.get("options") or c.get("items") or []
        out["options"] = [str(o) for o in opts]
        try:
            out["default"] = int(d) if d is not None else 1
        except (TypeError, ValueError):
            out["default"] = 1
    elif t == "color":
        out["default"] = d if isinstance(d, list) else [1, 1, 1]
    elif t == "point":
        out["default"] = d if isinstance(d, list) else [0, 0]
    else:
        try:
            out["default"] = float(d) if d is not None else 0.0
        except (TypeError, ValueError):
            out["default"] = 0.0
        for k in ("min", "max", "step"):
            if isinstance(c.get(k), (int, float)):
                out[k] = float(c[k])
    return out


def _find_preview(pack_dir, item):
    if item.get("preview"):
        p = os.path.normpath(os.path.join(pack_dir, item["preview"]))
        return p if _inside(pack_dir, p) and os.path.isfile(p) else None
    pv = os.path.join(pack_dir, "previews")
    try:
        names = set(os.listdir(pv))
    except OSError:
        return None
    for ext in PREVIEW_EXT:
        n = "%s.%s" % (item.get("id"), ext)
        if n in names:
            return os.path.join(pv, n)
    return None


def _inside(root, path):
    root = os.path.realpath(root)
    path = os.path.realpath(path)
    return path == root or path.startswith(root + os.sep)


def load_pack(pack_dir, report, source="user"):
    mpath = os.path.join(pack_dir, "manifest.json")
    try:
        with open(mpath, "r", encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError) as e:
        _issue(report, "error", os.path.basename(pack_dir), None, "manifest.json: %s" % e)
        return None
    if not isinstance(m, dict) or m.get("schema") != SCHEMA:
        _issue(report, "error", os.path.basename(pack_dir), None, "not a %s manifest" % SCHEMA)
        return None
    pid = str(m.get("id") or "")
    if not ID_RE.match(pid):
        _issue(report, "error", os.path.basename(pack_dir), None, "pack id %r is not valid" % pid)
        return None
    need = m.get("minAppVersion")
    if need and semver.valid(need) and semver.cmp(need, VERSION) > 0:
        _issue(report, "error", pid, None, "needs CornFeed %s or newer (this is %s)" % (need, VERSION))
        return None
    pack = {
        "id": pid,
        "name": str(m.get("name") or pid),
        "version": str(m.get("version") or "0.0.0"),
        "author": str(m.get("author") or ""),
        "description": str(m.get("description") or ""),
        "dir": pack_dir,
        "source": source,
        "categories": [],
        "items": [],
    }
    cats = {}
    for c in m.get("categories") or []:
        if isinstance(c, dict) and c.get("id"):
            cats[c["id"]] = {"id": str(c["id"]), "name": str(c.get("name") or c["id"])}
    pack["categories"] = list(cats.values())
    seen = set()
    for raw in m.get("items") or []:
        if not isinstance(raw, dict):
            continue
        iid = str(raw.get("id") or "")
        if not ID_RE.match(iid):
            _issue(report, "warn", pid, iid or None, "item id is not valid; skipped")
            continue
        if iid in seen:
            _issue(report, "warn", pid, iid, "duplicate item id; skipped")
            continue
        seen.add(iid)
        t = raw.get("type", "animation")
        if t not in TYPES:
            _issue(report, "warn", pid, iid, "unknown type %r; skipped" % t)
            continue
        needs_file, exts, works = TYPES[t]
        item = {
            "uid": "%s/%s" % (pid, iid),
            "id": iid,
            "pack": pid,
            "type": t,
            "name": str(raw.get("name") or iid),
            "category": str(raw.get("category") or "uncategorized"),
            "tags": [str(x) for x in raw.get("tags") or []],
            "description": str(raw.get("description") or ""),
            "supported": works,
            "reason": None if works else "%s items need After Effects or EffectCraft" % t,
        }
        if item["category"] not in cats:
            cats[item["category"]] = {"id": item["category"], "name": item["category"].replace("-", " ").title()}
            pack["categories"] = list(cats.values())
        if t in ANIM_SLOTS or t == "transition":
            item["duration"] = float(raw.get("duration") or 0.6)
            item["ease"] = easing.ease_index(raw.get("easing"))
            item["controls"] = [c for c in (_norm_control(c, report, pid, iid) for c in raw.get("controls") or []) if c]
            if t in ANIM_SLOTS:
                slots = [s for s in (raw.get("slots") or ["in", "out"]) if s in ANIM_SLOTS[t]]
                item["slots"] = slots or ANIM_SLOTS[t][:2]
            formulas = raw.get("formulas") or {}
            good = {}
            for key, src in formulas.items():
                try:
                    compile_formula(src)
                except FormulaError as e:
                    _issue(report, "warn", pid, iid, "formula %s: %s" % (key, e))
                    continue
                if key not in FILMCRAFT_KEYS:
                    _issue(report, "info", pid, iid, "formula %s has no FilmCraft counterpart; ignored here" % key)
                    continue
                good[key] = str(src)
            item["formulas"] = good
            if t == "text-animation":
                item["props"] = raw.get("props") or []
            elif not good:
                item["supported"] = False
                item["reason"] = "nothing in this item can be animated in FilmCraft"
            item["motionTile"] = bool(raw.get("motionTile"))
            if isinstance(raw.get("leak"), dict):
                item["leak"] = {k: v for k, v in raw["leak"].items() if isinstance(v, (int, float, str, list))}
        if needs_file:
            rel = raw.get("file")
            p = os.path.normpath(os.path.join(pack_dir, rel)) if rel else None
            if not p or not _inside(pack_dir, p) or not os.path.isfile(p):
                _issue(report, "warn", pid, iid, "file %r is missing; skipped" % rel)
                continue
            if exts and not p.lower().endswith(exts):
                _issue(report, "warn", pid, iid, "file %r is not a %s file" % (rel, "/".join(exts)))
            item["file"] = p
        pv = _find_preview(pack_dir, raw)
        if pv:
            item["preview"] = pv
        pack["items"].append(item)
    return pack


def discover(roots, report=None):
    """Load every pack under ``roots`` [(dir, source)]; later roots override earlier ones by id."""
    report = report if report is not None else []
    packs = {}
    for root, source in roots:
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for n in names:
            d = os.path.join(root, n)
            if n.startswith((".", "_")) or not os.path.isdir(d) or not os.path.isfile(os.path.join(d, "manifest.json")):
                continue
            p = load_pack(d, report, source)
            if p is None:
                continue
            old = packs.get(p["id"])
            if old and semver.valid(old["version"]) and semver.valid(p["version"]) and semver.cmp(old["version"], p["version"]) > 0:
                _issue(report, "info", p["id"], None, "kept %s %s over %s" % (p["id"], old["version"], p["version"]))
                continue
            packs[p["id"]] = p
    return list(packs.values()), report


class Catalog:
    def __init__(self, packs):
        self.packs = packs
        self.items = {}
        for p in packs:
            for it in p["items"]:
                self.items[it["uid"]] = it

    def get(self, uid):
        it = self.items.get(uid)
        if it is None and "/" not in uid:
            for k, v in self.items.items():
                if v["id"] == uid:
                    return v
        return it

    def find(self, query="", type_=None, slot=None):
        q = (query or "").lower().split()
        out = []
        for it in self.items.values():
            if type_ and it["type"] != type_:
                continue
            if slot and slot not in it.get("slots", []):
                continue
            hay = " ".join([it["name"], it["category"], " ".join(it["tags"]), it["pack"]]).lower()
            if all(w in hay for w in q):
                out.append(it)
        return out

    def summary(self):
        return [{
            "id": p["id"], "name": p["name"], "version": p["version"], "author": p["author"],
            "description": p["description"], "source": p["source"], "categories": p["categories"],
            "count": len(p["items"]),
        } for p in self.packs]
