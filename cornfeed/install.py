"""Installing CornFeed as a FilmCraft plugin.

FilmCraft has no plug-in API yet, so "installed into FilmCraft" means the three places FilmCraft
itself reads and the one door it opens to other programs:

1. ``<FilmCraft data>/Effect Presets/CornFeed/*.json``: every animation as a native preset in the
   Effects panel (works with CornFeed closed);
2. the CornFeed panel (this app), started from the app menu or ``cornfeed``, which drives the open
   FilmCraft window through its agent link (Settings › AI Integrations);
3. installed versions under CornFeed's own folder with an atomic ``current`` pointer, so updates
   and rollbacks never leave a half-written install.

Nothing is written into FilmCraft's own program files.
"""

import os
import shutil
import stat
import sys

from . import paths, updater
from .version import VERSION

DESKTOP = """[Desktop Entry]
Type=Application
Name=CornFeed
GenericName=Animation library for FilmCraft
Comment=Browse and apply animations, transitions and your own After Effects templates in FilmCraft
Exec={exe} panel
Icon=cornfeed
Terminal=false
Categories=AudioVideo;Video;AudioVideoEditing;
Keywords=FilmCraft;animation;transitions;presets;mogrt;
StartupWMClass=CornFeed
"""

SHIM = """#!/bin/sh
# CornFeed launcher. Managed by CornFeed's installer and updater (`cornfeed uninstall` removes it).
CF_HOME="${{CORNFEED_HOME:-{home}}}"
PY="${{CORNFEED_PYTHON:-$(command -v python3 || command -v python)}}"
if [ -z "$PY" ]; then echo "CornFeed needs Python 3.8 or newer" >&2; exit 1; fi
exec "$PY" "$CF_HOME/current/cornfeed.pyz" "$@"
"""

CMD = """@echo off
rem CornFeed launcher. Managed by CornFeed's installer and updater.
set /p CFV=<"{home}\\current.txt"
python "{home}\\versions\\%CFV%\\cornfeed.pyz" %*
"""

LIBRARY_README = """CornFeed Library
=================

Drop your own items here (subfolders become categories in CornFeed's Library tab):

  .aep / .aepx            After Effects projects       (rendered through EffectCraft)
  .mogrt / .aegraphic     templates with an AE project  (unpacked, rendered through EffectCraft)
  .ectemplate / .ecproj   EffectCraft templates/projects
  .json / .lottie         Lottie animations             (through EffectCraft)
  .fcgt                   FilmCraft graphics templates
  .prfpset                effect presets
  video, stills, audio    used as they are

Only add files you made or have a licence to use. CornFeed opens standard ZIP containers only; it
never decrypts or unlocks protected files.
"""


def running_pyz():
    a = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else ""
    return a if a.endswith(".pyz") and os.path.isfile(a) else None


def install(src=None, desktop=True):
    src = src or running_pyz()
    out = {"version": VERSION, "steps": []}
    if not src:
        raise updater.UpdateError("run the installer from a cornfeed .pyz, or pass --from path/to/cornfeed.pyz")
    r = updater.install_app(os.path.abspath(src))
    out["steps"].append("installed CornFeed %s (previous: %s)" % (r["installed"], r["previous"] or "none"))
    home = paths.cornfeed_home()
    bindir = paths.bin_dir()
    os.makedirs(bindir, exist_ok=True)
    if paths.platform() == "windows":
        shim = os.path.join(bindir, "cornfeed.cmd")
        with open(shim, "w", encoding="utf-8") as f:
            f.write(CMD.format(home=home))
    else:
        shim = os.path.join(bindir, "cornfeed")
        with open(shim, "w", encoding="utf-8") as f:
            f.write(SHIM.format(home=home))
        os.chmod(shim, os.stat(shim).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    out["launcher"] = shim
    out["steps"].append("launcher: %s" % shim)
    if bindir not in (os.environ.get("PATH") or "").split(os.pathsep):
        out["steps"].append("note: %s is not on your PATH; the app menu entry still works" % bindir)
    if desktop and paths.platform() == "linux":
        out["desktop"] = _desktop_entry(shim)
        out["steps"].append("app menu entry: %s" % out["desktop"])
    if desktop and paths.platform() == "macos":
        out["app"] = _mac_app(shim)
        out["steps"].append("app: %s (in Launchpad and Spotlight)" % out["app"])
    try:
        from . import config, migrate
        out["steps"] += ["renamed: %s" % m for m in migrate.run(config.load())]
    except Exception as e:
        out["steps"].append("old \"Corn Feed\" names not moved: %s" % e)
    lib = paths.user_library_dir()
    os.makedirs(lib, exist_ok=True)
    readme = os.path.join(lib, "README.txt")
    if not os.path.exists(readme):
        with open(readme, "w", encoding="utf-8") as f:
            f.write(LIBRARY_README)
    out["library"] = lib
    out["steps"].append("your library folder: %s" % lib)
    try:
        from .service import Service
        res = Service().install_presets(rescan=True)
        out["presets"] = res
        out["steps"].append("%d presets written to FilmCraft (%s)%s" % (
            res["presets"], res["folder"], ", FilmCraft rescanned" if res["rescanned"] else "; they appear the next time FilmCraft starts"))
        ec = res.get("effectcraft") or {}
        if ec.get("installed"):
            out["steps"].append("EffectCraft panel: %s (open it from EffectCraft's Window menu > CornFeed.jsx)" % ec["path"])
        else:
            out["steps"].append("EffectCraft panel skipped: %s" % ec.get("reason", "EffectCraft not found"))
    except Exception as e:
        out["steps"].append("presets not written: %s" % e)
    return out


def _desktop_entry(shim):
    apps = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"), "applications")
    icons = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"),
                         "icons", "hicolor", "256x256", "apps")
    os.makedirs(apps, exist_ok=True)
    os.makedirs(icons, exist_ok=True)
    import pkgutil
    data = pkgutil.get_data("cornfeed", "ui/icon.png")
    if data:
        with open(os.path.join(icons, "cornfeed.png"), "wb") as f:
            f.write(data)
    path = os.path.join(apps, "cornfeed.desktop")
    with open(path, "w", encoding="utf-8") as f:
        f.write(DESKTOP.format(exe=shim))
    return path


MAC_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>CornFeed</string>
<key>CFBundleDisplayName</key><string>CornFeed</string>
<key>CFBundleIdentifier</key><string>local.cornfeed.panel</string>
<key>CFBundleVersion</key><string>{version}</string>
<key>CFBundleShortVersionString</key><string>{version}</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleExecutable</key><string>CornFeed</string>
<key>CFBundleIconFile</key><string>cornfeed</string>
<key>LSUIElement</key><true/>
</dict></plist>
"""


def _mac_app(shim):
    """~/Applications/CornFeed.app: a tiny launcher bundle that starts the panel (no Dock icon of its own)."""
    import pkgutil
    import subprocess
    app = os.path.join(os.path.expanduser("~"), "Applications", "CornFeed.app")
    macos = os.path.join(app, "Contents", "MacOS")
    res = os.path.join(app, "Contents", "Resources")
    os.makedirs(macos, exist_ok=True)
    os.makedirs(res, exist_ok=True)
    with open(os.path.join(app, "Contents", "Info.plist"), "w", encoding="utf-8") as f:
        f.write(MAC_PLIST.format(version=VERSION))
    exe = os.path.join(macos, "CornFeed")
    with open(exe, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\n# Starts the CornFeed panel (a login shell finds python3 the way Terminal does)\n'
                'exec /bin/sh -lc \'"%s" panel\' >/dev/null 2>&1\n' % shim)
    os.chmod(exe, 0o755)
    png = pkgutil.get_data("cornfeed", "ui/icon.png")
    if png:
        p = os.path.join(res, "cornfeed.png")
        with open(p, "wb") as f:
            f.write(png)
        try:  # an .icns when the system tools are there (they are on every Mac)
            iconset = os.path.join(res, "cornfeed.iconset")
            os.makedirs(iconset, exist_ok=True)
            for size in (16, 32, 128, 256):
                subprocess.run(["sips", "-z", str(size), str(size), p, "--out", os.path.join(iconset, "icon_%dx%d.png" % (size, size))],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            subprocess.run(["iconutil", "-c", "icns", iconset, "-o", os.path.join(res, "cornfeed.icns")],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            shutil.rmtree(iconset, ignore_errors=True)
        except (OSError, subprocess.CalledProcessError):
            pass
    return app


def uninstall(purge=False):
    done = []
    try:
        from . import ecpanel
        done += ecpanel.uninstall()
    except OSError:
        pass
    for name in ("CornFeed.app", "Corn Feed.app"):
        mac_app = os.path.join(os.path.expanduser("~"), "Applications", name)
        if paths.platform() == "macos" and os.path.isdir(mac_app):
            shutil.rmtree(mac_app)
            done.append(mac_app)
    for p in (os.path.join(paths.bin_dir(), "cornfeed"), os.path.join(paths.bin_dir(), "cornfeed.cmd")):
        if os.path.isfile(p):
            os.remove(p)
            done.append(p)
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    for p in (os.path.join(base, "applications", "cornfeed.desktop"), os.path.join(base, "icons", "hicolor", "256x256", "apps", "cornfeed.png")):
        if os.path.isfile(p):
            os.remove(p)
            done.append(p)
    for name in ("CornFeed", "Corn Feed"):
        pdir = os.path.join(paths.filmcraft_presets_dir(), name)
        if os.path.isdir(pdir):
            shutil.rmtree(pdir)
            done.append(pdir)
    if purge:
        for p in (paths.cornfeed_home(), paths.cache_dir(), paths.config_dir()):
            if os.path.isdir(p):
                shutil.rmtree(p)
                done.append(p)
    return {"removed": done, "kept": [] if purge else [paths.cornfeed_home(), paths.config_dir(), paths.user_library_dir()]}
