#!/usr/bin/env python3
"""Set the version and add a CHANGELOG entry:  python3 tools/bump.py 0.4.2 "What changed"."""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from cornfeed import semver  # noqa: E402


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    new, notes = sys.argv[1].lstrip("v"), (sys.argv[2] if len(sys.argv) > 2 else "Fixes and improvements.")
    vp = os.path.join(ROOT, "cornfeed", "version.py")
    with open(vp) as f:
        src = f.read()
    cur = re.search(r'VERSION = "([^"]+)"', src).group(1)
    if not semver.valid(new):
        raise SystemExit("%r is not a version like 1.2.3" % new)
    if not semver.newer(new, cur):
        raise SystemExit("%s is not newer than the current %s" % (new, cur))
    with open(vp, "w") as f:
        f.write(src.replace('VERSION = "%s"' % cur, 'VERSION = "%s"' % new, 1))
    cp = os.path.join(ROOT, "CHANGELOG.md")
    with open(cp, encoding="utf-8") as f:
        log = f.read()
    lines = "\n".join("- " + l.strip().lstrip("-* ").strip() for l in notes.replace("\\n", "\n").splitlines() if l.strip())
    log = log.replace("# Changelog\n", "# Changelog\n\n## %s\n\n%s\n" % (new, lines), 1)
    with open(cp, "w", encoding="utf-8") as f:
        f.write(log)
    print("%s -> %s" % (cur, new))
    return 0


if __name__ == "__main__":
    sys.exit(main())
