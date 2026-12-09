#!/usr/bin/env python3
"""Build a Corn Feed release into dist/:

    python3 tools/build.py [--key-file signing.key | --public-key HEX] [--version X.Y.Z]

- dist/cornfeed-<version>.pyz     the whole app in one file (Python 3.8+, no dependencies)
- dist/pack-<id>-<version>.zip    each bundled pack, for pack-only updates
- dist/install.sh                 the one-line installer
- dist/SHA256SUMS

With a key the public half is built into the app, so it only accepts channels signed by you.
"""
import argparse
import hashlib
import os
import re
import shutil
import sys
import tempfile
import zipapp

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file")
    ap.add_argument("--public-key")
    ap.add_argument("--version")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""),
                    help="owner/repo the releases live in (the workflow passes GITHUB_REPOSITORY)")
    a = ap.parse_args()
    from cornfeed import ed25519, packtool
    pub = a.public_key or ""
    if a.key_file:
        with open(os.path.expanduser(a.key_file)) as f:
            pub = ed25519.public_key(bytes.fromhex(f.read().strip())).hex()
    elif os.environ.get("CORNFEED_SIGNING_KEY"):
        pub = ed25519.public_key(bytes.fromhex(os.environ["CORNFEED_SIGNING_KEY"].strip())).hex()
    os.makedirs(a.out, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "app")
        shutil.copytree(os.path.join(ROOT, "cornfeed"), os.path.join(src, "cornfeed"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        vpath = os.path.join(src, "cornfeed", "version.py")
        with open(vpath) as f:
            v = f.read()
        if a.version:
            v = re.sub(r'VERSION = "[^"]*"', 'VERSION = "%s"' % a.version, v)
        v = re.sub(r'UPDATE_PUBLIC_KEY = "[^"]*"', 'UPDATE_PUBLIC_KEY = "%s"' % pub, v)
        base = "https://github.com/%s/releases/latest/download/" % a.repo if a.repo else ""
        v = re.sub(r'RELEASE_REPO = "[^"]*"', 'RELEASE_REPO = "%s"' % a.repo, v)
        v = re.sub(r'DEFAULT_UPDATE_URL = "[^"]*"', 'DEFAULT_UPDATE_URL = "%s"' % (base + "channel-stable.json" if base else ""), v)
        with open(vpath, "w") as f:
            f.write(v)
        version = re.search(r'VERSION = "([^"]*)"', v).group(1)
        with open(os.path.join(src, "__main__.py"), "w") as f:
            f.write("import sys\nfrom cornfeed.cli import main\nsys.exit(main())\n")
        pyz = os.path.join(a.out, "cornfeed-%s.pyz" % version)
        zipapp.create_archive(src, pyz, interpreter="/usr/bin/env python3", compressed=True)
    outs = [pyz]
    for d in sorted(os.listdir(os.path.join(ROOT, "cornfeed", "packs"))):
        full = os.path.join(ROOT, "cornfeed", "packs", d)
        if os.path.isfile(os.path.join(full, "manifest.json")):
            r = packtool.build(full, None)
            dest = os.path.join(a.out, os.path.basename(r["zip"]))
            shutil.move(r["zip"], dest)
            outs.append(dest)
    inst = os.path.join(a.out, "install.sh")
    with open(os.path.join(ROOT, "install.sh")) as f:
        sh = f.read().replace("@@RELEASE_BASE@@", base)
    with open(inst, "w") as f:
        f.write(sh)
    os.chmod(inst, 0o755)
    outs.append(inst)
    # EffectCraft-only users: the panel as one file for File > Scripts > Install ScriptUI Panel…
    from cornfeed import ecpanel, packs
    ps, _ = packs.discover([(os.path.join(ROOT, "cornfeed", "packs"), "builtin")])
    panel = os.path.join(a.out, ecpanel.PANEL_NAME)
    with open(panel, "w", encoding="utf-8") as f:
        f.write(ecpanel.build(ps, version=version))
    outs.append(panel)
    with open(os.path.join(a.out, "SHA256SUMS"), "w") as f:
        for p in outs:
            f.write("%s  %s\n" % (sha256(p), os.path.basename(p)))
    print("built Corn Feed %s (%s)" % (version, "update key " + pub[:16] + "…" if pub else "no update key"))
    for p in outs:
        print("  %s" % os.path.relpath(p, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
