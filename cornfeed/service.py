"""The CornFeed service: catalog, FilmCraft connection, library jobs and updates in one place.

Used by the panel's HTTP API (server.py) and the command line (cli.py).
"""

import os
import threading
import time
import traceback
import uuid

from . import bake as B
from . import compile as C
from . import config, easing, ecpanel, effectcraft, fc, library, link, migrate, packs, paths, updater
from . import version as V
from .version import CODENAME, UPDATE_PUBLIC_KEY, VERSION

BUILTIN_PACKS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "packs")


def builtin_packs_dir():
    """Packs shipped inside the app (a folder next to the package, or extracted from the .pyz)."""
    if os.path.isdir(BUILTIN_PACKS):
        return BUILTIN_PACKS
    # running from a zipapp: unpack the bundled packs once per version into the cache
    import zipfile
    here = os.path.abspath(__file__)
    pyz = here.split(".pyz" + os.sep)[0] + ".pyz" if ".pyz" + os.sep in here else None
    if not pyz or not os.path.isfile(pyz):
        return BUILTIN_PACKS
    dest = os.path.join(paths.cache_dir(), "builtin-packs", VERSION)
    if not os.path.isdir(dest):
        tmp = dest + ".tmp"
        with zipfile.ZipFile(pyz) as z:
            for n in z.namelist():
                if n.startswith("cornfeed/packs/") and not n.endswith("/"):
                    rel = n[len("cornfeed/packs/"):]
                    if ".." in rel.split("/"):
                        continue
                    t = os.path.join(tmp, *rel.split("/"))
                    os.makedirs(os.path.dirname(t), exist_ok=True)
                    with open(t, "wb") as f:
                        f.write(z.read(n))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.replace(tmp, dest)
    return dest


class Job:
    def __init__(self, fn, label):
        self.id = uuid.uuid4().hex[:12]
        self.label = label
        self.state = "running"
        self.message = label
        self.result = None
        self.error = None
        self.started = time.time()
        threading.Thread(target=self._run, args=(fn,), daemon=True).start()

    def _run(self, fn):
        try:
            self.result = fn(self)
            self.state = "done"
        except Exception as e:  # reported to the panel, never raised into the server
            self.error = str(e) or e.__class__.__name__
            self.state = "error"
            traceback.print_exc()

    def json(self):
        return {"id": self.id, "state": self.state, "message": self.message, "result": self.result, "error": self.error}


class Service:
    def __init__(self, prefer="live", headless_cli=None, headless_args=None):
        self.cfg = config.load()
        self.prefer = prefer
        self.headless_cli = headless_cli or self.cfg.get("filmcraftCli") or None
        self.headless_args = headless_args
        self.backend = None
        self.fc = None
        self.conn_error = None
        self.lock = threading.RLock()
        self.jobs = {}
        self.update_result = None
        if self.cfg.get("effectcraftCli"):
            os.environ.setdefault("CORNFEED_EFFECTCRAFT_CLI", self.cfg["effectcraftCli"])
        try:
            migrate.folders(self.cfg)
        except Exception:
            pass
        self.reload_packs()
        self.lib = library.Library(self.cfg.get("libraryFolders") or [paths.user_library_dir()])
        self._stop = threading.Event()
        threading.Thread(target=self._refresh_installed, daemon=True).start()

    def _refresh_installed(self):
        """Keep what lives inside FilmCraft and EffectCraft in step with this version (after updates)."""
        renamed = []
        try:
            renamed = migrate.installed()
        except Exception:
            pass
        try:
            stale = ecpanel.refresh_if_stale(self.packs) is not None
            if stale or renamed or self.cfg.get("presetsVersion") != V.VERSION:
                C.write_library(self.packs, paths.filmcraft_presets_dir(), float(self.cfg.get("fps") or 30.0))
                self.cfg["presetsVersion"] = V.VERSION
                config.save(self.cfg)
        except Exception:
            pass

    # ------------------------------------------------------------ packs / catalog
    def pack_roots(self):
        roots = [(builtin_packs_dir(), "builtin"), (paths.user_packs_dir(), "user")]
        roots += [(p, "user") for p in self.cfg.get("extraPackFolders") or []]
        return roots

    def reload_packs(self):
        ps, report = packs.discover(self.pack_roots())
        self.packs = ps
        self.catalog = packs.Catalog(ps)
        self.pack_report = report
        return ps

    def catalog_json(self):
        cats = {}
        for p in self.packs:
            for c in p["categories"]:
                cats[(p["id"], c["id"])] = c["name"]
        items = []
        for it in self.catalog.items.values():
            d = {k: it.get(k) for k in ("uid", "id", "pack", "type", "name", "category", "tags", "supported", "reason",
                                        "slots", "duration", "ease", "controls", "description")}
            d["categoryName"] = cats.get((it["pack"], it["category"]), it["category"])
            d["xmlSafe"] = _xml_safe(it)
            d["hasPreview"] = bool(it.get("preview"))
            items.append(d)
        return {"packs": self.catalog.summary(), "items": items, "easings": easing.EASINGS,
                "favorites": self.cfg.get("favorites") or [], "recent": self.cfg.get("recent") or []}

    def preview(self, uid, slot, controls=None, duration=None, ease=None, fps=30.0):
        it = self.catalog.get(uid)
        if not it:
            raise KeyError("no item %s" % uid)
        frame = (1920, 1080)
        out = {"fps": fps, "frames": [], "which": None}
        if slot == "cut" or it["type"] == "transition":
            d = float(duration or it.get("duration", 0.6))
            half = d / 2.0
            pre, post = 0.55, 0.55
            ca = B.Contribution(it, "tout", d, ease, controls)
            cb = B.Contribution(it, "tin", d, ease, controls)
            la, lb = pre + half, half + post
            which = []
            for t in B.frame_times(la, fps)[:-1]:
                out["frames"].append(_round(B.combine([ca], t, la, frame)))
                which.append("a")
            for t in B.frame_times(lb, fps)[:-1]:
                out["frames"].append(_round(B.combine([cb], t, lb, frame)))
                which.append("b")
            out["which"] = which
            out["still"] = pre + half * 0.6
            out["leak"] = B.leak_style([ca], frame)
            return out
        d = float(duration or it.get("duration", 0.6))
        if slot == "in":
            total, still = d + 0.9, d * 0.5
        elif slot == "out":
            total, still = 0.9 + d, 0.9 + d * 0.45
        else:
            total, still = 4.0, 0.7
        c = B.Contribution(it, slot, d, ease, controls)
        for t in B.frame_times(total, fps)[:-1]:
            out["frames"].append(_round(B.combine([c], t, total, frame)))
        out["still"] = still
        out["leak"] = B.leak_style([c], frame)
        return out

    # ------------------------------------------------------------ connection
    def connect(self, force=False):
        with self.lock:
            if self.backend and not force:
                try:
                    self.backend.execute("project.inspect")
                    return self.backend
                except Exception:
                    self._drop()
            try:
                if self.prefer == "headless" and self.headless_args:
                    self.backend = link.McpBackend(self.headless_cli, args=self.headless_args)
                else:
                    self.backend = link.connect(self.prefer, cli=self.headless_cli)
                self.fc = fc.FilmCraft(self.backend)
                self.conn_error = None
            except link.LinkError as e:
                self._drop()
                self.conn_error = str(e)
            return self.backend

    def _drop(self):
        if self.backend:
            try:
                self.backend.close()
            except Exception:
                pass
        self.backend = None
        self.fc = None

    def connection(self, probe=True):
        b = self.connect() if probe else self.backend
        if not b:
            return {"connected": False, "error": self.conn_error}
        d = {"connected": True}
        d.update(b.describe())
        try:
            seq = self.fc.sequence()
            d["sequence"] = seq.get("name")
        except Exception:
            d["sequence"] = None
        return d

    def need_fc(self):
        if not self.connect():
            raise fc.FCError(self.conn_error or "FilmCraft is not connected")
        return self.fc

    # ------------------------------------------------------------ editing
    def selection(self):
        if not self.connect():
            return {"connected": False, "clips": []}
        f = self.fc
        seq, sel = f.selected()
        key = f.doc_key(seq)
        clips = []
        for c in sel:
            st = f.store.get(key, c["clip"]) or {}
            slots = {}
            for s, a in (st.get("slots") or {}).items():
                it = self.catalog.get(a.get("uid"))
                if not it or s not in ("in", "out", "loop", "tin", "tout"):
                    continue
                vals = B.control_values(it, a.get("controls"))
                slots[s] = {"uid": it["uid"], "name": it["name"], "duration": float(a.get("duration") or it.get("duration", 0.6)),
                            "ease": int(a.get("ease") or it.get("ease", 3)), "controls": it.get("controls", []), "values": vals}
            clips.append({"clip": c["clip"], "name": c.get("name"), "track": c["track"], "duration": c["duration"] / float(B.TICKS_PER_SECOND),
                          "tracked": bool(st.get("slots")), "slots": slots})
        return {"connected": True, "clips": clips, "sequence": seq.get("name")}

    def _items(self):
        return self.catalog.items

    def apply(self, uid, slot, clips=None, duration=None, ease=None, controls=None):
        it = self.catalog.get(uid)
        if not it:
            raise KeyError("no item %s" % uid)
        if not it.get("supported"):
            raise fc.FCError(it.get("reason") or "not available in FilmCraft")
        if slot not in (it.get("slots") or []):
            raise fc.FCError("%s has no %s animation" % (it["name"], slot))
        f = self.need_fc()
        if not clips:
            _, sel = f.selected()
            clips = [c["clip"] for c in sel]
        if not clips:
            raise fc.FCError("Select one or more clips in FilmCraft first")
        res = f.apply(clips, {slot: {"uid": it["uid"], "duration": duration, "ease": ease, "controls": controls}}, self._items(), fps=None)
        self._recent(it["uid"])
        return {"clips": res, "recent": self.cfg.get("recent")}

    def edit(self, clip, slot, changes):
        f = self.need_fc()
        seq = f.sequence()
        st = f.store.get(f.doc_key(seq), clip)
        if not st or slot not in (st.get("slots") or {}):
            raise fc.FCError("that clip has no CornFeed %s animation" % slot)
        a = {"uid": st["slots"][slot]["uid"]}
        for k in ("duration", "ease", "controls", "offset"):
            if k in (changes or {}):
                a[k] = changes[k]
        return f.apply([clip], {slot: a}, self._items())

    def remove(self, clip, slot=None):
        return self.need_fc().remove([clip], slot, self._items())

    def detach(self, clip):
        self.need_fc().detach([clip])
        return {"detached": clip}

    def resync(self, clip):
        return self.need_fc().apply([clip], {}, self._items())

    def transition(self, uid, duration=None, ease=None, controls=None):
        it = self.catalog.get(uid)
        if not it or it["type"] != "transition":
            raise KeyError("no transition %s" % uid)
        a, b = self.need_fc().apply_transition(uid, self._items(), duration, ease, controls)
        self._recent(uid)
        return {"a": {"clip": a["clip"], "name": a.get("name")}, "b": {"clip": b["clip"], "name": b.get("name")}, "recent": self.cfg.get("recent")}

    def place(self, uid):
        """Add a pack's media / template item to the timeline (through EffectCraft when needed)."""
        it = self.catalog.get(uid)
        if not it or not it.get("file"):
            raise KeyError("no media item %s" % uid)
        kind = library.classify(it["file"]) or it["type"]
        lib = self.lib
        luid = "pack:" + it["uid"]
        lib.items[luid] = {"uid": luid, "name": it["name"], "file": it["file"], "kind": kind, "category": it["pack"],
                           "root": os.path.dirname(it["file"]), "size": 0,
                           "needsEffectCraft": kind in ("ae-template", "ae-project", "ectemplate", "ecproj", "lottie")}
        self._recent(uid)
        return self.library_insert(luid)

    def wingman(self, mode, influence=None):
        return self.need_fc().wingman(mode, influence)

    def shift(self, mode, frames):
        return self.need_fc().shift(mode, frames)

    def retime_tick(self):
        if not self.cfg.get("liveRetime", True) or not self.backend or not getattr(self.backend, "live", False):
            return []
        try:
            return self.fc.retime_changed(self._items())
        except Exception:
            return []

    def start_watcher(self, interval=1.0):
        def loop():
            while not self._stop.wait(interval):
                self.retime_tick()
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._stop.set()

    # ------------------------------------------------------------ FilmCraft preset library
    def install_presets(self, rescan=True):
        fps = float(self.cfg.get("fps") or 30.0)
        written, problems = C.write_library(self.packs, paths.filmcraft_presets_dir(), fps)
        res = {"files": len(written), "presets": sum(w["presets"] for w in written), "problems": problems,
               "folder": os.path.join(paths.filmcraft_presets_dir(), "CornFeed"), "rescanned": False}
        try:
            res["effectcraft"] = ecpanel.install(self.packs)
        except OSError as e:
            res["effectcraft"] = {"installed": False, "reason": str(e)}
        if rescan and self.connect() and getattr(self.backend, "live", False):
            try:
                self.fc.rescan_presets()
                res["rescanned"] = True
            except fc.FCError:
                pass
        return res

    # ------------------------------------------------------------ favorites / recent
    def favorite(self, uid):
        fav = list(self.cfg.get("favorites") or [])
        if uid in fav:
            fav.remove(uid)
        else:
            fav.append(uid)
        self.cfg = config.update({"favorites": fav})
        return {"favorites": fav}

    def _recent(self, uid):
        rec = [u for u in (self.cfg.get("recent") or []) if u != uid]
        rec.insert(0, uid)
        self.cfg = config.update({"recent": rec[:40]})

    def set_config(self, changes):
        self.cfg = config.update(changes)
        if "libraryFolders" in (changes or {}):
            self.lib = library.Library(self.cfg["libraryFolders"])
        if "extraPackFolders" in (changes or {}):
            self.reload_packs()
        if "effectcraftCli" in (changes or {}):
            os.environ["CORNFEED_EFFECTCRAFT_CLI"] = self.cfg.get("effectcraftCli") or ""
        return self.cfg

    # ------------------------------------------------------------ library
    def library_json(self, rescan=False):
        if rescan or not self.lib.items:
            for f in self.lib.folders:
                if f == paths.user_library_dir():
                    os.makedirs(f, exist_ok=True)
            self.lib.scan()
        return {"folders": self.lib.folders, "items": list(self.lib.items.values()), "effectcraft": effectcraft.available()}

    def library_categories(self):
        """Distinct categories (folder paths) in the library, for folder-tree navigation."""
        cats = {}
        for it in self.lib.items.values():
            c = it["category"]
            if c not in cats:
                cats[c] = {"name": c, "count": 0, "kinds": set()}
            cats[c]["count"] += 1
            cats[c]["kinds"].add(it["kind"])
        for c in cats.values():
            c["kinds"] = sorted(c["kinds"])
        return {"categories": sorted(cats.values(), key=lambda x: x["name"])}

    def library_add(self, folder):
        f = os.path.abspath(os.path.expanduser(folder))
        if not os.path.isdir(f):
            raise ValueError("%s is not a folder" % f)
        folders = list(self.cfg.get("libraryFolders") or [])
        if f not in folders:
            folders.append(f)
        self.set_config({"libraryFolders": folders})
        return self.library_json(rescan=True)

    def library_item(self, uid):
        d = self.lib.details(uid)
        d["previewVideo"] = bool(self.lib.preview_video(uid))
        d.pop("thumb", None)
        return d

    def job(self, fn, label):
        j = Job(fn, label)
        self.jobs[j.id] = j
        for k in [k for k, v in self.jobs.items() if v.state != "running" and time.time() - v.started > 3600]:
            self.jobs.pop(k, None)
        return {"job": j.id}

    def library_check(self, uid):
        def run(job):
            job.message = "Asking EffectCraft…"
            return self.lib.prepare(uid, check_only=True)
        return self.job(run, "Checking")

    def library_insert(self, uid, comp=None, values=None):
        def run(job):
            it = self.lib.get(uid)
            if not it:
                raise KeyError(uid)
            if it["needsEffectCraft"]:
                job.message = "Rendering with EffectCraft (first time only)…"
            r = self.lib.prepare(uid, comp=comp, values=values)
            f = self.need_fc()
            if r["action"] == "import":
                job.message = "Placing in FilmCraft…"
                placed = f.import_and_place(r["path"])
                return {"message": "%s added at the playhead" % it["name"], "placed": placed, "cached": r.get("cached", False)}
            if r["action"] == "template":
                out = f.install_template(r["path"])
                return {"message": "Template installed and added", "result": out}
            if r["action"] == "presets":
                out = f.x("presets.import", {"path": r["path"]})
                return {"message": "%d presets added to FilmCraft" % len((out or {}).get("imported") or []), "result": out}
            raise ValueError("nothing to do")
        return self.job(run, "Adding")

    # ------------------------------------------------------------ updates
    def update_check(self):
        self.update_result = updater.check(self.cfg)
        return self.update_result

    def update_apply(self):
        res = self.update_result or self.update_check()
        done = updater.apply(res)
        if done["packs"]:
            self.reload_packs()
            try:
                self.install_presets()
            except Exception:
                pass
        self.update_result = None
        return done

    def state(self):
        return {
            "version": VERSION, "codename": CODENAME, "signed": bool(UPDATE_PUBLIC_KEY),
            "config": self.cfg, "connection": self.connection(probe=False) if self.backend else {"connected": False, "error": self.conn_error},
            "filmcraftData": paths.filmcraft_data_dir(), "effectcraft": effectcraft.cli(),
            "packs": self.catalog.summary(), "packIssues": [r for r in self.pack_report if r["level"] != "info"],
            "updateAvailable": bool((updater.state().get("available") or {}).get("app") or (updater.state().get("available") or {}).get("packs")),
            "activeVersion": updater.active_version(),
            "releaseRepo": V.RELEASE_REPO, "channelUrl": updater.channel_url(self.cfg),
        }


def _round(d):
    return {k: round(v, 4) for k, v in d.items()}


def _xml_safe(it):
    """Survives FilmCraft's FCP7 XML export unchanged: Motion/Opacity with uniform scale, plus blur."""
    if not it.get("supported") or it["type"] not in ("animation", "transition"):
        return False
    f = it.get("formulas") or {}
    if any(k in f for k in ("wipe", "wipeAngle", "wipeFeather", "chroma", "twirl", "leak", "brightness")) or it.get("motionTile"):
        return False
    s = f.get("scale")
    if s and s.strip().startswith("[") or (s and "? [" in s) or (s and ": [" in s):
        return False
    return True
