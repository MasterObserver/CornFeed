"""Opening template containers: ``.mogrt``, ``.aegraphic``, ``.aeproject`` and plain ``.zip``.

These are ZIP archives, sometimes nested (a template holding a graphic holding the project). This
module reads the user's *own* files with the standard ZIP format only: it never decrypts, patches
or decodes anything proprietary. Files that are not plain ZIPs (encrypted, DRM-wrapped, an unknown
container) are reported as unsupported, never forced open.

Every extraction is bounded: no paths outside the destination (zip-slip), no links, a cap on the
number of entries, on each entry's size, on the total and on the compression ratio, and a nesting
depth limit.
"""

import io
import json
import os
import stat
import zipfile

CONTAINER_EXT = (".mogrt", ".aegraphic", ".aeproject", ".zip")
PROJECT_EXT = (".aep", ".aepx")
MAX_ENTRIES = 20000
MAX_ENTRY = 4 << 30
MAX_TOTAL = 16 << 30
MAX_RATIO = 400
MAX_DEPTH = 4
IN_MEMORY_NESTED = 512 << 20


class ContainerError(Exception):
    pass


def is_zip(path_or_bytes):
    try:
        if isinstance(path_or_bytes, (bytes, bytearray)):
            return path_or_bytes[:4] in (b"PK\x03\x04", b"PK\x05\x06")
        with open(path_or_bytes, "rb") as f:
            return f.read(4) in (b"PK\x03\x04", b"PK\x05\x06")
    except OSError:
        return False


def sniff(path):
    """What a file looks like from its first bytes: zip | rifx (an AE project) | xml | json | unknown."""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
    except OSError as e:
        raise ContainerError(str(e))
    if head[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        return "zip"
    if head[:4] == b"RIFX":
        return "rifx"
    s = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if s[:1] == b"<":
        return "xml"
    if s[:1] in (b"{", b"["):
        return "json"
    return "unknown"


def _safe_name(name):
    name = name.replace("\\", "/")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts) or name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        return None
    return "/".join(parts)


def _check(zf):
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        raise ContainerError("the archive has too many entries")
    total = 0
    for i in infos:
        if i.flag_bits & 0x1:
            raise ContainerError("the archive is encrypted; Corn Feed only opens unprotected files you can open yourself")
        if i.file_size > MAX_ENTRY:
            raise ContainerError("an entry is too large")
        if i.compress_size and i.file_size / max(1, i.compress_size) > MAX_RATIO and i.file_size > (1 << 20):
            raise ContainerError("an entry is suspiciously compressed")
        mode = (i.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(mode):
            raise ContainerError("the archive contains links")
        total += i.file_size
    if total > MAX_TOTAL:
        raise ContainerError("the archive is too large when expanded")
    return infos


def listing(path):
    """Names inside a container, recursing into nested containers (``outer!inner/name``)."""
    out = []

    def walk(zf, prefix, depth):
        for i in _check(zf):
            n = _safe_name(i.filename)
            if n is None or i.is_dir():
                continue
            out.append(prefix + n)
            if n.lower().endswith(CONTAINER_EXT) and depth < MAX_DEPTH and i.file_size <= IN_MEMORY_NESTED:
                data = zf.read(i)
                if is_zip(data):
                    with zipfile.ZipFile(io.BytesIO(data)) as inner:
                        walk(inner, prefix + n + "!", depth + 1)

    try:
        with zipfile.ZipFile(path) as zf:
            walk(zf, "", 0)
    except zipfile.BadZipFile as e:
        raise ContainerError("not a readable archive: %s" % e)
    return out


def extract(path, dest, nested=True):
    """Expand a container (and, with ``nested``, every container inside it) into ``dest``.

    Returns the files written.
    """
    os.makedirs(dest, exist_ok=True)
    root = os.path.realpath(dest)
    written = []

    def put(rel, data):
        target = os.path.realpath(os.path.join(root, rel))
        if not (target == root or target.startswith(root + os.sep)):
            raise ContainerError("an entry points outside the folder")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(data)
        written.append(target)
        return target

    def walk(zf, base, depth):
        for i in _check(zf):
            n = _safe_name(i.filename)
            if n is None or i.is_dir():
                continue
            data = zf.read(i)
            rel = os.path.join(base, *n.split("/"))
            if nested and n.lower().endswith(CONTAINER_EXT) and is_zip(data) and depth < MAX_DEPTH:
                with zipfile.ZipFile(io.BytesIO(data)) as inner:
                    walk(inner, rel + ".d", depth + 1)
            else:
                put(rel, data)

    try:
        with zipfile.ZipFile(path) as zf:
            walk(zf, "", 0)
    except zipfile.BadZipFile as e:
        raise ContainerError("not a readable archive: %s" % e)
    return written


def extract_plain(path, dest):
    return extract(path, dest, nested=False)


def find_projects(folder):
    out = []
    for dp, dn, fn in os.walk(folder):
        dn.sort()
        for n in sorted(fn):
            if n.lower().endswith(PROJECT_EXT):
                out.append(os.path.join(dp, n))
    return out


def read_json_member(path, names=("definition.json",)):
    """First matching JSON member of a container (at any nesting depth), or None."""
    want = {n.lower() for n in names}

    def walk(zf, depth):
        for i in _check(zf):
            n = _safe_name(i.filename)
            if n is None or i.is_dir():
                continue
            base = n.rsplit("/", 1)[-1].lower()
            if base in want and i.file_size < (16 << 20):
                try:
                    return json.loads(zf.read(i).decode("utf-8-sig"))
                except ValueError:
                    return None
            if n.lower().endswith(CONTAINER_EXT) and depth < MAX_DEPTH and i.file_size <= IN_MEMORY_NESTED:
                data = zf.read(i)
                if is_zip(data):
                    with zipfile.ZipFile(io.BytesIO(data)) as inner:
                        r = walk(inner, depth + 1)
                        if r is not None:
                            return r
        return None

    try:
        with zipfile.ZipFile(path) as zf:
            return walk(zf, 0)
    except zipfile.BadZipFile:
        return None


def read_member(path, predicate, limit=64 << 20):
    """Bytes of the first member (any depth) whose lower-cased base name passes ``predicate``."""

    def walk(zf, depth):
        for i in _check(zf):
            n = _safe_name(i.filename)
            if n is None or i.is_dir():
                continue
            base = n.rsplit("/", 1)[-1].lower()
            if predicate(base) and i.file_size <= limit:
                return base, zf.read(i)
            if n.lower().endswith(CONTAINER_EXT) and depth < MAX_DEPTH and i.file_size <= IN_MEMORY_NESTED:
                data = zf.read(i)
                if is_zip(data):
                    with zipfile.ZipFile(io.BytesIO(data)) as inner:
                        r = walk(inner, depth + 1)
                        if r:
                            return r
        return None

    try:
        with zipfile.ZipFile(path) as zf:
            return walk(zf, 0)
    except zipfile.BadZipFile:
        return None
