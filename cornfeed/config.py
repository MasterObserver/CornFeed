"""User settings (``config.json`` in the config folder). Unknown keys are kept."""

import json
import os
import threading

from . import paths

DEFAULTS = {
    "updateUrl": "",            # channel manifest URL; empty = updates not configured
    "channel": "stable",
    "autoCheck": True,
    "allowUnsigned": False,     # accept channels with no signature (only for your own local testing)
    "libraryFolders": [],
    "extraPackFolders": [],
    "effectcraftCli": "",
    "filmcraftCli": "",
    "fps": 30.0,
    "liveRetime": True,
    "motionBlur": True,
    "theme": "dark",
    "favorites": [],
    "recent": [],
}

_lock = threading.Lock()


def path():
    return os.path.join(paths.config_dir(), "config.json")


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(path(), "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            cfg.update(d)
    except (OSError, ValueError):
        pass
    if not cfg.get("libraryFolders"):
        cfg["libraryFolders"] = [paths.user_library_dir()]
    return cfg


def save(cfg):
    with _lock:
        os.makedirs(paths.config_dir(), exist_ok=True)
        tmp = path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, path())


def update(changes):
    cfg = load()
    for k, v in (changes or {}).items():
        if k in DEFAULTS:
            cfg[k] = v
    save(cfg)
    return cfg
