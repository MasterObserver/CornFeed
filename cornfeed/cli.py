"""Command line: ``cornfeed [command]``. Without a command it opens the panel."""

import argparse
import json
import os
import shutil
import sys

from . import config, containers, effectcraft, install, link, paths, updater
from .version import CODENAME, UPDATE_PUBLIC_KEY, VERSION


def _print(obj, as_json):
    if isinstance(obj, str) and not as_json:
        print(obj)
    else:
        print(json.dumps(obj, indent=2, default=str, ensure_ascii=False))


def _service(args):
    from .service import Service
    if getattr(args, "headless", False) or getattr(args, "project", None):
        cli = args.filmcraft_cli or paths.find_tool("filmcraft-cli")
        extra = ["mcp", "--headless"] + (["--project", os.path.abspath(args.project)] if args.project else [])
        svc = Service(prefer="headless", headless_cli=cli)
        svc.backend = link.McpBackend(cli, args=extra)
        from . import fc
        svc.fc = fc.FilmCraft(svc.backend)
        return svc
    return Service(prefer="live")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--self-test"]:
        return self_test()
    if argv[:1] in (["--version"], ["-V"]):
        print("CornFeed %s (%s) for FilmCraft" % (VERSION, CODENAME))
        return 0
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="machine-readable output")
    p = argparse.ArgumentParser(prog="cornfeed", description="CornFeed: an animation library for FilmCraft.", parents=[common])
    sub = p.add_subparsers(dest="cmd")
    _add = sub.add_parser

    def add_parser(name, **kw):
        kw.setdefault("parents", [common])
        return _add(name, **kw)
    sub.add_parser = add_parser

    sp = sub.add_parser("panel", help="open the panel (default)")
    sp.add_argument("--port", type=int, default=0)
    sp.add_argument("--no-window", action="store_true", help="only print the panel's address")
    sp.add_argument("--headless", action="store_true", help="drive a windowless FilmCraft session (demo/testing)")
    sp.add_argument("--project", help="with --headless: open this .fcproj")
    sp.add_argument("--filmcraft-cli")

    si = sub.add_parser("install", help="install CornFeed as a FilmCraft plugin (presets, launcher, menu entry)")
    si.add_argument("--from", dest="src", help="a cornfeed .pyz to install (default: this one)")
    si.add_argument("--no-desktop", action="store_true")
    su = sub.add_parser("uninstall", help="remove CornFeed's launcher, menu entry and FilmCraft presets")
    su.add_argument("--purge", action="store_true", help="also delete installed versions, packs and caches")

    sub.add_parser("presets", help="(re)build the CornFeed presets in FilmCraft and the EffectCraft panel")
    se = sub.add_parser("effectcraft", help="install, refresh or remove the EffectCraft panel (Window > CornFeed.jsx)")
    se.add_argument("action", nargs="?", default="install", choices=["install", "remove", "where"])
    se.add_argument("--force", action="store_true", help="write the panel even if EffectCraft isn't detected")
    sl = sub.add_parser("list", help="list animations and transitions")
    sl.add_argument("query", nargs="?", default="")

    for name, helptext in (("apply", "apply an animation to clips"), ("transition", "put a transition on a cut")):
        sa = sub.add_parser(name, help=helptext)
        sa.add_argument("item", help="item id, e.g. cornfeed.starter/slide-up or slide-up")
        if name == "apply":
            sa.add_argument("--slot", default="in", choices=["in", "out", "loop"])
            sa.add_argument("--clips", type=int, nargs="*")
        sa.add_argument("--duration", type=float)
        sa.add_argument("--ease")
        sa.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="control value")
        sa.add_argument("--project", help="edit a saved .fcproj headlessly (saved back with --save)")
        sa.add_argument("--save", action="store_true")
        sa.add_argument("--headless", action="store_true")
        sa.add_argument("--filmcraft-cli")

    sd = sub.add_parser("doctor", help="check FilmCraft, EffectCraft, packs and updates")
    sd.add_argument("--fix", action="store_true")

    sup = sub.add_parser("update", help="check for and install updates")
    sup.add_argument("--check", action="store_true", help="only check")
    sub.add_parser("rollback", help="go back to the previously installed version")

    spk = sub.add_parser("pack", help="install, remove or build packs")
    spk.add_argument("action", choices=["install", "remove", "build", "list"])
    spk.add_argument("arg", nargs="?")
    spk.add_argument("out", nargs="?")

    slb = sub.add_parser("library", help="your own templates, AE projects and media")
    slb.add_argument("action", choices=["scan", "check", "render", "folders"])
    slb.add_argument("arg", nargs="?")
    slb.add_argument("--out")

    args = p.parse_args(argv)
    if not hasattr(args, "json"):
        args.json = False
    cmd = args.cmd or "panel"
    try:
        return _dispatch(args, cmd, p)
    except BrokenPipeError:
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass
        return 0


def _dispatch(args, cmd, p):
    try:
        if cmd == "panel":
            from . import server
            headless = getattr(args, "headless", False)
            hargs = ["mcp", "--headless"] + (["--project", os.path.abspath(args.project)] if getattr(args, "project", None) else [])
            server.serve(port=getattr(args, "port", 0), open_window=not getattr(args, "no_window", False),
                         prefer="headless" if headless else "live",
                         headless_cli=getattr(args, "filmcraft_cli", None), headless_args=hargs)
            return 0
        if cmd == "install":
            _print(install.install(src=args.src, desktop=not args.no_desktop), args.json)
            return 0
        if cmd == "uninstall":
            _print(install.uninstall(purge=args.purge), args.json)
            return 0
        if cmd == "presets":
            from .service import Service
            _print(Service().install_presets(), args.json)
            return 0
        if cmd == "effectcraft":
            from . import ecpanel
            if args.action == "remove":
                _print({"removed": ecpanel.uninstall()}, args.json)
            elif args.action == "where":
                _print({"settings": paths.effectcraft_settings_dir(), "panel": ecpanel.panel_path(),
                        "installed": ecpanel.installed_version(), "effectcraftFound": paths.effectcraft_installed()}, args.json)
            else:
                from .service import Service
                r = ecpanel.install(Service().packs, force=args.force)
                if not r.get("installed"):
                    raise ValueError("EffectCraft wasn't found. Open it once, or use --force to write the panel anyway (cornfeed effectcraft where shows the folder).")
                _print(r, args.json)
            return 0
        if cmd == "list":
            from .service import Service
            s = Service()
            rows = s.catalog.find(args.query)
            if args.json:
                _print([{k: r.get(k) for k in ("uid", "name", "type", "slots", "supported")} for r in rows], True)
            else:
                for r in sorted(rows, key=lambda r: r["uid"]):
                    flag = "" if r["supported"] else "  (AE/EffectCraft only)"
                    slots = ",".join(r.get("slots") or (["cut"] if r["type"] == "transition" else []))
                    print("%-42s %-28s %s%s" % (r["uid"], r["name"], slots, flag))
            return 0
        if cmd in ("apply", "transition"):
            s = _service(args)
            it = s.catalog.get(args.item)
            if not it:
                raise SystemExit("no item %r (try: cornfeed list)" % args.item)
            controls = {}
            for kv in args.set:
                k, _, v = kv.partition("=")
                try:
                    controls[k] = json.loads(v)
                except ValueError:
                    controls[k] = v
            from . import easing
            ease = easing.ease_index(args.ease) if args.ease else None
            if cmd == "apply":
                r = s.apply(it["uid"], args.slot, args.clips, args.duration, ease, controls or None)
            else:
                r = s.transition(it["uid"], args.duration, ease, controls or None)
            if getattr(args, "save", False) and args.project:
                s.fc.x("file.save", {"path": os.path.abspath(args.project)})
                r["saved"] = os.path.abspath(args.project)
            _print(r, args.json)
            return 0
        if cmd == "doctor":
            _print(doctor(), args.json)
            return 0
        if cmd == "update":
            res = updater.check()
            if args.check or not res.get("configured"):
                _print(res, args.json)
                return 0
            if not res.get("app") and not res.get("packs"):
                _print("CornFeed %s is up to date." % VERSION, args.json)
                return 0
            from .service import Service   # loaded before the switch swaps this .pyz
            done = updater.apply(res)
            if done["packs"] and not done["app"]:
                Service().install_presets()
            # a new app version refreshes FilmCraft's presets and the EffectCraft panel when it starts
            _print(done, args.json)
            return 0
        if cmd == "rollback":
            _print(updater.rollback(), args.json)
            return 0
        if cmd == "pack":
            if args.action == "install":
                r = updater.install_pack_zip(os.path.expanduser(args.arg))
                from .service import Service
                Service().install_presets()
                _print(r, args.json)
            elif args.action == "remove":
                _print(updater.remove_pack(args.arg), args.json)
            elif args.action == "list":
                from .service import Service
                _print(Service().catalog.summary(), args.json)
            else:
                from . import packtool
                _print(packtool.build(args.arg, args.out), args.json)
            return 0
        if cmd == "library":
            from . import library
            cfg = config.load()
            lib = library.Library(cfg.get("libraryFolders") or [paths.user_library_dir()])
            if args.action == "folders":
                _print(lib.folders, args.json)
                return 0
            items = lib.scan()
            if args.action == "scan":
                for it in items:
                    print("%-20s %-14s %s" % (it["uid"], it["kind"], it["file"]))
                return 0
            target = args.arg
            match = [i for i in items if target in (i["uid"], i["name"], i["file"])]
            if not match:
                raise SystemExit("no library item %r" % target)
            if args.action == "check":
                _print(lib.prepare(match[0]["uid"], check_only=True), True)
            else:
                r = lib.prepare(match[0]["uid"])
                if args.out and r.get("path"):
                    shutil.copyfile(r["path"], args.out)
                    r["copied"] = args.out
                _print(r, True)
            return 0
    except (updater.UpdateError, containers.ContainerError, effectcraft.EffectCraftError, link.LinkError) as e:
        print("cornfeed: %s" % e, file=sys.stderr)
        return 1
    except Exception as e:
        from . import fc
        if isinstance(e, (fc.FCError, KeyError, ValueError)):
            print("cornfeed: %s" % str(e).strip("'"), file=sys.stderr)
            return 1
        raise
    p.print_help()
    return 2


def doctor():
    rep = {"version": VERSION, "signedUpdates": bool(UPDATE_PUBLIC_KEY), "python": sys.version.split()[0]}
    rep["filmcraftData"] = paths.filmcraft_data_dir()
    rep["filmcraftDataExists"] = os.path.isdir(paths.filmcraft_data_dir())
    rep["filmcraftCli"] = paths.find_tool("filmcraft-cli")
    c = link.read_connection()
    rep["agentLink"] = ("published on port %d" % c["port"]) if c else "off (FilmCraft closed, or Settings › AI Integrations › Let AI agents use this window is off)"
    try:
        b = link.connect("live")
        rep["filmcraft"] = b.describe()
        b.close()
    except link.LinkError as e:
        rep["filmcraft"] = "not connected: %s" % e
    rep["effectcraftCli"] = effectcraft.cli() or "not found (needed for .aep / .mogrt / .aegraphic / .ectemplate)"
    pdir = os.path.join(paths.filmcraft_presets_dir(), "CornFeed")
    rep["presetLibrary"] = sorted(os.listdir(pdir)) if os.path.isdir(pdir) else "not installed (run: cornfeed presets)"
    from . import ecpanel
    rep["effectcraftPanel"] = ecpanel.panel_path() if os.path.isfile(ecpanel.panel_path()) else (
        "not installed (run: cornfeed presets)" if paths.effectcraft_installed() else "EffectCraft not found")
    rep["installedVersions"] = updater.installed_versions()
    rep["activeVersion"] = updater.active_version()
    cfg = config.load()
    rep["updateUrl"] = cfg.get("updateUrl") or "not set"
    rep["libraryFolders"] = cfg.get("libraryFolders")
    return rep


def self_test():
    """Quick health check the updater runs on a new build before switching to it."""
    from . import bake as B, ed25519, formulas, packs
    from .service import builtin_packs_dir
    ok = True
    try:
        assert formulas.evaluate("a > 0.5 ? [1, 2*c.x] : 3", {"a": 1.0, "c": {"x": 2.0}}) == [1.0, 4.0]
        ps, rep = packs.discover([(builtin_packs_dir(), "builtin")])
        assert ps and all(p["items"] for p in ps)
        it = packs.Catalog(ps).get("cornfeed.starter/slide-up")
        baked = B.bake([B.Contribution(it, "in")], 1.0, 30.0)
        assert baked.get("py")
        sk = bytes(range(32))
        assert ed25519.verify(ed25519.public_key(sk), b"cornfeed", ed25519.sign(sk, b"cornfeed"))
    except Exception as e:  # pragma: no cover - reported to the updater
        ok = False
        print(json.dumps({"ok": False, "version": VERSION, "error": repr(e)}))
        return 1
    print(json.dumps({"ok": ok, "version": VERSION}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
