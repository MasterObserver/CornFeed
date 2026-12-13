VERSION = "0.7.0"
CODENAME = "Cob"
# Ed25519 public key that release channel manifests must be signed with (hex). The release
# tooling (tools/release.py) writes the maintainer's key here at build time; an empty key means
# "unsigned builds" and the updater then refuses remote updates unless the user opts in.
UPDATE_PUBLIC_KEY = ""
# The GitHub repository releases come from ("owner/repo") and its channel URL. tools/build.py fills
# these in from GITHUB_REPOSITORY in the release workflow; empty in local development builds.
RELEASE_REPO = ""
DEFAULT_UPDATE_URL = ""
