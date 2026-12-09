# Publishing Corn Feed (GitHub)

Corn Feed lives in a public GitHub repository. Each release is built, signed and published by GitHub
itself, and every installed Corn Feed (Mac or Linux) finds it, checks the signature, and offers it.

## Once: put it on GitHub

```sh
cd cornfeed                    # the unzipped source folder
./tools/github-setup.sh
```

It downloads the GitHub CLI if needed, signs you in through your browser, creates
`github.com/<you>/cornfeed`, uploads the code, makes the update-signing key (kept at
`~/.config/cornfeed-release/signing.key`; back it up), gives GitHub the key as the secret
`CORNFEED_SIGNING_KEY`, publishes the first release, and prints the install line:

```sh
curl -fsSL https://github.com/<you>/cornfeed/releases/latest/download/install.sh | sh
```

Run that once on each machine (Mac, Steam Deck…). After that, Corn Feed updates itself.

## Every update

From the source folder:

```sh
./tools/publish.sh 0.4.3 "What changed, in a sentence"
```

or on github.com: **Actions › release › Run workflow**, type the version and notes, **Run**.
Either way GitHub runs the tests, bumps the version, adds the CHANGELOG entry, builds, signs and
publishes. Installs show an "update available" banner the next time the panel opens (or
Settings › Updates › Check now); one click installs and restarts it. Pack-only changes (new animations)
ride along in the same release.

## What protects you

| Threat | Defence |
|---|---|
| Someone swaps files on GitHub | Installs check the Ed25519 signature with the key built into them |
| Corrupted download | Size and SHA-256 from the signed manifest |
| A build that can't start | Its self-test runs before the switch; the old version stays |
| A bad release | Settings › Updates › Roll back, or `cornfeed rollback` |

If the key is ever lost or leaked: make a new one with `tools/keygen.py`, update the GitHub secret
(`gh secret set CORNFEED_SIGNING_KEY < newkey`), publish, and run the install line once on each machine.

## What's in a release

`cornfeed-<v>.pyz` (the app), `install.sh`, `CornFeed.jsx` (EffectCraft panel on its own, for
File › Scripts › Install ScriptUI Panel…), one zip per pack, `channel-stable.json` + `.sig`, `SHA256SUMS`.
