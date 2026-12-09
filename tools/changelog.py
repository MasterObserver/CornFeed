#!/usr/bin/env python3
"""Print the CHANGELOG.md section for a version (used as release notes)."""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def section(version):
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"^## \[?%s\]?[^\n]*\n(.*?)(?=^## |\Z)" % re.escape(version), text, re.M | re.S)
    return m.group(1).strip() if m else "Corn Feed %s" % version


if __name__ == "__main__":
    print(section(sys.argv[1]))
