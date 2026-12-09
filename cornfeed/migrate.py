"""Moving installs from the old two-word name ("Corn Feed", up to 0.4) to "CornFeed" (0.5).

Runs on every start of the panel and on install; each step does nothing once it's done:

- ``~/Documents/Corn Feed Library`` becomes ``~/Documents/CornFeed Library`` (config updated),
- ``~/Videos/Corn Feed Renders`` becomes ``~/Videos/CornFeed Renders`` (a render cache),
- ``~/Applications/Corn Feed.app`` is replaced by ``CornFeed.app`` (macOS),
- the Linux app-menu entry gets the new name,
- FilmCraft's ``Effect Presets/Corn Feed`` folder goes (the presets are rewritten under ``CornFeed``).

The internal data folder (``~/Library/Application Support/Corn Feed`` on macOS) keeps its name on
purpose: versions, state and packs stay where 0.4's updater put them.
"""

import os
import shutil

from . import paths

OLD = "Corn Feed"
NEW = "CornFeed"


def _renamed(old, new):
    """Rename ``old`` to ``new`` when only the old one exists. True when it moved."""
    if os.path.isdir(old) and not os.path.exists(new):
        try:
            os.rename(old, new)
            return True
        except OSError:
            return False
    return False


def folders(cfg=None):
    """The user-visible folders (fast; safe to run before the library is scanned)."""
    done = []
    new_lib = paths.user_library_dir()
    old_lib = os.path.join(os.path.dirname(new_lib), OLD + " Library")
    if _renamed(old_lib, new_lib):
        done.append("%s -> %s" % (old_lib, new_lib))
        readme = os.path.join(new_lib, "README.txt")
        try:
            with open(readme, "r", encoding="utf-8") as f:
                text = f.read()
            if text.startswith(OLD + " Library\n"):
                from .install import LIBRARY_README
                with open(readme, "w", encoding="utf-8") as f:
                    f.write(LIBRARY_README)
        except OSError:
            pass
    if cfg is not None:
        folders_cfg = list(cfg.get("libraryFolders") or [])
        fixed = [new_lib if os.path.normpath(f) == os.path.normpath(old_lib) else f for f in folders_cfg]
        if fixed != folders_cfg:
            cfg["libraryFolders"] = fixed
            try:
                from . import config
                config.save(cfg)
            except Exception:
                pass
            done.append("library folder setting updated")
    new_r = paths.shared_render_dir()
    old_r = os.path.join(os.path.dirname(new_r), OLD + " Renders")
    if _renamed(old_r, new_r):
        done.append("%s -> %s" % (old_r, new_r))
    return done


def installed():
    """The app launcher and the old preset folder (run in the background after an update)."""
    done = []
    shim = os.path.join(paths.bin_dir(), "cornfeed")
    if paths.platform() == "macos":
        old_app = os.path.join(os.path.expanduser("~"), "Applications", OLD + ".app")
        if os.path.isdir(old_app):
            from .install import _mac_app
            if os.path.isfile(shim):
                _mac_app(shim)
            shutil.rmtree(old_app, ignore_errors=True)
            done.append("%s -> %s.app" % (old_app, NEW))
    elif paths.platform() == "linux":
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        entry = os.path.join(base, "applications", "cornfeed.desktop")
        try:
            with open(entry, "r", encoding="utf-8") as f:
                text = f.read()
            if "Name=" + OLD in text:
                with open(entry, "w", encoding="utf-8") as f:
                    f.write(text.replace("Name=" + OLD, "Name=" + NEW))
                done.append("app menu entry renamed")
        except OSError:
            pass
    try:
        old_presets = os.path.join(paths.filmcraft_presets_dir(), OLD)
        if os.path.isdir(old_presets):
            # only CornFeed ever wrote here: one JSON file per pack
            if all(n.endswith(".json") for n in os.listdir(old_presets)):
                shutil.rmtree(old_presets)
                done.append("removed %s (presets now live in %s)" % (old_presets, NEW))
    except OSError:
        pass
    return done


def run(cfg=None):
    return folders(cfg) + installed()
