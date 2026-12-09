"""Where FilmCraft, EffectCraft and CornFeed keep things on this machine."""

import os
import shutil
import sys


def _home():
    return os.path.expanduser("~")


def platform():
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def craft_data_dir(app, env_var):
    """The data folder of a Craft app (FilmCraft: ``filmcraft``), honouring its override variable."""
    v = os.environ.get(env_var)
    if v:
        return os.path.abspath(os.path.expanduser(v))
    plat = platform()
    title = {"filmcraft": "FilmCraft", "effectcraft": "EffectCraft"}.get(app, app)
    if plat == "windows":
        return os.path.join(os.environ.get("APPDATA") or os.path.join(_home(), "AppData", "Roaming"), title)
    if plat == "macos":
        return os.path.join(_home(), "Library", "Application Support", title)
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(_home(), ".local", "share")
    native = os.path.join(base, app)
    # Flatpak installs (Steam Deck, most immutable distros) keep data inside the app's sandbox folder
    flat = os.path.join(_home(), ".var", "app", "ai.storyteller." + app, "data", app)
    if os.path.isdir(flat) and not os.path.isfile(os.path.join(native, "preferences.json")):
        return flat
    return native


def filmcraft_data_dir():
    return craft_data_dir("filmcraft", "FILMCRAFT_DATA_DIR")


def effectcraft_data_dir():
    return craft_data_dir("effectcraft", "EFFECTCRAFT_DATA_DIR")


def effectcraft_settings_dir():
    """EffectCraft's settings folder (Scripts/, ScriptUI Panels/ live here).

    macOS ~/Library/Application Support/EffectCraft, Windows %APPDATA%\\EffectCraft, Linux
    $XDG_CONFIG_HOME/effectcraft, or the Flatpak's ~/.var/app/ai.storyteller.effectcraft/config/effectcraft.
    """
    v = os.environ.get("EFFECTCRAFT_SETTINGS_DIR")
    if v:
        return os.path.abspath(os.path.expanduser(v))
    plat = platform()
    if plat == "windows":
        return os.path.join(os.environ.get("APPDATA") or os.path.join(_home(), "AppData", "Roaming"), "EffectCraft")
    if plat == "macos":
        return os.path.join(_home(), "Library", "Application Support", "EffectCraft")
    native = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(_home(), ".config"), "effectcraft")
    flat = os.path.join(_home(), ".var", "app", "ai.storyteller.effectcraft", "config", "effectcraft")
    if not os.path.isdir(native) and (os.path.isdir(os.path.dirname(flat)) or flatpak_app("ai.storyteller.effectcraft")):
        return flat
    return native


def effectcraft_installed():
    """Whether EffectCraft looks installed here (its settings folder, its CLI, or its Flatpak)."""
    if os.path.isdir(effectcraft_settings_dir()) or find_tool("effectcraft-cli") or find_tool("effectcraft"):
        return True
    return os.path.isdir(os.path.join(_home(), ".var", "app", "ai.storyteller.effectcraft")) or flatpak_app("ai.storyteller.effectcraft")


def filmcraft_presets_dir():
    return os.path.join(filmcraft_data_dir(), "Effect Presets")


def filmcraft_templates_dir():
    return os.path.join(filmcraft_data_dir(), "Graphics Templates")


def cornfeed_home():
    """CornFeed's own install and data root (versions, packs, library cache, state)."""
    v = os.environ.get("CORNFEED_HOME")
    if v:
        return os.path.abspath(os.path.expanduser(v))
    plat = platform()
    if plat == "windows":
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(_home(), "AppData", "Local"), "CornFeed")
    if plat == "macos":
        # keeps its 0.4 name: updates from older versions install into this same folder
        return os.path.join(_home(), "Library", "Application Support", "Corn Feed")
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(_home(), ".local", "share")
    return os.path.join(base, "cornfeed")


def config_dir():
    v = os.environ.get("CORNFEED_CONFIG")
    if v:
        return os.path.abspath(os.path.expanduser(v))
    if platform() == "linux":
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(_home(), ".config")
        return os.path.join(base, "cornfeed")
    return os.path.join(cornfeed_home(), "config")


def cache_dir():
    if platform() == "linux":
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(_home(), ".cache")
        return os.path.join(base, "cornfeed")
    return os.path.join(cornfeed_home(), "cache")


def user_packs_dir():
    return os.path.join(cornfeed_home(), "packs")


def user_library_dir():
    """Default folder for the user's own items (AE projects, templates, media). Visible on purpose."""
    docs = os.path.join(_home(), "Documents")
    return os.path.join(docs if os.path.isdir(docs) else _home(), "CornFeed Library")


def bin_dir():
    if platform() == "windows":
        return os.path.join(cornfeed_home(), "bin")
    return os.path.join(_home(), ".local", "bin")


def find_tool(name, extra=()):
    """A Craft command-line tool: PATH, then the usual install folders."""
    exe = name + (".exe" if platform() == "windows" else "")
    p = shutil.which(exe)
    if p:
        return p
    cands = list(extra)
    plat = platform()
    title = {"filmcraft-cli": "FilmCraft", "effectcraft-cli": "EffectCraft", "filmcraft": "FilmCraft", "effectcraft": "EffectCraft"}.get(name, "")
    if plat == "windows" and title:
        la = os.environ.get("LOCALAPPDATA", "")
        cands += [os.path.join(la, "Programs", "ArtCraft", title, exe), os.path.join("C:\\Program Files", "ArtCraft", title, exe)]
    elif plat == "macos" and title:
        cands += ["/Applications/%s.app/Contents/MacOS/%s" % (title, name),
                  os.path.join(_home(), "Applications", "%s.app" % title, "Contents", "MacOS", name),
                  os.path.join(_home(), "bin", name), "/usr/local/bin/" + name, "/opt/homebrew/bin/" + name]
    else:
        cands += ["/usr/bin/" + name, "/usr/local/bin/" + name, "/opt/%s/%s" % (title or name, name), os.path.join(_home(), ".local", "bin", name)]
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


FLATPAK_IDS = {"filmcraft-cli": "ai.storyteller.filmcraft", "effectcraft-cli": "ai.storyteller.effectcraft"}


def flatpak_app(app_id):
    """Whether a Flatpak app is installed (user or system), without running it."""
    for root in (os.path.join(_home(), ".local", "share", "flatpak", "app"), "/var/lib/flatpak/app"):
        if os.path.isdir(os.path.join(root, app_id)):
            return True
    return False


def tool_cmd(name, override=None):
    """The command (as a list) that runs a Craft CLI: an override, a native install, or the Flatpak's."""
    if override and os.path.isfile(override):
        return [override]
    p = find_tool(name)
    if p:
        return [p]
    app_id = FLATPAK_IDS.get(name)
    if app_id and platform() == "linux" and flatpak_app(app_id) and shutil.which("flatpak"):
        return ["flatpak", "run", "--command=" + name, app_id]
    return None


def is_flatpak_cmd(cmd):
    return bool(cmd) and os.path.basename(cmd[0]) == "flatpak"


def shared_render_dir():
    """A folder both Flatpak'd Craft apps can read and write (EffectCraft's sandbox allows ~/Videos)."""
    for d in ("Videos", "Movies", "Documents"):
        base = os.path.join(_home(), d)
        if os.path.isdir(base):
            return os.path.join(base, "CornFeed Renders")
    return os.path.join(cache_dir(), "renders")
