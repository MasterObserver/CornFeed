#!/usr/bin/env python3
"""Create the Ed25519 key pair that signs CornFeed update channels.

    python3 tools/keygen.py ~/.config/cornfeed-release/signing.key

Writes the secret key (hex, owner-only) and prints the public key. Keep the secret key out of the
repository: store it as the CORNFEED_SIGNING_KEY secret for the release workflow, and back it up.
Losing it means existing installs can no longer verify new releases (they would need a manual
reinstall); leaking it lets someone else sign updates.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cornfeed import ed25519  # noqa: E402


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        print(__doc__)
        return 2
    path = os.path.expanduser(sys.argv[1])
    if os.path.exists(path):
        print("refusing to overwrite %s" % path, file=sys.stderr)
        return 1
    sk, pk = ed25519.generate()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(sk.hex() + "\n")
    print("secret key: %s (keep it private)" % path)
    print("public key: %s" % pk.hex())
    return 0


if __name__ == "__main__":
    sys.exit(main())
