"""Building a pack zip for distribution (``cornfeed pack build <folder> [out.zip]``)."""

import hashlib
import os
import zipfile

from . import packs

EPOCH = (2020, 1, 1, 0, 0, 0)


def build(folder, out=None):
    folder = os.path.abspath(folder)
    report = []
    p = packs.load_pack(folder, report, "build")
    errors = [r for r in report if r["level"] == "error"]
    if not p or errors:
        raise ValueError("; ".join(r["message"] for r in errors) or "not a pack folder")
    out = out or os.path.join(os.path.dirname(folder), "pack-%s-%s.zip" % (p["id"], p["version"]))
    files = []
    for dp, dn, fn in os.walk(folder):
        dn[:] = sorted(d for d in dn if not d.startswith("."))
        for n in sorted(fn):
            if n.startswith(".") or n.endswith((".pyc", "~")):
                continue
            full = os.path.join(dp, n)
            files.append((os.path.relpath(full, folder).replace(os.sep, "/"), full))
    # deterministic: fixed order and timestamps, so the same pack always has the same checksum
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, full in files:
            zi = zipfile.ZipInfo(rel, EPOCH)
            zi.external_attr = 0o644 << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            with open(full, "rb") as f:
                z.writestr(zi, f.read())
    h = hashlib.sha256()
    with open(out, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return {"id": p["id"], "version": p["version"], "items": len(p["items"]), "zip": out, "size": os.path.getsize(out),
            "sha256": h.hexdigest(), "warnings": [r["message"] for r in report if r["level"] == "warn"]}
