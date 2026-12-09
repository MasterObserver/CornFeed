"""FilmCraft operations: reading clips, applying CornFeed animations, transitions and moves.

All edits go through FilmCraft commands:

- a clip's exact effects (values, keyframes, its frame size) are read with a *snapshot*:
  ``presets.save`` of all its effects to a scratch preset, ``presets.export`` of it, ``presets.delete``;
- an animation is applied as one combined preset sized to the clip (Scale mode, the clip's own
  frame size, so FilmCraft maps it 1:1), imported under a scratch name from a file FilmCraft does not
  copy into its library, applied with ``presets.apply`` (one undo step) and deleted again;
- standard effects CornFeed added before (blur, wipe…) are removed by index first, so re-applying
  never stacks duplicates.
"""

import json
import math
import os
import re
import threading

from . import bake as B
from . import fcpreset as F
from . import paths, state as ST
from .link import LinkError

TPS = B.TICKS_PER_SECOND
SNAPSHOT = "CornFeed (reading clip)"
LIVE = "CornFeed"
OWN_EFFECTS = ("gaussian_blur", "directional_blur", "linear_wipe_legacy", "offset", "twirl", "rgb_split", "light_leaks", "proc_amp")


class FCError(Exception):
    pass


_num = r"(-?(?:\d+\.?\d*(?:e[-+]?\d+)?|NaN|inf))"


def parse_debug_value(s):
    """``Float(1.0)`` / ``Vec2(Vec2 { x: 1.0, y: 2.0 })`` / ``Bool(true)`` / ``Choice(3)`` -> Python."""
    if not isinstance(s, str):
        return s
    m = re.match(r"Float\(" + _num + r"\)", s)
    if m:
        return float(m.group(1))
    m = re.match(r"Vec2\(Vec2 \{ x: " + _num + r", y: " + _num + r" \}\)", s)
    if m:
        x, y = float(m.group(1)), float(m.group(2))
        return [None if math.isnan(x) else x, None if math.isnan(y) else y]
    m = re.match(r"Bool\((true|false)\)", s)
    if m:
        return m.group(1) == "true"
    m = re.match(r"Choice\((\d+)\)", s)
    if m:
        return int(m.group(1))
    return s


def raw_value(v):
    """A serialized ParamValue ({"Float": 1}) -> Python."""
    if not isinstance(v, dict) or len(v) != 1:
        return v
    (k, x), = v.items()
    if k == "Vec2":
        return [x.get("x"), x.get("y")]
    return x


def fps_of(seq):
    fr = (seq.get("settings") or {}).get("frame_rate") or {}
    try:
        return fr["num"] / float(fr["den"])
    except (KeyError, TypeError, ZeroDivisionError):
        return 30.0


def frame_of(seq):
    st = seq.get("settings") or {}
    return int(st.get("width") or 1920), int(st.get("height") or 1080)


class FilmCraft:
    def __init__(self, backend, store=None):
        self.b = backend
        self.store = store or ST.Store()
        self.lock = threading.RLock()
        self.tmp = os.path.join(paths.cache_dir(), "fc")
        os.makedirs(self.tmp, exist_ok=True)

    # ------------------------------------------------------------ reading
    def x(self, cmd, params=None):
        try:
            return self.b.execute(cmd, params or {})
        except LinkError as e:
            raise FCError(str(e))

    def sequence(self):
        return self.x("sequence.inspect")

    def project(self):
        return self.x("project.inspect")

    def doc_key(self, seq=None, proj=None):
        proj = proj or self.project()
        seq = seq or self.sequence()
        key = "%s#%s" % (proj.get("path") or ("unsaved:" + str(proj.get("name"))), seq.get("id"))
        if proj.get("path"):
            # a project saved for the first time (or saved under a new name) keeps its clips' state
            last = getattr(self, "_last_key", None)
            if last and last != key and last.startswith("unsaved:") and last.endswith("#%s" % seq.get("id")):
                self.store.rename(last, key)
        self._last_key = key
        return key

    @staticmethod
    def clips(seq, video_only=True):
        out = []
        kinds = [("video", "V")] + ([] if video_only else [("audio", "A")])
        for kind, letter in kinds:
            for n, t in enumerate(seq.get(kind) or []):
                for it in t.get("items") or []:
                    d = dict(it)
                    d["trackId"] = t.get("id")
                    d["trackName"] = t.get("name") or "%s%d" % (letter, n + 1)
                    d["track"] = "%s%d" % (letter, n + 1)
                    d["trackIndex"] = n
                    d["kind"] = kind
                    d["locked"] = bool(t.get("locked"))
                    out.append(d)
        return out

    def find(self, seq, clip):
        for c in self.clips(seq, video_only=False):
            if c["clip"] == clip:
                return c
        return None

    def selected(self, seq=None):
        seq = seq or self.sequence()
        sel = set(seq.get("selection") or [])
        return seq, [c for c in self.clips(seq) if c["clip"] in sel]

    def snapshot(self, clip):
        """The clip's effects exactly as stored, plus its frame size and media length."""
        with self.lock:
            seq = self.sequence()
            c = self.find(seq, clip)
            if not c:
                raise FCError("clip %s is not in the open sequence" % clip)
            n = len(c.get("effects") or [])
            if n == 0:
                return {"effects": [], "size": frame_of(seq), "source_duration": None}
            self.x("presets.save", {"clip": clip, "effects": list(range(n)), "name": SNAPSHOT, "keyframes": "scale"})
            path = os.path.join(self.tmp, "snapshot.json")
            try:
                self.x("presets.export", {"path": path, "names": [SNAPSHOT]})
                with open(path, "r", encoding="utf-8") as f:
                    doc = json.load(f)
            finally:
                try:
                    self.x("presets.delete", {"name": SNAPSHOT})
                except FCError:
                    pass
            p = [x for x in doc.get("presets", []) if x.get("name") == SNAPSHOT]
            if not p:
                raise FCError("FilmCraft did not export the clip's effects")
            p = p[0]
            return {"effects": p.get("effects") or [], "size": tuple(p.get("source_size") or frame_of(seq)),
                    "source_duration": p.get("source_duration")}

    # ------------------------------------------------------------ base state of a clip
    @staticmethod
    def base_from_effects(effects, rest_tick=None):
        """Motion / Opacity values of a clip (the value at ``rest_tick`` for animated params)."""
        base = {}
        for e in effects:
            if e.get("effect") not in ("motion", "opacity"):
                continue
            for pid, p in (e.get("params") or {}).items():
                ks = p.get("keyframes") or []
                if ks and rest_tick is not None:
                    v = _value_at(ks, rest_tick)
                else:
                    v = raw_value(p.get("value"))
                base[pid] = v
        return base

    # ------------------------------------------------------------ applying
    def apply(self, clip_ids, assignments, items, fps=None, record=True):
        """Bake and apply CornFeed slots to clips.

        assignments: {slot: {"uid", "duration", "ease", "controls"} | None (remove that slot)}
        items: uid -> catalog item
        """
        out = []
        with self.lock:
            seq = self.sequence()
            key = self.doc_key(seq)
            fr = fps or fps_of(seq)
            frame = frame_of(seq)
            for cid in clip_ids:
                c = self.find(seq, cid)
                if not c or c["kind"] != "video":
                    continue
                if c.get("locked"):
                    raise FCError("%s is on a locked track" % c.get("name"))
                st = self.store.get(key, cid) or {"slots": {}, "added": []}
                for slot, a in assignments.items():
                    if a is None:
                        st["slots"].pop(slot, None)
                    else:
                        prev = st["slots"].get(slot) or {}
                        merged = dict(prev) if prev.get("uid") == a.get("uid") else {}
                        merged.update({k: v for k, v in a.items() if v is not None})
                        if "controls" in a and prev.get("uid") == a.get("uid"):
                            ctl = dict(prev.get("controls") or {})
                            ctl.update(a.get("controls") or {})
                            merged["controls"] = ctl
                        st["slots"][slot] = merged
                res = self._apply_one(seq, c, st, items, fr, frame)
                if record:
                    if st["slots"]:
                        self.store.put(key, cid, st)
                    else:
                        self.store.drop(key, cid)
                out.append(res)
                seq = self.sequence()
        return out

    def _apply_one(self, seq, c, st, items, fps, frame):
        cid = c["clip"]
        total = c["duration"] / float(TPS)
        snap = self.snapshot(cid)
        size = snap["size"]
        # remove what CornFeed added last time (standard effects, highest index first)
        effects = snap["effects"]
        removed = 0
        for idx in sorted(_own_indices(effects, st.get("added") or []), reverse=True):
            self.x("effects.remove", {"clip": cid, "index": idx})
            removed += 1
        if removed:
            snap = self.snapshot(cid)
            effects = snap["effects"]
        # keys CornFeed wrote before that now lie outside the (trimmed) clip would come back if the
        # clip were extended again: delete them first
        stale = []
        span = snap.get("source_duration") or 0
        owned = set(st.get("ownedParams") or [])
        for idx, e in enumerate(effects):
            for pid, p in (e.get("params") or {}).items():
                if "%s.%s" % (e.get("effect"), pid) not in owned:
                    continue
                for k in p.get("keyframes") or []:
                    if k["time"] < 0 or k["time"] > span:
                        stale.append({"clip": cid, "effect": idx, "param": pid, "time": (c.get("sourceIn") or 0) + k["time"]})
        if stale:
            try:
                self.x("effects.deleteKeyframes", {"keyframes": stale})
            except FCError:
                pass
        contribs, missing = [], []
        for slot in ("in", "out", "loop", "tout", "tin"):
            a = st["slots"].get(slot)
            if not a:
                continue
            it = items.get(a["uid"])
            if not it:
                missing.append(a["uid"])
                continue
            contribs.append(B.Contribution(it, slot, a.get("duration"), a.get("ease"), a.get("controls"), a.get("offset")))
        if "base" not in st:
            st["base"] = _jsonable(self.base_from_effects(effects))
        base = dict(st["base"])
        # Motion / Opacity we are about to replace keep the user's other animated params
        keep = {}
        for e in effects:
            if e.get("effect") in ("motion", "opacity"):
                keep[e["effect"]] = {pid: p for pid, p in (e.get("params") or {}).items() if p.get("keyframes")}
        if contribs:
            baked = B.bake(contribs, total, fps, frame)
        else:
            baked = {}
        # Motion position lives in sequence pixels, anchor in clip pixels: base values are used as is
        unowned = _keep_unowned(keep, st)
        fx = F.effects_for(baked, "motion", base=_base_for(base, frame), frame=frame, leak=B.leak_style(contribs, frame))
        # whatever CornFeed doesn't animate any more goes back to the clip's base value
        touched = {e["effect"] for e in fx}
        for eff in ("motion", "opacity"):
            if eff not in touched and st.get("owned", {}).get(eff):
                fx.append(F.instance(eff, _static_for(eff, _base_for(base, frame)), {}))
        owned_params = []
        for e in fx:
            if e["effect"] in ("motion", "opacity"):
                mine = {pid for pid, p in e["params"].items() if p.get("keyframes")}
                owned_params += ["%s.%s" % (e["effect"], pid) for pid in mine]
                for pid, raw in (unowned.get(e["effect"]) or {}).items():
                    if pid not in mine and pid in e["params"]:
                        e["params"][pid] = raw
        st["ownedParams"] = owned_params
        st["owned"] = {e["effect"]: True for e in fx if e["effect"] in ("motion", "opacity")}
        st["added"] = [e["effect"] for e in fx if e["effect"] in OWN_EFFECTS]
        st["duration"] = c["duration"]
        st["sourceIn"] = c.get("sourceIn")
        st["speed"] = c.get("speed")
        if not fx:
            return {"clip": cid, "name": c.get("name"), "effects": 0, "missing": missing}
        doc = F.document([F.preset(LIVE, fx, total, "Scale", size, "Applied by CornFeed")])
        path = os.path.join(self.tmp, "live.cornfeed-preset")
        with open(path, "w", encoding="utf-8") as f:
            f.write(F.dumps(doc))
        self.x("presets.import", {"path": path})
        try:
            self.x("presets.apply", {"preset": LIVE, "clips": [cid]})
        finally:
            try:
                self.x("presets.delete", {"name": LIVE})
            except FCError:
                pass
        return {"clip": cid, "name": c.get("name"), "effects": len(fx), "keys": sum(len(v) for v in baked.values()), "missing": missing}

    def remove(self, clip_ids, slot=None, items=None):
        if slot:
            return self.apply(clip_ids, {slot: None}, items or {})
        return self.apply(clip_ids, {s: None for s in ("in", "out", "loop", "tin", "tout")}, items or {})

    def detach(self, clip_ids):
        seq = self.sequence()
        key = self.doc_key(seq)
        for cid in clip_ids:
            self.store.drop(key, cid)

    # ------------------------------------------------------------ transitions
    def cut_pair(self, seq=None):
        """The two clips around the cut to use: two selected neighbours, else the cut nearest the playhead
        on the track of the selected clip (or V1)."""
        seq = seq or self.sequence()
        sel = set(seq.get("selection") or [])
        clips = [c for c in self.clips(seq) if c["kind"] == "video"]
        by_track = {}
        for c in clips:
            by_track.setdefault(c["trackIndex"], []).append(c)
        for t in by_track.values():
            t.sort(key=lambda c: c["start"])
        tol = TPS // 1000
        # two selected clips that touch
        for t in by_track.values():
            for a, b in zip(t, t[1:]):
                if a["clip"] in sel and b["clip"] in sel and abs(b["start"] - a["end"]) <= tol:
                    return a, b
        ph = seq.get("playhead") or 0

        def nearest(tracks):
            best = None
            for ti in tracks:
                t = by_track.get(ti, [])
                for a, b in zip(t, t[1:]):
                    if abs(b["start"] - a["end"]) <= tol:
                        d = abs(a["end"] - ph)
                        if best is None or d < best[0]:
                            best = (d, a, b)
            return best

        best = nearest(sorted({c["trackIndex"] for c in clips if c["clip"] in sel})) or nearest(sorted(by_track))
        if not best:
            raise FCError("no cut found: select two adjacent clips, or put the playhead near a cut")
        return best[1], best[2]

    def apply_transition(self, uid, items, duration=None, ease=None, controls=None):
        seq = self.sequence()
        a, b = self.cut_pair(seq)
        it = items[uid]
        d = float(duration or it.get("duration", 0.6))
        half = d / 2.0
        if a["duration"] / TPS < half or b["duration"] / TPS < half:
            raise FCError("the clips are shorter than half the transition (%.2fs)" % half)
        spec = {"uid": uid, "duration": d, "ease": ease, "controls": controls}
        self.apply([a["clip"]], {"tout": dict(spec)}, items)
        self.apply([b["clip"]], {"tin": dict(spec)}, items)
        return a, b

    # ------------------------------------------------------------ live retime
    def retime_changed(self, items):
        """Re-bake tracked clips whose length or source range changed. Returns the clips touched."""
        touched = []
        with self.lock:
            seq = self.sequence()
            key = self.doc_key(seq)
            tracked = self.store.all(key)
            if not tracked:
                return touched
            present = {c["clip"]: c for c in self.clips(seq)}
            for cid, st in list(tracked.items()):
                c = present.get(int(cid))
                if not c:
                    continue
                if c["duration"] != st.get("duration") or c.get("sourceIn") != st.get("sourceIn") or c.get("speed") != st.get("speed"):
                    self.apply([int(cid)], {}, items)
                    touched.append(int(cid))
        return touched

    # ------------------------------------------------------------ moves (Transition Shifter)
    def shift(self, mode, frames):
        seq, sel = self.selected()
        if not sel:
            raise FCError("select clips in FilmCraft first")
        fr = fps_of(seq)
        step = int(round(frames * TPS / fr))
        sel = sorted(sel, key=lambda c: (c["start"], c["trackIndex"]))
        moves = []
        if mode == "shift":
            moves = [(c, c["start"] + step) for c in sel]
        elif mode in ("stagger", "stagger-rev"):
            order = sorted(sel, key=lambda c: (-c["trackIndex"], c["start"]) if mode == "stagger" else (c["trackIndex"], c["start"]))
            t0 = min(c["start"] for c in sel)
            moves = [(c, t0 + i * step) for i, c in enumerate(order)]
        elif mode == "align":
            ph = seq.get("playhead") or 0
            moves = [(c, ph) for c in sel]
        elif mode == "sequence":
            t = sel[0]["start"]
            for c in sel:
                moves.append((c, t))
                t += c["duration"] + step
        else:
            raise FCError("unknown mode %s" % mode)
        moves = [(c, max(0, t)) for c, t in moves if t != c["start"]]
        if not moves:
            return {"moved": 0}
        r = self.x("timeline.move", {"moves": [{"clip": c["clip"], "track": c["trackId"], "time": t} for c, t in moves], "linked": True})
        return {"moved": len((r or {}).get("moved") or moves)}

    # ------------------------------------------------------------ Keyframe Wingman
    def wingman(self, mode, influence=None, clips=None, include_corn_feed=False, limit=600):
        """Ease the keyframes on the selected clips: linear | hold | ease | easeIn | easeOut | auto.

        Interpolation changes are one FilmCraft undo step; influences are set key by key.
        Keys CornFeed baked are left alone unless ``include_corn_feed`` (they are re-baked anyway).
        """
        interp = {"linear": "linear", "hold": "hold", "ease": "bezier", "easeIn": "easeIn", "easeOut": "easeOut",
                  "auto": "autoBezier"}.get(mode)
        if not interp:
            raise FCError("unknown easing %s" % mode)
        seq, sel = self.selected()
        if clips:
            sel = [c for c in self.clips(seq) if c["clip"] in clips]
        if not sel:
            raise FCError("select clips with keyframes in FilmCraft first")
        key = self.doc_key(seq)
        keys, inf = [], []
        for c in sel:
            st = self.store.get(key, c["clip"]) or {}
            owned = set() if include_corn_feed else set(st.get("ownedParams") or [])
            snap = self.snapshot(c["clip"])
            for idx, e in enumerate(snap["effects"]):
                for pid, p in (e.get("params") or {}).items():
                    if "%s.%s" % (e.get("effect"), pid) in owned or e.get("effect") in OWN_EFFECTS and st:
                        continue
                    for k in p.get("keyframes") or []:
                        t = (c.get("sourceIn") or 0) + k["time"]
                        keys.append({"clip": c["clip"], "effect": idx, "param": pid, "time": t})
                        inf.append((c["clip"], idx, pid, t))
        if not keys:
            raise FCError("no keyframes of your own on the selected clips")
        if len(keys) > limit:
            raise FCError("%d keyframes is more than Wingman changes at once (%d)" % (len(keys), limit))
        self.x("effects.setInterpolation", {"keyframes": keys, "interpolation": interp})
        if mode in ("ease", "easeIn", "easeOut") and influence:
            v = max(0.01, min(1.0, float(influence)))
            for clip, idx, pid, t in inf:
                params = {"clip": clip, "effect": idx, "param": pid, "mediaTime": t}
                if mode in ("ease", "easeIn"):
                    params["inInfluence"] = v
                if mode in ("ease", "easeOut"):
                    params["outInfluence"] = v
                try:
                    self.x("effects.setKeyframe", params)
                except FCError:
                    pass
        return {"keyframes": len(keys), "interpolation": interp}

    # ------------------------------------------------------------ media
    def import_and_place(self, path, track="new", time=None, bin_name="CornFeed"):
        r = self.x("file.import", {"paths": [path]})
        ids = (r or {}).get("items") or []
        if not ids:
            raise FCError("; ".join((r or {}).get("errors") or ["FilmCraft could not import %s" % os.path.basename(path)]))
        seq = self.sequence()
        t = (seq.get("playhead") or 0) if time is None else time
        if track == "new":
            # reuse an empty video track above everything else before adding one
            vids = seq.get("video") or []
            top = max([i for i, tr in enumerate(vids) if tr.get("items")] or [-1])
            free = [i for i, tr in enumerate(vids) if i > top and not tr.get("items") and not tr.get("locked")]
            if free:
                track = "V%d" % (free[0] + 1)
        params = {"item": ids[0], "time": t, "track": track}
        try:
            placed = self.x("timeline.place", params)
        except FCError:
            params["track"] = "V1"
            placed = self.x("timeline.place", params)
        return {"item": ids[0], "placed": placed}

    def install_template(self, path, place=True):
        r = self.x("graphics.template.install", {"path": path})
        out = {"installed": r}
        if place:
            tid = (r or {}).get("id") or (r or {}).get("template") or path
            out["applied"] = self.x("graphics.template.apply", {"template": tid})
        return out

    def rescan_presets(self):
        return self.x("presets.scan")


def _value_at(ks, tick):
    ks = sorted(ks, key=lambda k: k["time"])
    if tick <= ks[0]["time"]:
        return raw_value(ks[0]["value"])
    for a, b in zip(ks, ks[1:]):
        if a["time"] <= tick <= b["time"]:
            va, vb = raw_value(a["value"]), raw_value(b["value"])
            u = (tick - a["time"]) / float(b["time"] - a["time"] or 1)
            if isinstance(va, list) and isinstance(vb, list):
                return [x + (y - x) * u if x is not None and y is not None else x for x, y in zip(va, vb)]
            if isinstance(va, (int, float)) and isinstance(vb, (int, float)) and a.get("interp") != "Hold":
                return va + (vb - va) * u
            return va
    return raw_value(ks[-1]["value"])


def _own_indices(effects, added):
    """Indices of the standard effects CornFeed added (matched from the end of the stack)."""
    want = list(added)
    idx = []
    for i in range(len(effects) - 1, -1, -1):
        e = effects[i].get("effect")
        if e in want:
            want.remove(e)
            idx.append(i)
        if not want:
            break
    return idx


def _jsonable(d):
    return json.loads(json.dumps(d, default=lambda o: None))


def _base_for(base, frame):
    b = dict(base)
    pos = b.get("position")
    if not pos or pos[0] is None or pos[1] is None:
        b["position"] = [frame[0] / 2.0, frame[1] / 2.0]
    an = b.get("anchor")
    if an and (an[0] is None or an[1] is None):
        b["anchor"] = None
    return b


def _static_for(effect, base):
    vals = {}
    for pid, kind, default in F.EFFECTS[effect]:
        if pid in base and base[pid] is not None:
            vals[pid] = base[pid]
    return vals


def _keep_unowned(keep, st):
    """The user's own animated Motion / Opacity params (not the ones CornFeed keyed last time)."""
    owned = set(st.get("ownedParams") or [])
    return {eff: {pid: p for pid, p in params.items() if "%s.%s" % (eff, pid) not in owned} for eff, params in keep.items()}
