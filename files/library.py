"""The user's own library: folders of After Effects projects, templates, EffectCraft files and media.

Point CornFeed at any folders (Settings › Library). Each file becomes a browsable item with a
thumbnail; "prepare" turns it into something FilmCraft can use, cached so it happens once:

| file                                   | becomes                                                    |
|----------------------------------------|------------------------------------------------------------|
| .mogrt .aegraphic .aeproject (.zip)    | unpacked -> its .aep -> EffectCraft -> ProRes 4444 movie    |
| .aep .aepx                             | EffectCraft -> ProRes 4444 movie                           |
| .ectemplate (+ field values)           | EffectCraft template render -> movie                       |
| .ecproj                                | EffectCraft render of the chosen comp -> movie             |
| Lottie .json / .lottie                 | EffectCraft Lottie import -> movie                         |
| .fcgt                                  | installed as a FilmCraft graphics template                  |
| .prfpset, FilmCraft preset .json       | added to FilmCraft's preset library                        |
| video, stills, audio                   | imported as they are                                       |
"""

import hashlib
import json
import os
import shutil
import subprocess
import threading

from . import containers, effectcraft, paths

MEDIA_VIDEO = (".mov", ".mp4", ".m4v", ".mxf", ".webm", ".mkv", ".avi", ".gif")
MEDIA_IMAGE = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".exr", ".dpx", ".webp", ".bmp", ".tga", ".psd", ".svg")
MEDIA_AUDIO = (".wav", ".mp3", ".aif", ".aiff", ".flac", ".m4a", ".ogg", ".opus")
AE_TEMPLATE = (".mogrt", ".aegraphic", ".aeproject")
AE_PROJECT = (".aep", ".aepx")
SKIP_DIRS = {"__MACOSX", ".git", "Adobe After Effects Auto-Save", "cache", "previews"}
MAX_FILES = 50000


def classify(path):
    n = path.lower()
    if n.endswith(AE_TEMPLATE):
        return "ae-template"
    if n.endswith(AE_PROJECT):
        return "ae-project"
    if n.endswith(".ectemplate"):
        return "ectemplate"
    if n.endswith(".ecproj"):
        return "ecproj"
    if n.endswith(".lottie"):
        return "lottie"
    if n.endswith(".fcgt"):
        return "fcgt"
    if n.endswith(".prfpset"):
        return "prfpset"
    if n.endswith(".json"):
        return _json_kind(path)
    if n.endswith(".zip"):
        try:
            names = containers.listing(path)
        except containers.ContainerError:
            return None
        return "ae-template" if any(x.lower().endswith(AE_PROJECT) for x in names) else None
    if n.endswith(MEDIA_VIDEO):
        return "video"
    if n.endswith(MEDIA_IMAGE):
        return "image"
    if n.endswith(MEDIA_AUDIO):
        return "audio"
    return None


def _json_kind(path):
    try:
        if os.path.getsize(path) > (64 << 20):
            return None
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(d, dict):
        if d.get("format") == "filmcraft.effect-presets":
            return "fcpresets"
        if "layers" in d and ("v" in d or "fr" in d) and "w" in d:
            return "lottie"
    return None


def file_key(path, extra=""):
    st = os.stat(path)
    h = hashlib.sha256()
    h.update(os.path.realpath(path).encode())
    h.update(("%d:%d:%s" % (st.st_size, int(st.st_mtime), extra)).encode())
    return h.hexdigest()[:24]


class Library:
    def __init__(self, folders, cache_root=None):
        self.folders = [os.path.abspath(os.path.expanduser(f)) for f in folders]
        # renders go where a sandboxed (Flatpak) EffectCraft can write them and FilmCraft can read them
        self.cache = cache_root or (os.path.join(paths.shared_render_dir(), ".cornfeed")
                                    if effectcraft.sandboxed() else os.path.join(paths.cache_dir(), "library"))
        self.items = {}
        self._lock = threading.Lock()
        self._tags = self._load_tags()

    # ------------------------------------------------------------ scanning
    def scan(self):
        items = {}
        count = 0
        for root in self.folders:
            if not os.path.isdir(root):
                continue
            for dp, dn, fn in os.walk(root):
                dn[:] = sorted(d for d in dn if d not in SKIP_DIRS and not d.startswith(".") and not d.endswith(".d"))
                rel_dir = os.path.relpath(dp, root)
                for n in sorted(fn):
                    if n.startswith("."):
                        continue
                    count += 1
                    if count > MAX_FILES:
                        break
                    p = os.path.join(dp, n)
                    kind = classify(p)
                    if not kind:
                        continue
                    uid = "lib:" + hashlib.sha1(os.path.realpath(p).encode()).hexdigest()[:16]
                    category = os.path.basename(root) if rel_dir == "." else rel_dir.replace(os.sep, " / ")
                    items[uid] = {
                        "uid": uid, "name": os.path.splitext(n)[0], "file": p, "kind": kind,
                        "category": category, "root": root, "size": _size(p),
                        "needsEffectCraft": kind in ("ae-template", "ae-project", "ectemplate", "ecproj", "lottie"),
                        "tags": list(self._tags.get(uid, [])),
                    }
        with self._lock:
            self.items = items
        return list(items.values())

    def get(self, uid):
        return self.items.get(uid)

    # ------------------------------------------------------------ details
    def details(self, uid):
        it = self.items.get(uid)
        if not it:
            raise KeyError(uid)
        d = dict(it)
        if it["kind"] == "ae-template":
            meta = containers.read_json_member(it["file"]) or {}
            d["template"] = template_info(meta)
            if d["template"].get("name"):
                d["title"] = d["template"]["name"]
            try:
                d["contents"] = containers.listing(it["file"])[:200]
            except containers.ContainerError as e:
                d["error"] = str(e)
        d["thumb"] = self.thumbnail(uid)
        d["effectcraft"] = effectcraft.available()
        return d

    def thumbnail(self, uid):
        it = self.items.get(uid)
        if not it:
            return None
        out_dir = os.path.join(self.cache, "thumbs")
        os.makedirs(out_dir, exist_ok=True)
        out = os.path.join(out_dir, file_key(it["file"], "thumb") + ".jpg")
        if os.path.isfile(out):
            return out
        kind = it["kind"]
        try:
            if kind == "image" and it["file"].lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
                return it["file"]
            if kind in ("video", "image"):
                return _ffmpeg_thumb(it["file"], out)
            if kind == "ae-template":
                r = containers.read_member(it["file"], lambda b: b.endswith((".png", ".jpg", ".jpeg")) and ("thumb" in b or "poster" in b or "preview" in b))
                if not r:
                    r = containers.read_member(it["file"], lambda b: b.endswith((".png", ".jpg", ".jpeg")), limit=8 << 20)
                if r:
                    ext = os.path.splitext(r[0])[1]
                    out2 = out[:-4] + ext
                    with open(out2, "wb") as f:
                        f.write(r[1])
                    return out2
                r = containers.read_member(it["file"], lambda b: b.endswith((".mp4", ".mov")), limit=256 << 20)
                if r:
                    tmp = out[:-4] + os.path.splitext(r[0])[1]
                    with open(tmp, "wb") as f:
                        f.write(r[1])
                    return _ffmpeg_thumb(tmp, out)
            if kind == "ectemplate":
                r = containers.read_member(it["file"], lambda b: b == "poster.png")
                if r:
                    with open(out[:-4] + ".png", "wb") as f:
                        f.write(r[1])
                    return out[:-4] + ".png"
        except (OSError, containers.ContainerError):
            return None
        return None

    def preview_video(self, uid):
        """A preview movie stored inside a template, if it has one (for hover previews)."""
        it = self.items.get(uid)
        if not it or it["kind"] != "ae-template":
            return None
        out_dir = os.path.join(self.cache, "previews")
        os.makedirs(out_dir, exist_ok=True)
        base = os.path.join(out_dir, file_key(it["file"], "preview"))
        for ext in (".mp4", ".mov"):
            if os.path.isfile(base + ext):
                return base + ext
        try:
            r = containers.read_member(it["file"], lambda b: b.endswith((".mp4", ".mov")), limit=256 << 20)
        except containers.ContainerError:
            return None
        if not r:
            return None
        p = base + os.path.splitext(r[0])[1]
        with open(p, "wb") as f:
            f.write(r[1])
        return p

    # ------------------------------------------------------------ preparing
    def prepare(self, uid, comp=None, values=None, check_only=False, alpha=True):
        """Make an item usable in FilmCraft. Returns {"action": ..., ...} describing what to do next."""
        it = self.items.get(uid)
        if not it:
            raise KeyError(uid)
        kind, src = it["kind"], it["file"]
        if kind in ("video", "image", "audio"):
            return {"action": "import", "path": src}
        if kind == "fcgt":
            return {"action": "template", "path": src}
        if kind in ("prfpset", "fcpresets"):
            return {"action": "presets", "path": src}
        key = file_key(src, json.dumps([comp, values, alpha], sort_keys=True))
        work = os.path.join(self.cache, "work", key)
        out = os.path.join(self.cache, "renders", key + (".mov" if alpha else ".mp4"))
        if os.path.isfile(out) and not check_only:
            return {"action": "import", "path": out, "cached": True}
        os.makedirs(work, exist_ok=True)
        if kind in ("ae-template", "ae-project"):
            aep = src
            if kind == "ae-template":
                containers.extract(src, os.path.join(work, "x"))
                found = containers.find_projects(os.path.join(work, "x"))
                if not found:
                    raise containers.ContainerError("no After Effects project inside this file. It may be a Premiere-made "
                                                    "template or a format CornFeed can't open.")
                aep = found[0]
            report = effectcraft.check_aep(aep)
            if check_only:
                return {"action": "check", "compat": report}
            proj = os.path.join(work, "project.ecproj")
            res = effectcraft.convert_aep(aep, proj)
            comp = comp or _first_comp(res)
        elif kind == "ecproj":
            proj = src
        elif kind == "lottie":
            proj = os.path.join(work, "lottie.ecproj")
            res = effectcraft.import_lottie(src, proj)
            comp = comp or (res.get("comp") if isinstance(res, dict) else None)
        elif kind == "ectemplate":
            if check_only:
                return {"action": "check", "compat": {"level": "exact", "losses": {}}}
            os.makedirs(os.path.dirname(out), exist_ok=True)
            effectcraft.render_template(src, values, out, alpha=alpha)
            return {"action": "import", "path": out}
        else:
            raise ValueError("can't prepare %s" % kind)
        if check_only:
            return {"action": "check", "compat": {"level": "exact", "losses": {}}}
        os.makedirs(os.path.dirname(out), exist_ok=True)
        effectcraft.render(proj, comp, out, alpha=alpha)
        if not os.path.isfile(out):
            raise effectcraft.EffectCraftError("EffectCraft finished without writing the movie")
        return {"action": "import", "path": out, "comp": comp}

    def add_folder(self, folder):
        f = os.path.abspath(os.path.expanduser(folder))
        if f not in self.folders:
            self.folders.append(f)
        return self.folders

    def clear_cache(self):
        shutil.rmtree(self.cache, ignore_errors=True)

    # ------------------------------------------------------------ tags
    def _tags_file(self):
        return os.path.join(self.cache, "tags.json")

    def _load_tags(self):
        try:
            with open(self._tags_file(), "r", encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_tags(self):
        os.makedirs(os.path.dirname(self._tags_file()), exist_ok=True)
        tmp = self._tags_file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._tags, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self._tags_file())

    def get_tags(self, uid):
        return list(self._tags.get(uid, []))

    def set_tags(self, uid, tags):
        tags = [str(t).strip() for t in tags if str(t).strip()]
        with self._lock:
            if tags:
                self._tags[uid] = tags
            else:
                self._tags.pop(uid, None)
            self._save_tags()
        return tags

    def all_tags(self):
        """Every tag in use, with counts."""
        counts = {}
        for tags in self._tags.values():
            for t in tags:
                counts[t] = counts.get(t, 0) + 1
        return counts

    def search_by_tags(self, tags):
        """Return uids of items that have ALL the given tags."""
        tags = set(t.lower() for t in tags)
        return [uid for uid, item_tags in self._tags.items() if tags <= set(t.lower() for t in item_tags)]


def _first_comp(res):
    if isinstance(res, dict):
        comps = res.get("comps") or []
        if comps:
            c = comps[0]
            return c.get("name") if isinstance(c, dict) else c
    return None


def _size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def _ffmpeg_thumb(src, out):
    ff = shutil.which("ffmpeg")
    if not ff:
        return None
    try:
        subprocess.run([ff, "-y", "-loglevel", "error", "-ss", "0.5", "-i", src, "-frames:v", "1", "-vf", "scale=480:-2", out],
                       timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not os.path.isfile(out):
        try:
            subprocess.run([ff, "-y", "-loglevel", "error", "-i", src, "-frames:v", "1", "-vf", "scale=480:-2", out],
                           timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return None
    return out if os.path.isfile(out) else None


def template_info(meta):
    """Display information from a template's definition document (name, editable fields).

    Reads only plain JSON fields and tolerates any shape: unknown layouts give an empty result.
    """
    info = {"name": None, "fields": []}
    if not isinstance(meta, dict):
        return info
    for k in ("capsuleName", "name", "title"):
        v = meta.get(k)
        if isinstance(v, str) and v.strip():
            info["name"] = v.strip()
            break
        if isinstance(v, dict):
            s = v.get("strDB") or v.get("value")
            if isinstance(s, list) and s and isinstance(s[0], dict) and isinstance(s[0].get("str"), str):
                info["name"] = s[0]["str"]
                break
    seen = 0

    def label(x):
        for k in ("uiName", "label", "name"):
            v = x.get(k)
            if isinstance(v, str):
                return v
            if isinstance(v, dict):
                s = v.get("strDB")
                if isinstance(s, list) and s and isinstance(s[0], dict) and isinstance(s[0].get("str"), str):
                    return s[0]["str"]
        return None

    def walk(x, depth=0):
        nonlocal seen
        if depth > 12 or seen > 200:
            return
        if isinstance(x, dict):
            if ("uiName" in x or "label" in x) and ("type" in x or "value" in x):
                lb = label(x)
                if lb:
                    info["fields"].append({"label": lb, "type": str(x.get("type", "")), "value": _plain(x.get("value"))})
                    seen += 1
            for v in x.values():
                walk(v, depth + 1)
        elif isinstance(x, list):
            for v in x:
                walk(v, depth + 1)

    walk(meta.get("clientControls", meta))
    return info


def _plain(v):
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, dict):
        for k in ("strDB", "str", "value"):
            if k in v:
                return _plain(v[k])
    if isinstance(v, list) and v:
        return _plain(v[0])
    return None
