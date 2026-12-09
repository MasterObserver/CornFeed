"""Semantic versions: ``MAJOR.MINOR.PATCH[-pre][+build]``."""

import re

_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


def parse(v):
    m = _RE.match(str(v or "").strip())
    if not m:
        return None
    pre = m.group(4)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), pre.split(".") if pre else None)


def valid(v):
    return parse(v) is not None


def _pre_cmp(a, b):
    if a is None and b is None:
        return 0
    if a is None:
        return 1
    if b is None:
        return -1
    for x, y in zip(a, b):
        if x == y:
            continue
        xd, yd = x.isdigit(), y.isdigit()
        if xd and yd:
            return -1 if int(x) < int(y) else 1
        if xd != yd:
            return -1 if xd else 1
        return -1 if x < y else 1
    return (len(a) > len(b)) - (len(a) < len(b))


def cmp(a, b):
    pa, pb = parse(a), parse(b)
    if pa is None or pb is None:
        raise ValueError("not a version: %r / %r" % (a, b))
    for x, y in zip(pa[:3], pb[:3]):
        if x != y:
            return -1 if x < y else 1
    return _pre_cmp(pa[3], pb[3])


def newer(candidate, current):
    return valid(candidate) and valid(current) and cmp(candidate, current) > 0
