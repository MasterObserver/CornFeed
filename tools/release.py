#!/usr/bin/env python3
"""Write and sign the update channel for a build in dist/, and (optionally) publish it.

    python3 tools/release.py --key-file signing.key --notes "What changed" [--channel stable]
    python3 tools/release.py ... --publish --repo OWNER/REPO      # needs the GitHub CLI (gh)

Produces dist/channel-<channel>.json and dist/channel-<channel>.json.sig. Upload them with the
other dist/ files as release assets; point Corn Feed's Settings › Updates at

    https://github.com/OWNER/REPO/releases/latest/download/channel-stable.json

Corn Feed checks the signature with the key built into each install, then each file's size and
SHA-256, then runs the new build's self-test before switching to it.
"""
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


def main():
    from cornfeed import ed25519
    from tools.build import sha256
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file")
    ap.add_argument("--channel", default="stable")
    ap.add_argument("--notes", default="")
    ap.add_argument("--min-filmcraft", default="0.21.0")
    ap.add_argument("--dist", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--base-url", default="", help="prefix for file URLs (default: relative to the manifest)")
    ap.add_argument("--publish", action="store_true", help="create a GitHub release with gh (asks nothing; you run it)")
    ap.add_argument("--repo", help="OWNER/REPO for --publish")
    a = ap.parse_args()
    key = os.environ.get("CORNFEED_SIGNING_KEY")
    if a.key_file:
        with open(os.path.expanduser(a.key_file)) as f:
            key = f.read().strip()
    if not key:
        raise SystemExit("need --key-file or CORNFEED_SIGNING_KEY")
    sk = bytes.fromhex(key.strip())
    pyzs = sorted(glob.glob(os.path.join(a.dist, "cornfeed-*.pyz")))
    if not pyzs:
        raise SystemExit("no cornfeed-*.pyz in %s: run tools/build.py first" % a.dist)
    pyz = pyzs[-1]
    version = re.search(r"cornfeed-(.+)\.pyz$", pyz).group(1)

    def entry(path, **extra):
        d = {"url": a.base_url + os.path.basename(path), "sha256": sha256(path), "size": os.path.getsize(path)}
        d.update(extra)
        return d

    man = {"schema": "cornfeed.channel/1", "channel": a.channel,
           "published": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "app": entry(pyz, version=version, notes=a.notes, minFilmCraft=a.min_filmcraft), "packs": []}
    for z in sorted(glob.glob(os.path.join(a.dist, "pack-*.zip"))):
        import zipfile
        with zipfile.ZipFile(z) as zf:
            m = json.loads(zf.read("manifest.json"))
        man["packs"].append(entry(z, id=m["id"], name=m.get("name"), version=m.get("version"), notes=m.get("description", "")))
    raw = (json.dumps(man, indent=2) + "\n").encode()
    out = os.path.join(a.dist, "channel-%s.json" % a.channel)
    with open(out, "wb") as f:
        f.write(raw)
    with open(out + ".sig", "w") as f:
        f.write(ed25519.sign(sk, raw).hex() + "\n")
    print("wrote %s (+ .sig), app %s, %d pack(s)" % (os.path.relpath(out, ROOT), version, len(man["packs"])))
    if a.publish:
        if not a.repo:
            raise SystemExit("--publish needs --repo OWNER/REPO")
        files = [pyz, out, out + ".sig", os.path.join(a.dist, "install.sh"), os.path.join(a.dist, "SHA256SUMS")] + \
            sorted(glob.glob(os.path.join(a.dist, "pack-*.zip")))
        cmd = ["gh", "release", "create", "v" + version, "--repo", a.repo, "--title", "Corn Feed " + version,
               "--notes", a.notes or "Corn Feed " + version] + files
        print("running: " + " ".join(cmd[:8]) + " …")
        return subprocess.call(cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
