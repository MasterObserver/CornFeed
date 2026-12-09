"""Signed updates for the app and its packs.

A release publishes a *channel manifest* next to its files (``channel-stable.json`` plus
``channel-stable.json.sig``, an Ed25519 signature over the manifest's exact bytes). CornFeed:

1. downloads the manifest and its signature (HTTPS, or a local folder / ``file://`` for testing);
2. verifies the signature against the public key built into this release, so a hijacked download
   location can't push code; refuses an unsigned channel unless the user allowed it;
3. downloads each newer file, checks size and SHA-256;
4. for the app: runs the new build's ``--self-test`` *before* switching, installs it side by side
   in ``versions/<version>`` and moves the ``current`` pointer atomically, keeping older versions
   for ``cornfeed rollback``;
5. for packs: unpacks into a staging folder, validates the manifest, swaps it in, recompiles the
   FilmCraft preset library and asks a running FilmCraft to rescan.

Manifest::

    {"schema": "cornfeed.channel/1", "channel": "stable", "published": "...",
     "app":   {"version": "0.3.1", "url": "cornfeed-0.3.1.pyz", "sha256": "...", "size": 123,
               "notes": "...", "minFilmCraft": "0.21.0"},
     "packs": [{"id": "cornfeed.starter", "name": "...", "version": "1.1.0",
                "url": "pack-cornfeed.starter-1.1.0.zip", "sha256": "...", "size": 456, "notes": "..."}]}

Relative URLs resolve against the manifest's own URL.
"""

import hashlib
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

from . import config, containers, ed25519, paths, semver
from .version import DEFAULT_UPDATE_URL, UPDATE_PUBLIC_KEY, VERSION

SCHEMA = "cornfeed.channel/1"
MAX_MANIFEST = 1 << 20
MAX_DOWNLOAD = 512 << 20
KEEP_VERSIONS = 3
USER_AGENT = "CornFeed/%s (+FilmCraft edition)" % VERSION


class UpdateError(Exception):
    pass


# ------------------------------------------------------------------ fetching

def _resolve(base, url):
    if not url:
        raise UpdateError("the channel has an entry without a URL")
    if os.path.isabs(url) or url.startswith(("https://", "http://", "file://")):
        return url
    if base.startswith(("https://", "http://", "file://")):
        return urllib.parse.urljoin(base, url)
    return os.path.join(os.path.dirname(base), url)


_SSL = None


def _ssl_context():
    """An HTTPS context that trusts the system's certificates.

    The python.org installer for macOS ships without any (until you run its "Install Certificates"
    command), so when the default store is empty we load certifi if it's there, otherwise the
    macOS system roots exported with ``security``, cached under CornFeed's cache folder.
    """
    global _SSL
    if _SSL is not None:
        return _SSL
    ctx = ssl.create_default_context()
    try:
        empty = not ctx.get_ca_certs() and not ctx.cert_store_stats().get("x509_ca")
    except Exception:
        empty = False
    if empty:
        cafile = None
        try:
            import certifi  # optional, only if the user already has it
            cafile = certifi.where()
        except Exception:
            cafile = None
        if not cafile and sys.platform == "darwin":
            cafile = _macos_roots()
        if cafile:
            try:
                ctx.load_verify_locations(cafile)
            except Exception:
                pass
    _SSL = ctx
    return ctx


def _macos_roots():
    out = os.path.join(paths.cache_dir(), "macos-roots.pem")
    try:
        if os.path.exists(out) and time.time() - os.path.getmtime(out) < 30 * 86400:
            return out
        pem = b""
        for kc in ("/System/Library/Keychains/SystemRootCertificates.keychain",
                   "/Library/Keychains/System.keychain"):
            if os.path.exists(kc):
                r = subprocess.run(["/usr/bin/security", "find-certificate", "-a", "-p", kc],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
                pem += r.stdout
        if b"BEGIN CERTIFICATE" not in pem:
            return None
        os.makedirs(os.path.dirname(out), exist_ok=True)
        tmp = out + ".tmp"
        with open(tmp, "wb") as f:
            f.write(pem)
        os.replace(tmp, out)
        return out
    except Exception:
        return None


def fetch(url, limit=MAX_DOWNLOAD, dest=None):
    """Bytes of ``url`` (or write them to ``dest``). HTTPS, file:// and plain paths only."""
    if url.startswith("http://"):
        host = urllib.parse.urlparse(url).hostname or ""
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise UpdateError("refusing an unencrypted download: %s" % url)
    if url.startswith(("https://", "http://")):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
        try:
            resp = urllib.request.urlopen(req, timeout=60, context=_ssl_context())
        except Exception as e:
            raise UpdateError("download failed: %s (%s)" % (url, e))
        src = resp
    else:
        p = urllib.parse.urlparse(url).path if url.startswith("file://") else url
        p = urllib.request.url2pathname(p) if url.startswith("file://") else p
        try:
            src = open(p, "rb")
        except OSError as e:
            raise UpdateError("can't read %s (%s)" % (p, e))
    with src:
        if dest is None:
            data = src.read(limit + 1)
            if len(data) > limit:
                raise UpdateError("%s is larger than expected" % url)
            return data
        n = 0
        h = hashlib.sha256()
        with open(dest, "wb") as out:
            while True:
                chunk = src.read(1 << 16)
                if not chunk:
                    break
                n += len(chunk)
                if n > limit:
                    raise UpdateError("%s is larger than expected" % url)
                h.update(chunk)
                out.write(chunk)
        return n, h.hexdigest()


def check(cfg=None, public_key=None):
    """Read and verify the channel. Returns {"configured", "app": {...}|None, "packs": [...], ...}."""
    cfg = cfg or config.load()
    url = (cfg.get("updateUrl") or "").strip() or channel_url(cfg)
    if not url:
        return {"configured": False, "current": VERSION,
                "message": "This is a development build: it has no release channel. Install from GitHub to get updates."}
    if not url.endswith(".json"):
        url = url.rstrip("/") + "/channel-%s.json" % (cfg.get("channel") or "stable")
    raw = fetch(url, MAX_MANIFEST)
    key = public_key if public_key is not None else UPDATE_PUBLIC_KEY
    signed = False
    try:
        sig = fetch(url + ".sig", 4096).decode("ascii").strip()
    except UpdateError:
        sig = None
    if key:
        if not sig:
            raise UpdateError("the update channel isn't signed; not trusting it")
        try:
            ok = ed25519.verify(bytes.fromhex(key), raw, bytes.fromhex(sig))
        except ValueError:
            ok = False
        if not ok:
            raise UpdateError("the update channel's signature doesn't match this build's key; not trusting it")
        signed = True
    elif not cfg.get("allowUnsigned"):
        raise UpdateError("this build has no update key and unsigned channels are off (Settings › Updates)")
    try:
        man = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise UpdateError("the channel manifest is not valid JSON")
    if not isinstance(man, dict) or man.get("schema") != SCHEMA:
        raise UpdateError("not a CornFeed channel manifest")
    app = man.get("app") if isinstance(man.get("app"), dict) else None
    res = {"configured": True, "signed": signed, "url": url, "current": VERSION, "published": man.get("published"),
           "app": None, "packs": [], "checked": time.time()}
    if app and semver.newer(app.get("version"), VERSION):
        res["app"] = dict(app, url=_resolve(url, app.get("url")))
    installed = installed_packs()
    for p in man.get("packs") or []:
        if not isinstance(p, dict) or not p.get("id"):
            continue
        have = installed.get(p["id"])
        entry = dict(p, url=_resolve(url, p.get("url")), installed=have)
        if have is None or semver.newer(p.get("version"), have):
            res["packs"].append(entry)
    _write_state({"lastCheck": res["checked"], "available": {"app": (res["app"] or {}).get("version"),
                                                             "packs": [p["id"] for p in res["packs"]]}})
    return res


def channel_url(cfg=None):
    """The built-in channel (the GitHub repo this build came from), for the configured channel."""
    if not DEFAULT_UPDATE_URL:
        return ""
    chan = ((cfg or {}).get("channel") or "stable").strip()
    if chan == "stable":
        return DEFAULT_UPDATE_URL
    return DEFAULT_UPDATE_URL.replace("channel-stable.json", "channel-%s.json" % chan)


def _download_verified(entry, folder):
    url = entry["url"]
    name = os.path.basename(urllib.parse.urlparse(url).path) or "download"
    dest = os.path.join(folder, name)
    limit = int(entry.get("size") or MAX_DOWNLOAD)
    n, digest = fetch(url, min(MAX_DOWNLOAD, limit), dest)
    if entry.get("size") and n != int(entry["size"]):
        raise UpdateError("%s has the wrong size" % name)
    if (entry.get("sha256") or "").lower() != digest:
        raise UpdateError("%s failed its checksum; not installing it" % name)
    return dest


# ------------------------------------------------------------------ app versions

def versions_dir():
    return os.path.join(paths.cornfeed_home(), "versions")


def current_pointer():
    return os.path.join(paths.cornfeed_home(), "current")


def installed_versions():
    try:
        vs = [v for v in os.listdir(versions_dir()) if semver.valid(v) and os.path.isfile(os.path.join(versions_dir(), v, "cornfeed.pyz"))]
    except OSError:
        return []
    return sorted(vs, key=_vkey)


def _vkey(v):
    p = semver.parse(v)
    return (p[0], p[1], p[2], 0 if p[3] else 1, p[3] or [])


def active_version():
    cur = current_pointer()
    try:
        if os.path.islink(cur):
            return os.path.basename(os.readlink(cur).rstrip("/\\"))
        with open(cur + ".txt", "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def activate(version):
    target = os.path.join(versions_dir(), version)
    if not os.path.isfile(os.path.join(target, "cornfeed.pyz")):
        raise UpdateError("version %s is not installed" % version)
    cur = current_pointer()
    if paths.platform() == "windows":
        tmp = cur + ".txt.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(version)
        os.replace(tmp, cur + ".txt")
        return
    tmp = cur + ".new"
    try:
        os.remove(tmp)
    except OSError:
        pass
    os.symlink(os.path.join("versions", version), tmp)
    os.replace(tmp, cur)


def self_test(pyz):
    try:
        p = subprocess.run([sys.executable, pyz, "--self-test"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise UpdateError("the new version could not start: %s" % e)
    try:
        r = json.loads(p.stdout.decode("utf-8").strip().splitlines()[-1])
    except (ValueError, IndexError):
        r = None
    if p.returncode != 0 or not isinstance(r, dict) or not r.get("ok"):
        raise UpdateError("the new version failed its self-test; staying on %s" % VERSION)
    return r


def install_app(pyz_path, version=None):
    """Install a build side by side and switch to it (after its self-test)."""
    r = self_test(pyz_path)
    version = version or r.get("version")
    if not semver.valid(version):
        raise UpdateError("the new build reports no valid version")
    target = os.path.join(versions_dir(), version)
    os.makedirs(target, exist_ok=True)
    tmp = os.path.join(target, "cornfeed.pyz.tmp")
    shutil.copyfile(pyz_path, tmp)
    os.replace(tmp, os.path.join(target, "cornfeed.pyz"))
    previous = active_version()
    activate(version)
    _prune(keep={version, previous})
    return {"installed": version, "previous": previous}


def _prune(keep):
    """Keep the active and previous versions plus the newest others, up to KEEP_VERSIONS."""
    vs = installed_versions()
    room = max(0, KEEP_VERSIONS - len([k for k in keep if k]))
    others = [v for v in vs if v not in keep]
    for v in others[:max(0, len(others) - room)]:
        shutil.rmtree(os.path.join(versions_dir(), v), ignore_errors=True)


def rollback():
    cur = active_version()
    vs = installed_versions()
    older = [v for v in vs if cur is None or semver.cmp(v, cur) < 0]
    if not older:
        raise UpdateError("there is no earlier version to go back to")
    activate(older[-1])
    return {"active": older[-1], "was": cur}


# ------------------------------------------------------------------ packs

def installed_packs():
    out = {}
    root = paths.user_packs_dir()
    try:
        names = os.listdir(root)
    except OSError:
        return out
    for n in names:
        m = os.path.join(root, n, "manifest.json")
        try:
            with open(m, "r", encoding="utf-8") as f:
                d = json.load(f)
            out[d["id"]] = d.get("version", "0.0.0")
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def install_pack_zip(zip_path, expect_id=None):
    """Install (or replace) a pack from a zip with a manifest.json at its root or in one folder."""
    root = paths.user_packs_dir()
    os.makedirs(root, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".stage-", dir=root)
    try:
        containers.extract_plain(zip_path, stage)
        man = None
        base = stage
        if os.path.isfile(os.path.join(stage, "manifest.json")):
            man = os.path.join(stage, "manifest.json")
        else:
            subs = [d for d in os.listdir(stage) if os.path.isdir(os.path.join(stage, d))]
            if len(subs) == 1 and os.path.isfile(os.path.join(stage, subs[0], "manifest.json")):
                base = os.path.join(stage, subs[0])
                man = os.path.join(base, "manifest.json")
        if not man:
            raise UpdateError("the pack has no manifest.json")
        with open(man, "r", encoding="utf-8") as f:
            d = json.load(f)
        pid = d.get("id")
        if d.get("schema") != "cornfeed.pack/1" or not pid or "/" in pid or "\\" in pid or pid.startswith("."):
            raise UpdateError("the pack's manifest is not valid")
        if expect_id and pid != expect_id:
            raise UpdateError("the download is pack %s, expected %s" % (pid, expect_id))
        dest = os.path.join(root, pid)
        old = dest + ".old"
        shutil.rmtree(old, ignore_errors=True)
        if os.path.isdir(dest):
            os.replace(dest, old)
        os.replace(base, dest)
        shutil.rmtree(old, ignore_errors=True)
        return {"id": pid, "version": d.get("version"), "dir": dest}
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def remove_pack(pid):
    dest = os.path.join(paths.user_packs_dir(), pid)
    if not os.path.isdir(dest) or os.path.dirname(os.path.realpath(dest)) != os.path.realpath(paths.user_packs_dir()):
        raise UpdateError("pack %s is not installed" % pid)
    shutil.rmtree(dest)
    return {"removed": pid}


# ------------------------------------------------------------------ applying a check result

def apply(result, app=True, packs=None, log=print):
    """Download and install what ``check`` found. ``packs``: ids to update (None = all)."""
    done = {"app": None, "packs": [], "restart": False}
    with tempfile.TemporaryDirectory(prefix="cornfeed-update-") as tmp:
        # packs first: switching the app swaps the .pyz this process imports from, so after that
        # nothing here may import a module it hasn't loaded yet
        for p in result.get("packs") or []:
            if packs is not None and p["id"] not in packs:
                continue
            log("Downloading pack %s %s…" % (p["id"], p.get("version")))
            f = _download_verified(p, tmp)
            done["packs"].append(install_pack_zip(f, p["id"]))
        if app and result.get("app"):
            log("Downloading CornFeed %s…" % result["app"]["version"])
            f = _download_verified(result["app"], tmp)
            done["app"] = install_app(f, result["app"]["version"])
            done["restart"] = True
    return done


def _state_path():
    return os.path.join(paths.cornfeed_home(), "update-state.json")


def _write_state(d):
    try:
        os.makedirs(paths.cornfeed_home(), exist_ok=True)
        with open(_state_path(), "w", encoding="utf-8") as f:
            json.dump(d, f)
    except OSError:
        pass


def state():
    try:
        with open(_state_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}
